import os
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")

from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile

from app.auth.acl import bump_kb_acl_version, normalize_visibility
from app.auth.audit import record_audit_event
from app.auth.database import get_auth_db
from app.auth.dependencies import AuthenticatedUser, require_admin
from app.core.database import (
    delete_document,
    get_document,
    get_next_version_number,
    insert_staging_document_version,
    list_document_versions,
    list_documents,
    mark_version_failed,
)
from app.core.delta_sync import (
    delete_family_archives,
    save_version_archive,
    sha256_bytes,
    sync_document_version,
)
from app.core.document_parser import (
    MAX_UPLOAD_BYTES,
    DocumentValidationError,
    ParsedSegment,
    chunk_parsed_segments,
    infer_format_type,
    validate_upload_bytes,
)
from app.core.qdrant_client import delete_document_family_in_qdrant
from app.config import settings
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api", tags=["upload"], dependencies=[Depends(require_admin)])


def _resolve_upload_dir() -> str:
    explicit = (os.environ.get("VOICERAG_UPLOAD_DIR") or "").strip()
    if explicit:
        return os.path.abspath(explicit)
    data_dir = (os.environ.get("VOICERAG_DATA_DIR") or "").strip()
    if data_dir:
        return os.path.abspath(os.path.join(data_dir, "data", "knowledge_base"))
    return os.path.abspath("./data/knowledge_base")


UPLOAD_DIR = _resolve_upload_dir()
os.makedirs(UPLOAD_DIR, exist_ok=True)


def chunk_text(text: str, chunk_size: int = 1800, overlap: int = 350) -> list[str]:
    """Backward-compatible text/markdown chunker delegating to segment-aware splitter."""
    if not text or not text.strip():
        return []
    segs = [ParsedSegment(text=text, source_locator="Document Text", section_path="General", content_type="prose")]
    return [c["text"] for c in chunk_parsed_segments(segs, chunk_size=chunk_size, overlap=overlap)]


async def process_document_background(
    file_path: str,
    filename: str,
    visibility: str = "admin_only",
    user_id: Optional[str] = None,
    *,
    strict_local_only: bool = False,
    doc_family_id: Optional[str] = None,
    display_name: Optional[str] = None,
    effective_date: Optional[str] = None,
    intended_approved: Optional[int] = None,
    precreated_staging_id: Optional[int] = None,
    precreated_doc_version: Optional[int] = None,
    prearchived_rel_path: Optional[str] = None,
    content_bytes: Optional[bytes] = None,
):
    """Background ingestion & zero-downtime delta sync handler."""
    try:
        raw_bytes = content_bytes
        if raw_bytes is None:
            with open(file_path, "rb") as f:
                raw_bytes = f.read()

        res = await sync_document_version(
            upload_dir=UPLOAD_DIR,
            original_filename=filename,
            content_bytes=raw_bytes,
            visibility=visibility,
            strict_local_only=strict_local_only,
            doc_family_id=doc_family_id,
            display_name=display_name,
            is_approved=intended_approved,
            effective_date=effective_date,
            user_id=user_id,
            allow_unchanged_short_circuit=(precreated_staging_id is None),
            precreated_staging_id=precreated_staging_id,
            precreated_doc_version=precreated_doc_version,
            prearchived_rel_path=prearchived_rel_path,
        )
        print(
            f"[Ingestion Complete] {filename} v{res.get('doc_version')} status={res.get('status')} "
            f"(chunks={res.get('chunk_count')}, reused={res.get('reused_chunks')}, embedded={res.get('embedded_chunks')})"
        )
        return res
    except Exception as exc:
        print(f"[Ingestion Failed] Error processing {filename}: {exc}")
        if precreated_staging_id is not None:
            await mark_version_failed(
                precreated_staging_id,
                status_label=f"failed: {str(exc)[:220]}",
                version_status="failed",
                error_detail=str(exc),
            )
        return {"status": "failed", "error": str(exc)}


async def delete_family_everywhere(identifier: str) -> str:
    """Purge archives, SQLite rows, Qdrant chunks, and offline KB chunks for a document family."""
    clean_ident = os.path.basename(identifier) if "/" in identifier or "\\" in identifier else identifier
    doc = await get_document(clean_ident) or await get_document(identifier)
    fam_id = doc.get("doc_family_id") if doc else None
    filenames: list[str] = []
    if fam_id:
        versions = await list_document_versions(fam_id)
        filenames = [str(v.get("filename") or "") for v in versions if v.get("filename")]
    elif doc and doc.get("filename"):
        filenames = [str(doc["filename"])]
    else:
        filenames = [os.path.basename(clean_ident)]

    delete_family_archives(UPLOAD_DIR, fam_id, filenames)
    await delete_document(fam_id or clean_ident)
    bump_kb_acl_version()

    await delete_document_family_in_qdrant(filenames[0] if filenames else clean_ident, doc_family_id=fam_id)
    for fn in filenames[1:]:
        await delete_document_family_in_qdrant(fn, doc_family_id=fam_id)

    try:
        from app.services.offline_rag_pipeline import OfflineRAGConfig, get_offline_rag_pipeline
        pipeline = get_offline_rag_pipeline()
        if pipeline is not None:
            cfg = OfflineRAGConfig(embed_model=getattr(settings, "OFFLINE_EMBED_MODEL", "qwen3-embedding:0.6b"))
            await pipeline.delete_document_family(cfg, doc_family_id=fam_id, doc_title=filenames[0] if filenames else clean_ident)
    except Exception:
        pass

    return (doc or {}).get("filename") or os.path.basename(clean_ident)


async def handle_document_upload(
    *,
    background_tasks: BackgroundTasks,
    file: UploadFile,
    visibility: str,
    strict_local_only: bool,
    display_name: Optional[str],
    effective_date: Optional[str],
    current_user: AuthenticatedUser,
    auth_db: Optional[Session] = None,
    doc_family_id: Optional[str] = None,
    run_inline: bool = False,
) -> dict:
    try:
        vis = normalize_visibility(visibility)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    clean_name = os.path.basename((file.filename or "").strip())
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 50 MB limit.")

    try:
        fmt = validate_upload_bytes(clean_name, content)
    except DocumentValidationError as dve:
        raise HTTPException(status_code=400, detail=str(dve))

    if run_inline:
        res = await sync_document_version(
            upload_dir=UPLOAD_DIR,
            original_filename=clean_name,
            content_bytes=content,
            visibility=vis,
            strict_local_only=bool(strict_local_only),
            doc_family_id=doc_family_id,
            display_name=display_name,
            effective_date=effective_date,
            user_id=current_user.id,
        )
        if auth_db is not None and res.get("status") in ("indexed", "unchanged"):
            record_audit_event(
                auth_db,
                actor_email=current_user.email,
                action="DOCUMENT_VERSION_UPLOADED",
                target=f"{res.get('filename')} (v{res.get('doc_version')})",
                details=(
                    f"family={res.get('doc_family_id')} status={res.get('status')} "
                    f"reused={res.get('reused_chunks', 0)} embedded={res.get('embedded_chunks', 0)} "
                    f"deleted={res.get('deleted_chunks', 0)} strict_local={bool(strict_local_only)}"
                ),
            )
            auth_db.commit()
        return res

    # Fast hash short-circuit check when uploading via queued endpoint
    existing = await get_document(doc_family_id or clean_name)
    fam_id = doc_family_id or (existing.get("doc_family_id") if existing else None)
    file_hash = sha256_bytes(content)
    if (
        existing
        and existing.get("version_status") == "active"
        and existing.get("file_sha256") == file_hash
        and int(existing.get("chunk_count") or 0) > 0
        and existing.get("filename") == clean_name
    ):
        res = await sync_document_version(
            upload_dir=UPLOAD_DIR,
            original_filename=clean_name,
            content_bytes=content,
            visibility=vis,
            strict_local_only=bool(strict_local_only),
            doc_family_id=fam_id,
            display_name=display_name,
            effective_date=effective_date,
            user_id=current_user.id,
        )
        return res

    import uuid
    target_fam = fam_id or str(uuid.uuid4())
    new_ver = await get_next_version_number(target_fam)
    rel_stored, abs_stored = save_version_archive(UPLOAD_DIR, target_fam, new_ver, clean_name, content)
    eff_disp = (display_name or (existing or {}).get("display_name") or clean_name).strip()
    eff_approved = int((existing or {}).get("is_approved", 1) or 1)
    staging_id = await insert_staging_document_version(
        doc_family_id=target_fam,
        filename=clean_name,
        display_name=eff_disp,
        doc_version=new_ver,
        file_sha256=file_hash,
        format_type=fmt or infer_format_type(clean_name),
        stored_path=rel_stored,
        visibility=vis,
        is_approved=0,
        version_status="indexing",
        status="indexing",
        strict_local_only=1 if strict_local_only else 0,
        effective_date=effective_date,
    )
    bump_kb_acl_version()
    background_tasks.add_task(
        process_document_background,
        abs_stored,
        clean_name,
        vis,
        current_user.id,
        strict_local_only=bool(strict_local_only),
        doc_family_id=target_fam,
        display_name=eff_disp,
        effective_date=effective_date,
        intended_approved=eff_approved,
        precreated_staging_id=staging_id,
        precreated_doc_version=new_ver,
        prearchived_rel_path=rel_stored,
        content_bytes=content,
    )

    return {
        "status": "queued",
        "message": f"Document '{clean_name}' uploaded successfully. Background indexing started.",
        "filename": clean_name,
        "display_name": eff_disp,
        "doc_family_id": target_fam,
        "doc_version": new_ver,
        "format_type": fmt,
        "visibility": vis,
        "strict_local_only": bool(strict_local_only),
    }


@router.post("/upload", status_code=202)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    visibility: str = Form("admin_only"),
    strict_local_only: bool = Form(False),
    display_name: Optional[str] = Form(None),
    effective_date: Optional[str] = Form(None),
    current_user: AuthenticatedUser = Depends(require_admin),
):
    return await handle_document_upload(
        background_tasks=background_tasks,
        file=file,
        visibility=visibility,
        strict_local_only=strict_local_only,
        display_name=display_name,
        effective_date=effective_date,
        current_user=current_user,
    )


@router.get("/documents")
async def get_uploaded_documents():
    docs = await list_documents()
    return {"documents": docs}


@router.delete("/documents/{filename}")
async def remove_document(filename: str):
    deleted_name = await delete_family_everywhere(filename)
    return {"status": "deleted", "filename": deleted_name}
