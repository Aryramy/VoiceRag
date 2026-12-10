import csv
import inspect
import io
import os
import time
import logging
from typing import Dict, Any, Literal, Optional, List
from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, File, BackgroundTasks, status, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.auth import require_admin
from app.auth.acl import bump_kb_acl_version, normalize_visibility
from app.auth.audit import record_audit_event
from app.auth.database import get_auth_db
from app.auth.dependencies import AuthenticatedUser
from app.auth.models import User
from app.api.settings import (
    mask_secret,
    SECRET_KEYS,
    FORBIDDEN_SETTINGS_KEYS,
    write_env_safely,
    write_config_version_atomic,
    ENV_FILE_PATH,
)
from app.config import settings
from app.core.database import (
    list_documents,
    list_document_versions,
    record_document,
    delete_document,
    set_document_approval,
    set_document_visibility,
    set_document_strict_local_only,
    set_document_visibility_sync_status,
    get_document,
    get_documents_auth_map,
    get_migration_quarantine_report,
    get_analytics_overview,
    get_analytics_conversations,
    get_conversation_usage,
    get_provider_breakdown,
    get_usage_events,
)
from app.core.qdrant_client import (
    COLLECTION_NAME,
    get_active_collection_info,
    get_reranker,
    set_document_approval_in_qdrant,
    set_document_visibility_in_qdrant,
    set_document_strict_local_in_qdrant,
    verify_document_visibility_in_qdrant,
    init_qdrant,
    get_qdrant_client,
)
from app.api.upload import (
    process_document_background,
    UPLOAD_DIR,
    handle_document_upload,
    delete_family_everywhere,
)
from app.core.delta_sync import resolve_stored_file_path, rollback_document_version
from app.core.document_parser import SUPPORTED_EXTENSIONS

logger = logging.getLogger("admin_api")
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)])


# ----------------------------------------------------------------------
# 1. Settings (Write-Only Credential Vault)
# ----------------------------------------------------------------------

def _mask_value_if_secret(key: str, val: str) -> str:
    upper = key.upper()
    if key in SECRET_KEYS or any(tok in upper for tok in ("API_KEY", "SECRET", "PASSWORD", "TOKEN", "BOOTSTRAP")):
        if not val or len(val) < 6:
            return "" if not val else "******"
        return f"{val[:5]}...{val[-4:]}"
    return val


@router.get("/settings")
async def get_admin_settings():
    """Returns current system configuration with all API keys and secrets securely masked."""
    env_vars = {}
    if os.path.exists(ENV_FILE_PATH):
        with open(ENV_FILE_PATH, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("'\"")
                    if k in FORBIDDEN_SETTINGS_KEYS:
                        continue
                    env_vars[k] = v

    masked_settings = {}
    for k, v in env_vars.items():
        masked_settings[k] = _mask_value_if_secret(k, v)

    effective = {
        "llm_provider": settings.effective_llm_provider,
        "chat_model": settings.effective_chat_model,
        "fast_model": settings.effective_fast_model,
        "stt_provider": settings.effective_stt_provider,
        "stt_model": settings.effective_stt_model,
        "tts_provider": settings.effective_tts_provider,
        "tts_model": settings.effective_tts_model,
        "tts_voice": settings.effective_tts_voice,
        "embedding_provider": settings.effective_embedding_provider,
        "embedding_model": settings.effective_embedding_model,
        "reranker_gate_threshold": settings.RERANKER_GATE_THRESHOLD,
        "reranker_chunk_floor": settings.RERANKER_CHUNK_FLOOR,
        "fallback_score_threshold": settings.FALLBACK_SCORE_THRESHOLD,
        "routing_mode": settings.ROUTING_MODE,
        "enable_gate1_noise_filter": settings.ENABLE_GATE1_NOISE_FILTER,
        "enable_gate2_social_fastpath": settings.ENABLE_GATE2_SOCIAL_FASTPATH,
        "enable_semantic_social_router": settings.ENABLE_SEMANTIC_SOCIAL_ROUTER,
    }

    return {
        "settings": masked_settings,
        "effective": effective,
    }


class AdminSettingsUpdateRequest(BaseModel):
    settings: Dict[str, str] = Field(
        ...,
        description="Key-value pairs to update. Masked values (containing '...') are skipped."
    )


@router.post("/settings")
@router.put("/settings")
async def update_admin_settings(req: AdminSettingsUpdateRequest):
    """Write-only secret vault: updates configuration safely.
    Ignores masked secrets ('...') and only writes genuine new plaintext values.
    """
    updates_to_write = {}
    ignored_keys = []

    for k, v in req.settings.items():
        if k in FORBIDDEN_SETTINGS_KEYS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Modification of security key '{k}' via settings API is forbidden.",
            )
        clean_val = str(v).strip()
        # If key is secret and user submitted a masked value, DO NOT overwrite with mask
        if ("API_KEY" in k or "SECRET" in k or "PASSWORD" in k or k in SECRET_KEYS) and "..." in clean_val:
            ignored_keys.append(k)
            continue
        updates_to_write[k] = clean_val

    from app.api.settings import load_env_raw, normalize_and_validate_settings_updates
    env_dict = load_env_raw()
    updates_to_write = normalize_and_validate_settings_updates(updates_to_write, env_dict)

    if not updates_to_write:
        return {
            "status": "noop",
            "message": "No new values provided; masked credentials were preserved.",
            "updated_keys": [],
            "ignored_keys": ignored_keys,
        }

    write_env_safely(updates_to_write)
    write_config_version_atomic(list(updates_to_write.keys()))
    try:
        from app.api.discovery import clear_model_cache
        clear_model_cache()
    except Exception:
        pass

    # Sync into live settings singleton in-memory
    for k, v in updates_to_write.items():
        if hasattr(settings, k):
            cur_attr = getattr(settings, k)
            try:
                if isinstance(cur_attr, bool):
                    setattr(settings, k, v.lower() in ("true", "1", "yes", "on"))
                elif isinstance(cur_attr, int):
                    setattr(settings, k, int(v))
                elif isinstance(cur_attr, float):
                    setattr(settings, k, float(v))
                else:
                    setattr(settings, k, v or None if cur_attr is None else v)
            except Exception as e:
                logger.warning(f"[AdminSettings] Failed to cast {k}={v}: {e}")

    logger.info(f"[AdminSettings] Successfully updated {len(updates_to_write)} keys: {list(updates_to_write.keys())}")
    return {
        "status": "ok",
        "updated_keys": list(updates_to_write.keys()),
        "ignored_keys": ignored_keys,
    }


# ----------------------------------------------------------------------
# 2. Document Management & Knowledge Base
# ----------------------------------------------------------------------

@router.get("/documents")
async def get_all_documents():
    """Lists all uploaded documents with status, chunk count, and approval status."""
    docs = await list_documents(approved_only=False)
    return {"documents": docs}


@router.post("/documents/upload", status_code=202)
async def upload_admin_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    visibility: str = Form("admin_only"),
    strict_local_only: bool = Form(False),
    display_name: Optional[str] = Form(None),
    effective_date: Optional[str] = Form(None),
    current_user: AuthenticatedUser = Depends(require_admin),
):
    """Uploads a multi-format document with visibility & strict_local_only flag and runs delta sync."""
    return await handle_document_upload(
        background_tasks=background_tasks,
        file=file,
        visibility=visibility,
        strict_local_only=strict_local_only,
        display_name=display_name,
        effective_date=effective_date,
        current_user=current_user,
    )


@router.get("/documents/{doc_family_id}/versions")
async def get_document_family_versions(doc_family_id: str):
    """List full version history (active, superseded, failed, needs_ocr) for a document family."""
    doc = await get_document(doc_family_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document family '{doc_family_id}' not found.")
    fam_id = doc.get("doc_family_id") or doc_family_id
    versions = await list_document_versions(fam_id)
    return {
        "doc_family_id": fam_id,
        "active_version": doc.get("doc_version", 1),
        "versions": versions,
    }


@router.post("/documents/{doc_family_id}/versions")
async def upload_new_document_version(
    doc_family_id: str,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    visibility: Optional[str] = Form(None),
    strict_local_only: Optional[bool] = Form(None),
    display_name: Optional[str] = Form(None),
    effective_date: Optional[str] = Form(None),
    current_user: AuthenticatedUser = Depends(require_admin),
    auth_db: Session = Depends(get_auth_db),
):
    """Upload a new version (even under a new filename) for an existing document family via zero-downtime delta sync."""
    existing = await get_document(doc_family_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Document family '{doc_family_id}' not found.")
    fam_id = existing.get("doc_family_id") or doc_family_id
    eff_vis = visibility if visibility in ("public", "admin_only") else (
        existing.get("visibility") if existing.get("visibility") in ("public", "admin_only") else "admin_only"
    )
    eff_local = bool(int(existing.get("strict_local_only", 0) or 0)) if strict_local_only is None else bool(strict_local_only)

    return await handle_document_upload(
        background_tasks=background_tasks,
        file=file,
        visibility=eff_vis,
        strict_local_only=eff_local,
        display_name=display_name or existing.get("display_name"),
        effective_date=effective_date,
        current_user=current_user,
        auth_db=auth_db,
        doc_family_id=fam_id,
        run_inline=True,
    )


@router.post("/documents/{doc_family_id}/versions/{target_version}/rollback")
async def rollback_admin_document_version(
    doc_family_id: str,
    target_version: int,
    request: Request,
    current_user: AuthenticatedUser = Depends(require_admin),
    auth_db: Session = Depends(get_auth_db),
):
    """Roll back a document family to an archived historical version via zero-downtime delta sync."""
    existing = await get_document(doc_family_id)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Document family '{doc_family_id}' not found.")
    fam_id = existing.get("doc_family_id") or doc_family_id
    try:
        res = await rollback_document_version(
            upload_dir=UPLOAD_DIR,
            doc_family_id=fam_id,
            target_version=int(target_version),
            user_id=current_user.id,
        )
    except FileNotFoundError as fnf:
        raise HTTPException(status_code=404, detail=str(fnf))

    record_audit_event(
        auth_db,
        actor_email=current_user.email,
        action="DOCUMENT_VERSION_ROLLED_BACK",
        target=f"{res.get('filename')} (v{target_version} -> v{res.get('doc_version')})",
        details=(
            f"family={fam_id} status={res.get('status')} "
            f"reused={res.get('reused_chunks', 0)} embedded={res.get('embedded_chunks', 0)}"
        ),
        request_id=request.headers.get("X-Request-ID"),
    )
    auth_db.commit()
    return res


@router.delete("/documents/{filename}")
async def remove_admin_document(filename: str):
    """Deletes a document family from archives, SQLite, and Qdrant vector store."""
    deleted_name = await delete_family_everywhere(filename)
    return {"status": "deleted", "filename": deleted_name}


async def _call_qdrant_doc_sync(fn, *args, doc_family_id: Optional[str] = None):
    """Pass doc_family_id when supported by fn (keeps 2-arg test monkeypatches compatible)."""
    sig = inspect.signature(fn)
    if "doc_family_id" in sig.parameters or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    ):
        return await fn(*args, doc_family_id=doc_family_id)
    return await fn(*args)


class ApprovalUpdateRequest(BaseModel):
    is_approved: bool


@router.patch("/documents/{doc_id}/approval")
@router.post("/documents/{doc_id}/approval")
async def toggle_document_approval(doc_id: str, req: ApprovalUpdateRequest):
    """Toggles approval status for a document family in SQLite and Qdrant."""
    doc = await get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")

    vstat = str(doc.get("version_status") or "").lower()
    if req.is_approved and (
        int(doc.get("chunk_count") or 0) <= 0
        or vstat in ("needs_ocr", "failed", "indexing", "staging")
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                f"Cannot approve '{doc.get('filename')}' with 0 indexed chunks "
                f"(status={vstat or doc.get('status')}). Run OCR or re-upload a searchable file first."
            ),
        )

    filename = doc["filename"]
    fam_id = doc.get("doc_family_id")
    success_db = await set_document_approval(fam_id or doc_id, req.is_approved)
    success_qd = await _call_qdrant_doc_sync(
        set_document_approval_in_qdrant, filename, req.is_approved, doc_family_id=fam_id
    )
    bump_kb_acl_version()

    logger.info(f"[Admin] Toggled approval for '{filename}' to {req.is_approved} (db={success_db}, qdrant={success_qd})")
    return {
        "status": "ok",
        "id": doc.get("id"),
        "doc_family_id": fam_id,
        "filename": filename,
        "is_approved": req.is_approved,
        "db_updated": success_db,
        "qdrant_updated": success_qd,
    }


class StrictLocalUpdateRequest(BaseModel):
    strict_local_only: bool


@router.patch("/documents/{doc_id}/strict-local")
async def update_document_strict_local(doc_id: str, req: StrictLocalUpdateRequest):
    """Toggle strict_local_only privacy enforcement for a document family."""
    doc = await get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")
    fam_id = doc.get("doc_family_id") or doc_id
    updated = await set_document_strict_local_only(fam_id, bool(req.strict_local_only))
    qd_ok = await set_document_strict_local_in_qdrant(
        doc["filename"],
        bool(req.strict_local_only),
        doc_family_id=fam_id,
    )
    bump_kb_acl_version()
    return {
        "status": "ok",
        "doc_family_id": fam_id,
        "filename": doc["filename"],
        "strict_local_only": bool(req.strict_local_only),
        "qdrant_updated": qd_ok,
        "document": updated,
    }


class VisibilityUpdateRequest(BaseModel):
    visibility: Literal["public", "admin_only"]


@router.patch("/kb/{doc_id}/visibility")
async def update_kb_document_visibility(
    doc_id: str,
    req: VisibilityUpdateRequest,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    auth_db: Session = Depends(get_auth_db),
):
    """Fail-closed visibility transition between 'public' and 'admin_only' across SQLite & Qdrant."""
    doc = await get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")

    filename = doc["filename"]
    fam_id = doc.get("doc_family_id")
    old_visibility = doc.get("visibility", "quarantined")
    new_visibility = req.visibility

    if new_visibility == "public":
        # Fail-closed promotion: Qdrant payloads must be updated and verified BEFORE SQLite publishes public
        await set_document_visibility_sync_status(fam_id or doc_id, "syncing")
        qd_ok = await _call_qdrant_doc_sync(
            set_document_visibility_in_qdrant, filename, "public", doc_family_id=fam_id
        )
        verified, total_chunks, matched_chunks = await _call_qdrant_doc_sync(
            verify_document_visibility_in_qdrant, filename, "public", doc_family_id=fam_id
        )
        if not qd_ok or not verified:
            await set_document_visibility_sync_status(fam_id or doc_id, "reconcile_needed")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Visibility update failed verification ({matched_chunks}/{total_chunks} chunks updated); document remains restricted.",
            )
        updated_doc = await set_document_visibility(fam_id or doc_id, "public", sync_status="synced")
        bump_kb_acl_version()
    else:
        # Fail-closed restriction: immediately restrict authoritative metadata & invalidate cache BEFORE Qdrant update
        updated_doc = await set_document_visibility(fam_id or doc_id, "admin_only", sync_status="syncing")
        bump_kb_acl_version()
        qd_ok = await _call_qdrant_doc_sync(
            set_document_visibility_in_qdrant, filename, "admin_only", doc_family_id=fam_id
        )
        verified, total_chunks, matched_chunks = await _call_qdrant_doc_sync(
            verify_document_visibility_in_qdrant, filename, "admin_only", doc_family_id=fam_id
        )
        if not qd_ok or not verified:
            await set_document_visibility_sync_status(fam_id or doc_id, "reconcile_needed")
            record_audit_event(
                auth_db,
                actor_email=admin_user.email,
                action="KB_VISIBILITY_CHANGED",
                target=filename,
                details=f"{old_visibility} -> admin_only (SQLite restricted; Qdrant reconcile_needed {matched_chunks}/{total_chunks})",
                request_id=request.headers.get("X-Request-ID"),
            )
            auth_db.commit()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Qdrant payload update incomplete ({matched_chunks}/{total_chunks}); document restricted in SQLite and marked reconcile_needed.",
            )
        updated_doc = await set_document_visibility(fam_id or doc_id, "admin_only", sync_status="synced")

    record_audit_event(
        auth_db,
        actor_email=admin_user.email,
        action="KB_VISIBILITY_CHANGED",
        target=filename,
        details=f"{old_visibility} -> {new_visibility} ({matched_chunks}/{total_chunks} chunks verified)",
        request_id=request.headers.get("X-Request-ID"),
    )
    auth_db.commit()
    return {
        "status": "ok",
        "id": updated_doc.get("id") if updated_doc else doc.get("id"),
        "filename": filename,
        "visibility": new_visibility,
        "visibility_sync_status": "synced",
        "verified_chunks": matched_chunks,
        "total_chunks": total_chunks,
    }


@router.get("/kb/migration-report")
async def get_kb_migration_report():
    """Return report of legacy quarantined or unsynchronized KB documents."""
    return await get_migration_quarantine_report()


@router.post("/kb/reconcile")
async def reconcile_kb_visibility(
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    auth_db: Session = Depends(get_auth_db),
):
    """Reconcile Qdrant visibility payloads for any documents marked reconcile_needed."""
    report = await get_migration_quarantine_report()
    targets = report.get("reconcile_needed_documents", [])
    reconciled = []
    failed = []
    for doc in targets:
        vis = doc.get("visibility")
        fname = doc.get("filename")
        fam_id = doc.get("doc_family_id")
        if vis not in ("public", "admin_only", "quarantined") or not fname:
            continue
        ok = await _call_qdrant_doc_sync(
            set_document_visibility_in_qdrant, fname, vis, doc_family_id=fam_id
        )
        verified, total, matched = await _call_qdrant_doc_sync(
            verify_document_visibility_in_qdrant, fname, vis, doc_family_id=fam_id
        )
        if ok and verified:
            await set_document_visibility_sync_status(fam_id or fname, "synced")
            reconciled.append({"filename": fname, "visibility": vis, "chunks": matched})
        else:
            failed.append({"filename": fname, "visibility": vis, "matched": matched, "total": total})
    if reconciled:
        bump_kb_acl_version()
        record_audit_event(
            auth_db,
            actor_email=admin_user.email,
            action="KB_VISIBILITY_RECONCILED",
            target=f"{len(reconciled)} documents",
            details=f"reconciled={[r['filename'] for r in reconciled]}",
            request_id=request.headers.get("X-Request-ID"),
        )
        auth_db.commit()
    return {"reconciled": reconciled, "failed": failed}


# ----------------------------------------------------------------------
# 3. Analytics & Usage
# ----------------------------------------------------------------------

def sanitize_csv_cell(value: Any) -> str:
    """Neutralizes CSV formula injection (=, +, -, @, tab, CR) before spreadsheet export."""
    if value is None:
        return ""
    s = str(value)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{s}"
    return s


def _resolve_users_map(auth_db: Session) -> Dict[str, Dict[str, str]]:
    users_map: Dict[str, Dict[str, str]] = {}
    try:
        rows = auth_db.query(User.id, User.email, User.full_name).all()
        for uid, email, full_name in rows:
            users_map[str(uid)] = {
                "email": str(email or ""),
                "full_name": str(full_name or ""),
            }
    except Exception as exc:
        logger.warning(f"[AdminAnalytics] Could not resolve users from auth DB: {exc}")
    return users_map


def _user_label(uid: Optional[str], users_map: Dict[str, Dict[str, str]]) -> Dict[str, str]:
    if not uid or uid == "__unattributed__":
        return {"email": "System / Unattributed", "full_name": "System / Unattributed"}
    info = users_map.get(uid)
    if info:
        return info
    return {"email": f"Deleted ({uid[:8]})", "full_name": "Deleted User"}


@router.get("/analytics")
async def get_admin_analytics(
    range: str = Query("7d", description="Time range filter: 24h, 7d, 30d, all"),
    capability: Optional[str] = Query(None, description="Capability filter: llm, live_model, stt, tts, embedding, rerank"),
    channel: Optional[str] = Query(None, description="Channel filter: text, voice_live, voice_modular, ingestion, system"),
    user_id: Optional[str] = Query(None, description="User UUID filter"),
    auth_db: Session = Depends(get_auth_db),
):
    """Returns analytics overview, trend charts, conversations, and provider cost breakdowns."""
    overview = await get_analytics_overview(
        range_filter=range,
        capability=capability,
        channel=channel,
        user_id=user_id,
    )
    conversations = await get_analytics_conversations(
        limit=50,
        offset=0,
        range_filter=range,
        capability=capability,
        channel=channel,
        user_id=user_id,
    )
    breakdown = await get_provider_breakdown(
        range_filter=range,
        capability=capability,
        channel=channel,
        user_id=user_id,
    )

    users_map = _resolve_users_map(auth_db)
    from app.core.quotas import evaluate_all_users_quotas
    quota_map = await evaluate_all_users_quotas(list(users_map.keys()))

    for row in overview.get("user_breakdown", []):
        uid = row.get("user_id")
        info = _user_label(uid, users_map)
        row["user_email"] = info["email"]
        row["user_name"] = info["full_name"]
        row["quota"] = quota_map.get(uid) if uid else None

    users_filter_options = sorted(
        [{"id": uid, "email": info["email"], "full_name": info["full_name"]} for uid, info in users_map.items()],
        key=lambda x: x["email"].lower(),
    )

    return {
        "range": range,
        "capability": capability or "all",
        "channel": channel or "all",
        "user_id": user_id or "all",
        "overview": overview,
        "conversations": conversations,
        "provider_breakdown": breakdown,
        "users_filter_options": users_filter_options,
        "user_quotas": quota_map,
    }


@router.get("/analytics/events")
async def get_admin_analytics_events(
    range: str = Query("7d", description="Time range filter: 24h, 7d, 30d, all"),
    capability: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    user_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    auth_db: Session = Depends(get_auth_db),
):
    """Returns paginated granular telemetry events for the admin ledger."""
    data = await get_usage_events(
        range_filter=range,
        capability=capability,
        channel=channel,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )
    users_map = _resolve_users_map(auth_db)
    for item in data.get("items", []):
        info = _user_label(item.get("user_id"), users_map)
        item["user_email"] = info["email"]
        item["user_name"] = info["full_name"]
    return data


@router.get("/analytics/export", dependencies=[Depends(require_admin)])
async def export_admin_analytics_csv(
    range: str = Query("7d", description="Time range filter: 24h, 7d, 30d, all"),
    capability: Optional[str] = Query(None),
    channel: Optional[str] = Query(None),
    user_id: Optional[str] = Query(None),
    current_user: AuthenticatedUser = Depends(require_admin),
    auth_db: Session = Depends(get_auth_db),
):
    """Exports filtered telemetry records as a formula-sanitized CSV file."""
    data = await get_usage_events(
        range_filter=range,
        capability=capability,
        channel=channel,
        user_id=user_id,
        limit=10000,
        offset=0,
    )
    users_map = _resolve_users_map(auth_db)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "id",
        "timestamp",
        "request_id",
        "session_id",
        "user_id",
        "user_email",
        "channel",
        "capability",
        "operation",
        "provider",
        "model_id",
        "input_tokens",
        "output_tokens",
        "cached_tokens",
        "thinking_tokens",
        "audio_input_tokens",
        "audio_output_tokens",
        "audio_duration_seconds",
        "character_count",
        "billable_units",
        "unit_type",
        "cost_usd",
        "pricing_status",
        "usage_source",
        "latency_ms",
        "status",
        "error_message",
    ])
    for item in data.get("items", []):
        info = _user_label(item.get("user_id"), users_map)
        row_vals = [
            item.get("id"),
            item.get("timestamp"),
            item.get("request_id"),
            item.get("session_id"),
            item.get("user_id") or "",
            info["email"],
            item.get("channel"),
            item.get("capability"),
            item.get("operation"),
            item.get("provider"),
            item.get("model_id"),
            item.get("input_tokens"),
            item.get("output_tokens"),
            item.get("cached_tokens"),
            item.get("thinking_tokens"),
            item.get("audio_input_tokens"),
            item.get("audio_output_tokens"),
            item.get("audio_duration_seconds"),
            item.get("character_count"),
            item.get("billable_units"),
            item.get("unit_type"),
            item.get("cost_usd"),
            item.get("pricing_status"),
            item.get("usage_source"),
            item.get("latency_ms"),
            item.get("status"),
            item.get("error_message") or "",
        ]
        writer.writerow([sanitize_csv_cell(v) for v in row_vals])

    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="voicerag-usage-export.csv"',
        },
    )


@router.get("/analytics/conversations/{session_id}")
async def get_admin_conversation_drilldown(session_id: str):
    """Returns granular request-level telemetry for a specific conversation session."""
    records = await get_conversation_usage(session_id)
    return {
        "session_id": session_id,
        "record_count": len(records),
        "records": records,
    }


# ----------------------------------------------------------------------
# 4. Diagnostics & Live Health
# ----------------------------------------------------------------------

@router.get("/diagnostics")
async def get_admin_diagnostics():
    """Live diagnostic heartbeat across FastAPI, embedded Qdrant, Reranker, and LiveKit."""
    t0 = time.perf_counter()

    # 1. Qdrant
    coll_info = await get_active_collection_info(COLLECTION_NAME)
    qdrant_status = {
        "status": "healthy" if coll_info.get("status") == "healthy" else "degraded",
        "mode": "remote" if (getattr(settings, "QDRANT_URL", "") or "").strip() else "embedded",
        "collection": COLLECTION_NAME,
        "points_count": int(coll_info.get("points_count", 0) or 0),
        "dense_dimension": coll_info.get("dense_dim", 384),
        "storage_path": settings.QDRANT_STORAGE_PATH,
    }

    # 2. Reranker
    reranker_obj = get_reranker()
    reranker_status = {
        "model": "BAAI/bge-reranker-base",
        "active": reranker_obj is not None,
        "gate_threshold": settings.RERANKER_GATE_THRESHOLD,
        "chunk_floor": settings.RERANKER_CHUNK_FLOOR,
        "fallback_cosine_threshold": settings.FALLBACK_SCORE_THRESHOLD,
    }

    # 3. Semantic Router
    router_active = False
    try:
        from app.core.semantic_router import get_semantic_router
        sr = get_semantic_router()
        router_active = sr.is_initialized
    except Exception:
        router_active = False

    semantic_router_status = {
        "enabled": settings.ENABLE_SEMANTIC_SOCIAL_ROUTER,
        "initialized": router_active,
        "threshold": settings.SEMANTIC_ROUTER_THRESHOLD,
    }

    # 4. LiveKit
    livekit_status = {
        "url": settings.LIVEKIT_URL,
        "configured": bool(settings.LIVEKIT_URL and settings.LIVEKIT_API_KEY),
    }

    elapsed_ms = (time.perf_counter() - t0) * 1000

    return {
        "status": "healthy",
        "timestamp": time.time(),
        "diagnostic_latency_ms": round(elapsed_ms, 2),
        "components": {
            "fastapi": {"status": "ok", "environment": "user-space-venv"},
            "qdrant": qdrant_status,
            "reranker": reranker_status,
            "semantic_router": semantic_router_status,
            "livekit": livekit_status,
        }
    }


# ----------------------------------------------------------------------
# 5. RAG Reindexing
# ----------------------------------------------------------------------

@router.post("/rag/reindex")
async def trigger_rag_reindex(
    background_tasks: BackgroundTasks,
    current_user: AuthenticatedUser = Depends(require_admin),
):
    """Triggers background delta reindexing of all active & disk documents in the knowledge base directory."""
    if not os.path.exists(UPLOAD_DIR):
        return {"status": "noop", "message": "Knowledge base directory is empty."}

    active_docs = await list_documents(approved_only=False)
    queued_names: List[str] = []
    seen_families = set()
    seen_filenames = set()

    for doc in active_docs:
        fname = doc.get("filename")
        fam_id = doc.get("doc_family_id")
        fpath = resolve_stored_file_path(UPLOAD_DIR, doc.get("stored_path"), fname or "")
        if not fpath or not fname:
            continue
        seen_families.add(fam_id)
        seen_filenames.add(fname)
        queued_names.append(fname)
        background_tasks.add_task(
            process_document_background,
            fpath,
            fname,
            visibility=doc.get("visibility") or "admin_only",
            user_id=current_user.id,
            strict_local_only=bool(int(doc.get("strict_local_only", 0) or 0)),
            doc_family_id=fam_id,
            display_name=doc.get("display_name") or fname,
            effective_date=doc.get("effective_date"),
        )

    flat_files = [
        f for f in os.listdir(UPLOAD_DIR)
        if os.path.isfile(os.path.join(UPLOAD_DIR, f))
        and any(f.lower().endswith(ext) for ext in SUPPORTED_EXTENSIONS)
        and f not in seen_filenames
    ]
    auth_map = await get_documents_auth_map(flat_files)
    for fname in flat_files:
        fpath = os.path.join(UPLOAD_DIR, fname)
        existing = auth_map.get(fname, {})
        existing_vis = existing.get("visibility") or "admin_only"
        queued_names.append(fname)
        background_tasks.add_task(
            process_document_background,
            fpath,
            fname,
            visibility=existing_vis,
            user_id=current_user.id,
            strict_local_only=bool(int(existing.get("strict_local_only", 0) or 0)),
        )

    bump_kb_acl_version()
    logger.info(f"[Admin] Triggered reindexing for {len(queued_names)} files: {queued_names}")
    return {
        "status": "queued",
        "file_count": len(queued_names),
        "files": queued_names,
        "message": f"Queued reindexing for {len(queued_names)} documents.",
    }


# ----------------------------------------------------------------------
# 6. Live Voice Testing & Single-Source Persona Preview
# ----------------------------------------------------------------------

class LiveVoiceTestRequest(BaseModel):
    engine: Literal["gemini_live", "openai_realtime"] = "openai_realtime"
    model: Optional[str] = None
    voice_id: Optional[str] = None
    thinking_level: Optional[str] = None
    base_url: Optional[str] = None


@router.post("/voice/test-live")
async def test_live_voice_engine(
    req: LiveVoiceTestRequest,
    current_user: AuthenticatedUser = Depends(require_admin),
):
    """Tests Vault key + Live WebSocket handshake + short audio synthesis independently of LLM_PROVIDER."""
    from app.api.settings import load_env_raw, get_current_setting
    from app.api.discovery import ConnectionTestRequest, test_provider_connection, test_openai_realtime_stream
    from app.voice.factory import validate_voice_engine_requirements

    env_dict = load_env_raw()
    vault_keys = {
        "GEMINI_API_KEY": get_current_setting("GEMINI_API_KEY", env_dict),
        "OPENAI_API_KEY": get_current_setting("OPENAI_API_KEY", env_dict),
    }
    try:
        validate_voice_engine_requirements(req.engine, vault_keys)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    if req.engine == "gemini_live":
        return await test_provider_connection(
            ConnectionTestRequest(
                provider="gemini",
                capability="live",
                model=req.model or getattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live"),
                voice_id=req.voice_id or getattr(settings, "GEMINI_LIVE_VOICE", "Charon"),
                thinking_level=req.thinking_level or getattr(settings, "GEMINI_LIVE_THINKING_LEVEL", "LOW"),
            ),
            current_user=current_user,
        )

    return await test_openai_realtime_stream(
        api_key=vault_keys["OPENAI_API_KEY"],
        base_url=req.base_url or getattr(settings, "OPENAI_REALTIME_BASE_URL", "") or settings.OPENAI_BASE_URL,
        model=req.model or getattr(settings, "OPENAI_REALTIME_MODEL", "gpt-realtime-2.1-mini"),
        voice_id=req.voice_id or getattr(settings, "OPENAI_REALTIME_VOICE", "marin"),
        acting_user_id=getattr(current_user, "id", None),
    )


@router.post("/voice/test-openai-realtime")
async def test_openai_realtime_endpoint(
    req: Optional[LiveVoiceTestRequest] = None,
    current_user: AuthenticatedUser = Depends(require_admin),
):
    """Dedicated alias for testing OpenAI Realtime handshake & audio synthesis."""
    payload = req or LiveVoiceTestRequest(engine="openai_realtime")
    payload.engine = "openai_realtime"
    return await test_live_voice_engine(payload, current_user=current_user)


@router.get("/persona/preview")
async def preview_compiled_persona(
    agent_name: Optional[str] = Query(None),
    agent_description: Optional[str] = Query(None),
    speaking_style: Optional[str] = Query(None),
    custom_speaking_style_desc: Optional[str] = Query(None),
    agent_greeting: Optional[str] = Query(None),
    agent_behavior_instructions: Optional[str] = Query(None),
    custom_system_prompt: Optional[str] = Query(None),
    voice_delivery_notes: Optional[str] = Query(None),
):
    """Read-only endpoint returning compiled prompts for Text, Standard Voice, Gemini Live, and OpenAI Realtime."""
    from app.core.persona_compiler import AgentPersona, compile_preview_bundle

    saved = AgentPersona.from_settings(settings)
    persona = AgentPersona(
        name=(agent_name if agent_name is not None else saved.name).strip() or "VoiceRag Assistant",
        role=(agent_description if agent_description is not None else saved.role).strip(),
        speaking_style=(speaking_style if speaking_style is not None else saved.speaking_style).strip() or "friendly",
        custom_style_desc=(
            custom_speaking_style_desc if custom_speaking_style_desc is not None else saved.custom_style_desc
        ).strip(),
        greeting=(agent_greeting if agent_greeting is not None else saved.greeting).strip(),
        behavior_instructions=(
            agent_behavior_instructions if agent_behavior_instructions is not None else saved.behavior_instructions
        ).strip(),
        custom_system_prompt=(
            custom_system_prompt if custom_system_prompt is not None else saved.custom_system_prompt
        ).strip(),
        voice_delivery_notes=(
            voice_delivery_notes if voice_delivery_notes is not None else saved.voice_delivery_notes
        ).strip(),
    )
    return {
        "persona": {
            "name": persona.name,
            "role": persona.role,
            "speaking_style": persona.speaking_style,
            "custom_style_desc": persona.custom_style_desc,
            "greeting": persona.greeting,
            "behavior_instructions": persona.behavior_instructions,
            "custom_system_prompt": persona.custom_system_prompt,
            "voice_delivery_notes": persona.voice_delivery_notes,
        },
        "prompts": compile_preview_bundle(persona),
    }
