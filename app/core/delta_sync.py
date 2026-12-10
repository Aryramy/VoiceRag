"""Zero-downtime chunk-hash delta sync, version archiving, and rollback engine."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import uuid
import weakref
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from qdrant_client.models import (
    FieldCondition,
    Filter,
    MatchValue,
    PointIdsList,
    PointStruct,
    SetPayload,
    SetPayloadOperation,
    SparseVector,
)

from app.auth.acl import bump_kb_acl_version, normalize_visibility
from app.config import settings
from app.core.database import (
    commit_version_cutover,
    get_document,
    get_document_version,
    get_next_version_number,
    insert_staging_document_version,
    mark_version_failed,
    reset_telemetry_context,
    set_telemetry_context,
)
from app.core.document_parser import (
    DocumentValidationError,
    chunk_parsed_segments,
    infer_format_type,
    parse_document,
)
from app.core.qdrant_client import (
    COLLECTION_NAME,
    DENSE_MODEL_NAME,
    _record_qdrant_telemetry,
    embed_texts_for_provider,
    get_active_collection_info,
    get_dense_embeddings,
    get_sparse_embeddings,
    init_qdrant,
    resolve_embedding_specs,
    set_document_strict_local_in_qdrant,
    set_document_visibility_in_qdrant,
)

logger = logging.getLogger("delta_sync")

# Event-loop-safe per-doc_family_id mutex locks preventing concurrent version races
_LOOP_FAMILY_LOCKS: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, Dict[str, asyncio.Lock]]" = (
    weakref.WeakKeyDictionary()
)


def get_family_lock(doc_family_id: str) -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    fam_map = _LOOP_FAMILY_LOCKS.get(loop)
    if fam_map is None:
        fam_map = {}
        _LOOP_FAMILY_LOCKS[loop] = fam_map
    lock = fam_map.get(doc_family_id)
    if lock is None:
        lock = asyncio.Lock()
        fam_map[doc_family_id] = lock
    return lock


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def short_safe_filename(filename: str, max_total_len: int = 60) -> str:
    """Sanitize and bound archived filenames so Windows MAX_PATH is never exceeded."""
    base = os.path.basename((filename or "document").strip())
    stem, ext = os.path.splitext(base)
    clean_ext = re.sub(r"[^A-Za-z0-9.]", "", ext)[:12]
    clean_stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem).strip("._-") or "doc"
    max_stem = max(8, max_total_len - len(clean_ext))
    if len(clean_stem) > max_stem:
        clean_stem = clean_stem[:max_stem].rstrip("._-") or "doc"
    return f"{clean_stem}{clean_ext}"


def save_version_archive(
    upload_dir: str,
    doc_family_id: str,
    doc_version: int,
    original_filename: str,
    content_bytes: bytes,
) -> Tuple[str, str]:
    """Persist immutable version snapshot under <upload_dir>/.versions/<family>/v<N>_<short_name>."""
    short_name = short_safe_filename(original_filename, max_total_len=60)
    rel_dir = Path(".versions") / doc_family_id
    abs_dir = Path(upload_dir) / rel_dir
    abs_dir.mkdir(parents=True, exist_ok=True)
    ver_name = f"v{int(doc_version)}_{short_name}"
    abs_path = abs_dir / ver_name
    abs_path.write_bytes(content_bytes)
    rel_posix = (rel_dir / ver_name).as_posix()
    return rel_posix, str(abs_path)


def resolve_stored_file_path(upload_dir: str, stored_path: Optional[str], fallback_filename: str) -> Optional[str]:
    """Resolve safe absolute path inside upload_dir for stored_path or legacy filename."""
    root = Path(upload_dir).resolve()
    if stored_path:
        cand = (root / stored_path).resolve()
        try:
            cand.relative_to(root)
            if cand.is_file():
                return str(cand)
        except ValueError:
            pass
    if fallback_filename:
        cand2 = (root / os.path.basename(fallback_filename)).resolve()
        try:
            cand2.relative_to(root)
            if cand2.is_file():
                return str(cand2)
        except ValueError:
            pass
    return None


def delete_family_archives(upload_dir: str, doc_family_id: Optional[str], filenames: List[str]) -> None:
    """Remove version archive folder and any legacy flat files belonging to a deleted family."""
    root = Path(upload_dir).resolve()
    if doc_family_id:
        ver_dir = (root / ".versions" / str(doc_family_id)).resolve()
        try:
            ver_dir.relative_to(root)
            if ver_dir.exists():
                shutil.rmtree(ver_dir, ignore_errors=True)
        except ValueError:
            pass
    for fname in filenames:
        if not fname:
            continue
        p = (root / os.path.basename(fname)).resolve()
        try:
            p.relative_to(root)
            if p.is_file():
                p.unlink()
        except Exception:
            pass


def _canonical_section_for_hash(section_path: str) -> str:
    """Strip shifting PDF page numbers / slide numbers from section key so page shifts keep identical hashes."""
    sec = re.sub(r"\s+", " ", (section_path or "General")).strip()
    if re.match(r"^Page\s+\d+\s*\(Table\)$", sec, re.IGNORECASE):
        return "PDF Table"
    if re.match(r"^Page\s+\d+\s*\(OCR\)$", sec, re.IGNORECASE):
        return "PDF OCR"
    if re.match(r"^Page\s+\d+$", sec, re.IGNORECASE):
        return "PDF Page"
    return sec


def normalize_chunk_for_hash(section_path: str, text: str) -> str:
    norm_sec = _canonical_section_for_hash(section_path)
    # Strip propagated [Document: ... | Header: ...] prefix so renames never bust unchanged body hashes
    body_only = re.sub(r"^\s*\[(?:Document|Header):[^\]]+\]\s*", "", text or "")
    norm_txt = re.sub(r"\s+", " ", body_only).strip()
    return f"{norm_sec}|{norm_txt}"


def build_compact_toc(
    chunks: List[Dict[str, Any]],
    *,
    max_entries: int = 350,
    max_json_bytes: int = 36000,
) -> List[Dict[str, str]]:
    """Build a compact deduplicated section outline for up to 1,000-page documents.

    Omits redundant source_locator when identical to section_path and preserves both
    opening sections and tail appendices/annexes/schedules if thinning is needed.
    """
    if not chunks:
        return []
    toc: List[Dict[str, str]] = []
    seen: set = set()
    for ch in chunks:
        sec = re.sub(r"\s+", " ", str(ch.get("section_path") or ch.get("section_title") or "")).strip()
        loc = re.sub(r"\s+", " ", str(ch.get("source_locator") or "")).strip()
        if not sec and not loc:
            continue
        if sec.lower() == "general" and loc.lower() in ("", "general"):
            continue
        key = (sec.lower(), loc.lower())
        if key in seen:
            continue
        seen.add(key)
        entry: Dict[str, str] = {"section_path": sec[:200]}
        if loc and loc.lower() != sec.lower():
            entry["source_locator"] = loc[:120]
        toc.append(entry)

    # Evenly thin interior entries if over max_entries while keeping head + tail (appendices/exhibits)
    if len(toc) > max_entries:
        head_keep = min(40, max_entries // 4)
        tail_keep = min(60, max_entries // 4)
        mid_budget = max(1, max_entries - head_keep - tail_keep)
        mid_slice = toc[head_keep : len(toc) - tail_keep]
        step = max(1, len(mid_slice) // mid_budget)
        toc = toc[:head_keep] + mid_slice[::step][:mid_budget] + toc[len(toc) - tail_keep :]

    while len(toc) > 4 and len(json.dumps(toc, ensure_ascii=False).encode("utf-8")) > max_json_bytes:
        # Drop middle entries first so opening sections and tail appendices are preserved
        toc.pop(len(toc) // 2)
    return toc


def compute_chunk_hashes(chunks: List[Dict[str, Any]]) -> List[str]:
    """Compute deterministic occurrence-disambiguated chunk hashes excluding page/row numbers."""
    counts: Dict[str, int] = {}
    hashes: List[str] = []
    for ch in chunks:
        base = normalize_chunk_for_hash(
            str(ch.get("section_path") or ch.get("section_title") or "General"),
            str(ch.get("text") or ""),
        )
        occ = counts.get(base, 0)
        counts[base] = occ + 1
        hashes.append(hashlib.sha256(f"{base}#{occ}".encode("utf-8")).hexdigest())
    return hashes


async def _fetch_active_qdrant_points(
    qc: Any,
    doc_family_id: str,
    fallback_filenames: List[str],
) -> List[Any]:
    should = [FieldCondition(key="doc_family_id", match=MatchValue(value=doc_family_id))]
    for fn in fallback_filenames:
        if fn:
            should.append(FieldCondition(key="source_file", match=MatchValue(value=fn)))
            should.append(FieldCondition(key="source", match=MatchValue(value=fn)))

    pts_out: List[Any] = []
    offset = None
    while True:
        pts, next_offset = await qc.scroll(
            collection_name=COLLECTION_NAME,
            scroll_filter=Filter(should=should),
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for pt in pts:
            pl = pt.payload or {}
            if pl.get("is_active") is False:
                continue
            pts_out.append(pt)
        if next_offset is None:
            break
        offset = next_offset
    return pts_out


async def _cleanup_staged_qdrant_points(qc: Any, doc_family_id: str, doc_version: int, staged_ids: List[str]) -> None:
    if qc is None:
        return
    try:
        await qc.delete(
            collection_name=COLLECTION_NAME,
            points_selector=Filter(
                must=[
                    FieldCondition(key="doc_family_id", match=MatchValue(value=doc_family_id)),
                    FieldCondition(key="doc_version", match=MatchValue(value=int(doc_version))),
                    FieldCondition(key="is_active", match=MatchValue(value=False)),
                ]
            ),
        )
    except Exception:
        if staged_ids:
            try:
                await qc.delete(collection_name=COLLECTION_NAME, points_selector=PointIdsList(points=staged_ids))
            except Exception:
                pass


async def _sync_offline_kb_if_ready(
    *,
    chunks: List[Dict[str, Any]],
    doc_family_id: str,
    filename: str,
    display_name: str,
    doc_version: int,
    visibility: str,
    is_approved: bool,
    strict_local_only: bool,
    effective_date: str,
) -> None:
    """Keep offline Ollama Qdrant collection in sync when active so Offline Ollama never serves stale v1."""
    try:
        from app.services.offline_rag_pipeline import OfflineRAGConfig, get_offline_rag_pipeline

        pipeline = get_offline_rag_pipeline()
        if pipeline is None:
            return
        # Only sync automatically if an offline kb_offline_* collection already exists on disk
        try:
            colls = await pipeline._call_qdrant("get_collections")
            has_offline_coll = any(
                c.name.startswith("kb_offline_") for c in getattr(colls, "collections", [])
            )
        except Exception:
            has_offline_coll = False
        if not has_offline_coll and settings.effective_llm_provider != "local":
            return

        ollama_url = "http://127.0.0.1:11434"
        if settings.LOCAL_LLM_URL and "11434" in str(settings.LOCAL_LLM_URL):
            ollama_url = settings.LOCAL_LLM_URL
        cfg = OfflineRAGConfig(
            ollama_base_url=ollama_url,
            embed_model=getattr(settings, "OFFLINE_EMBED_MODEL", "qwen3-embedding:0.6b"),
            rerank_enabled=bool(getattr(settings, "OFFLINE_RERANK_ENABLED", True)),
            rerank_model=getattr(settings, "OFFLINE_RERANK_MODEL", "BAAI/bge-reranker-v2-m3"),
        )
        await pipeline.sync_chunks_delta(
            cfg,
            chunks=chunks,
            doc_family_id=doc_family_id,
            doc_title=filename,
            display_name=display_name,
            doc_version=doc_version,
            visibility=visibility,
            is_approved=is_approved,
            strict_local_only=strict_local_only,
            effective_date=effective_date,
        )
    except Exception as exc:
        logger.debug(f"[OfflineKBSync] Non-fatal offline sync skipped for {filename}: {exc}")


async def _embed_batch(texts: List[str], *, strict_local_only: bool) -> Tuple[List[List[float]], List[Any]]:
    coll_info = await get_active_collection_info(COLLECTION_NAME)
    active_dim = int(coll_info.get("dense_dim", 384) or 384)
    emb_prov = getattr(settings, "effective_embedding_provider", "local")
    emb_model = getattr(settings, "effective_embedding_model", DENSE_MODEL_NAME)

    if strict_local_only and (active_dim != 384 or emb_prov != "local"):
        raise RuntimeError(
            "Strict Local-Only documents cannot be sent to cloud embedding providers. "
            "Switch EMBEDDING_PROVIDER to local FastEmbed or upload without strict_local_only."
        )

    if active_dim == 768 and getattr(settings, "GEMINI_API_KEY", ""):
        dense_vecs = await embed_texts_for_provider(texts, "gemini", "text-embedding-004")
    elif active_dim in (1536, 3072) and (getattr(settings, "effective_embedding_api_key", "") or getattr(settings, "OPENAI_API_KEY", "")):
        _, _, canon = resolve_embedding_specs(emb_model, emb_prov)
        dense_vecs = await embed_texts_for_provider(texts, emb_prov, canon)
    else:
        import time as _time
        t0 = _time.perf_counter()
        dense_vecs = await asyncio.to_thread(get_dense_embeddings().embed_documents, texts)
        _record_qdrant_telemetry(
            capability="embedding",
            operation="kb_embed_ingest",
            channel_override="ingestion",
            provider="local",
            model_id=DENSE_MODEL_NAME,
            input_tokens=sum(max(1, len(t) // 4) for t in texts),
            usage_source="estimated_chars",
            latency_ms=(_time.perf_counter() - t0) * 1000,
        )

    sparse_vecs = await asyncio.to_thread(lambda: list(get_sparse_embeddings().embed(texts)))
    return dense_vecs, sparse_vecs


async def sync_document_version(
    *,
    upload_dir: str,
    original_filename: str,
    content_bytes: bytes,
    visibility: str = "admin_only",
    strict_local_only: bool = False,
    doc_family_id: Optional[str] = None,
    display_name: Optional[str] = None,
    is_approved: Optional[int] = None,
    effective_date: Optional[str] = None,
    user_id: Optional[str] = None,
    allow_unchanged_short_circuit: bool = True,
    precreated_staging_id: Optional[int] = None,
    precreated_doc_version: Optional[int] = None,
    prearchived_rel_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute full zero-downtime versioned ingestion + chunk-hash delta sync + atomic cutover."""
    clean_name = os.path.basename((original_filename or "").strip())
    if not clean_name:
        raise DocumentValidationError("Filename cannot be empty.")

    try:
        vis = normalize_visibility(visibility)
    except ValueError:
        vis = "admin_only"

    existing_doc = await get_document(doc_family_id or clean_name)
    fam_id = (
        doc_family_id
        or (existing_doc.get("doc_family_id") if existing_doc else None)
        or str(uuid.uuid4())
    )

    lock = get_family_lock(fam_id)
    async with lock:
        # Re-read inside family lock in case another concurrent upload finished just ahead
        existing_active = await get_document(fam_id)
        if existing_active and existing_active.get("version_status") != "active":
            existing_active = None

        file_hash = sha256_bytes(content_bytes)
        fmt = infer_format_type(clean_name)
        eff_approved = int(is_approved) if is_approved is not None else int((existing_active or {}).get("is_approved", 1) or 1)
        eff_disp = (display_name or (existing_active or {}).get("display_name") or clean_name).strip()
        eff_date = effective_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")

        # Step 1: Identical file SHA-256 short-circuit (0 embeddings burned)
        qc = await init_qdrant()
        if (
            allow_unchanged_short_circuit
            and existing_active is not None
            and existing_active.get("file_sha256") == file_hash
            and int(existing_active.get("chunk_count") or 0) > 0
            and existing_active.get("filename") == clean_name
            and precreated_staging_id is None
        ):
            existing_strict = bool(int(existing_active.get("strict_local_only") or 0))
            if vis != existing_active.get("visibility") and qc is not None:
                await set_document_visibility_in_qdrant(clean_name, vis, doc_family_id=fam_id)
            if bool(strict_local_only) != existing_strict and qc is not None:
                await set_document_strict_local_in_qdrant(clean_name, bool(strict_local_only), doc_family_id=fam_id)
            if vis != existing_active.get("visibility") or bool(strict_local_only) != existing_strict:
                from app.core.database import set_document_strict_local_only, set_document_visibility
                await set_document_visibility(fam_id, vis, sync_status="synced")
                await set_document_strict_local_only(fam_id, bool(strict_local_only))
                bump_kb_acl_version()

            return {
                "status": "unchanged",
                "doc_family_id": fam_id,
                "doc_version": int(existing_active.get("doc_version") or 1),
                "filename": clean_name,
                "display_name": eff_disp,
                "chunk_count": int(existing_active.get("chunk_count") or 0),
                "reused_chunks": int(existing_active.get("chunk_count") or 0),
                "embedded_chunks": 0,
                "deleted_chunks": 0,
            }

        # Step 2: Archive file and ensure staging DB row exists (no SQLite txn held during parse/embed)
        new_ver = precreated_doc_version or await get_next_version_number(fam_id)
        if prearchived_rel_path:
            rel_stored = prearchived_rel_path
            abs_stored = str((Path(upload_dir).resolve() / prearchived_rel_path).resolve())
        else:
            rel_stored, abs_stored = save_version_archive(upload_dir, fam_id, new_ver, clean_name, content_bytes)

        if precreated_staging_id is not None:
            staging_row_id = precreated_staging_id
        else:
            staging_row_id = await insert_staging_document_version(
                doc_family_id=fam_id,
                filename=clean_name,
                display_name=eff_disp,
                doc_version=new_ver,
                file_sha256=file_hash,
                format_type=fmt,
                stored_path=rel_stored,
                visibility=vis,
                is_approved=0,
                version_status="indexing",
                status="indexing",
                strict_local_only=1 if strict_local_only else 0,
                effective_date=eff_date,
            )

        staged_point_ids: List[str] = []
        tel_token = set_telemetry_context(user_id=user_id, channel="ingestion", operation="kb_embed_ingest")
        try:
            # Step 3: Parse & chunk cleanly outside DB lock
            parsed = await parse_document(
                abs_stored,
                filename=clean_name,
                strict_local_only=bool(strict_local_only),
                user_id=user_id,
            )
            if parsed.needs_ocr or not parsed.segments:
                err_msg = parsed.error_message or "Document yielded 0 usable chunks."
                is_scan_fmt = fmt in ("pdf", "image") or bool(parsed.needs_ocr)
                v_status = "needs_ocr" if is_scan_fmt else "failed"
                s_label = "needs_ocr" if is_scan_fmt else f"failed: {err_msg[:200]}"
                await mark_version_failed(
                    staging_row_id,
                    status_label=s_label,
                    version_status=v_status,
                    error_detail=err_msg,
                )
                return {
                    "status": s_label,
                    "version_status": v_status,
                    "doc_family_id": fam_id,
                    "doc_version": new_ver,
                    "filename": clean_name,
                    "display_name": eff_disp,
                    "chunk_count": 0,
                    "reused_chunks": 0,
                    "embedded_chunks": 0,
                    "deleted_chunks": 0,
                    "error": err_msg,
                }

            chunks = chunk_parsed_segments(parsed.segments, display_name=eff_disp)
            if not chunks:
                err_msg = "Document produced 0 text chunks after splitting."
                await mark_version_failed(staging_row_id, status_label=f"failed: {err_msg}", error_detail=err_msg)
                return {
                    "status": "failed",
                    "version_status": "failed",
                    "doc_family_id": fam_id,
                    "doc_version": new_ver,
                    "filename": clean_name,
                    "chunk_count": 0,
                    "error": err_msg,
                }

            chunk_hashes = compute_chunk_hashes(chunks)
            for c, chash in zip(chunks, chunk_hashes):
                c["chunk_hash"] = chash

            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            # Step 4: Diff against currently active Qdrant points
            fallback_names = [clean_name]
            if existing_active and existing_active.get("filename") and existing_active["filename"] != clean_name:
                fallback_names.append(str(existing_active["filename"]))

            existing_pts = await _fetch_active_qdrant_points(qc, fam_id, fallback_names) if qc else []
            existing_by_hash: Dict[str, List[Any]] = {}
            for pt in existing_pts:
                ch = (pt.payload or {}).get("chunk_hash")
                if ch:
                    existing_by_hash.setdefault(str(ch), []).append(pt)

            kept_ids: set = set()
            reused_updates: List[Tuple[Any, Dict[str, Any]]] = []
            to_embed: List[Tuple[Dict[str, Any], str]] = []

            for c, chash in zip(chunks, chunk_hashes):
                pool = existing_by_hash.get(chash)
                new_meta = {
                    "doc_family_id": fam_id,
                    "doc_version": int(new_ver),
                    "source_file": clean_name,
                    "source": clean_name,
                    "display_name": eff_disp,
                    "source_locator": c["source_locator"],
                    "section_path": c["section_path"],
                    "page_number": c.get("page_number"),
                    "content_type": c.get("content_type", "prose"),
                    "chunk_index": int(c["chunk_index"]),
                    "chunk_hash": chash,
                    "effective_date": eff_date,
                    "updated_at": now_iso,
                    "visibility": vis,
                    "is_approved": bool(eff_approved),
                    "strict_local_only": bool(strict_local_only),
                    "is_active": True,
                }
                if pool:
                    matched_pt = pool.pop(0)
                    kept_ids.add(matched_pt.id)
                    reused_updates.append((matched_pt.id, new_meta))
                else:
                    to_embed.append((c, chash))

            obsolete_ids = [pt.id for pt in existing_pts if pt.id not in kept_ids]

            # Step 5: Batch embed added/modified chunks & upsert STAGED (is_active=False)
            if qc is not None and to_embed:
                batch_sz = max(16, min(64, int(getattr(settings, "CHUNK_EMBED_BATCH_SIZE", 48))))
                for start in range(0, len(to_embed), batch_sz):
                    batch = to_embed[start : start + batch_sz]
                    b_texts = [item[0]["text"] for item in batch]
                    dense_vecs, sparse_vecs = await _embed_batch(b_texts, strict_local_only=bool(strict_local_only))
                    points: List[PointStruct] = []
                    for (c, chash), d_vec, s_vec in zip(batch, dense_vecs, sparse_vecs):
                        pid = str(uuid.uuid4())
                        staged_point_ids.append(pid)
                        points.append(
                            PointStruct(
                                id=pid,
                                vector={
                                    "dense": d_vec,
                                    "sparse": SparseVector(
                                        indices=s_vec.indices.tolist(),
                                        values=s_vec.values.tolist(),
                                    ),
                                },
                                payload={
                                    "page_content": c["text"],
                                    "text": c["text"],
                                    "doc_family_id": fam_id,
                                    "doc_version": int(new_ver),
                                    "source_file": clean_name,
                                    "source": clean_name,
                                    "display_name": eff_disp,
                                    "source_locator": c["source_locator"],
                                    "section_path": c["section_path"],
                                    "page_number": c.get("page_number"),
                                    "content_type": c.get("content_type", "prose"),
                                    "chunk_index": int(c["chunk_index"]),
                                    "chunk_hash": chash,
                                    "effective_date": eff_date,
                                    "updated_at": now_iso,
                                    "visibility": vis,
                                    "is_approved": bool(eff_approved),
                                    "strict_local_only": bool(strict_local_only),
                                    "is_active": False,
                                },
                            )
                        )
                    await qc.upsert(collection_name=COLLECTION_NAME, points=points)

            # Step 6: Atomic cutover & cleanup
            if qc is not None:
                batch_ops: List[SetPayloadOperation] = []
                if staged_point_ids:
                    batch_ops.append(
                        SetPayloadOperation(
                            set_payload=SetPayload(payload={"is_active": True}, points=staged_point_ids)
                        )
                    )
                if obsolete_ids:
                    batch_ops.append(
                        SetPayloadOperation(
                            set_payload=SetPayload(payload={"is_active": False}, points=obsolete_ids)
                        )
                    )
                for pid, meta_pl in reused_updates:
                    batch_ops.append(
                        SetPayloadOperation(
                            set_payload=SetPayload(payload=meta_pl, points=[pid])
                        )
                    )

                used_batch_api = False
                if batch_ops:
                    try:
                        await qc.batch_update_points(
                            collection_name=COLLECTION_NAME,
                            update_operations=batch_ops,
                        )
                        used_batch_api = True
                    except NotImplementedError:
                        used_batch_api = False

                if not used_batch_api:
                    if staged_point_ids:
                        await qc.set_payload(
                            collection_name=COLLECTION_NAME,
                            payload={"is_active": True},
                            points=staged_point_ids,
                        )
                    for pid, meta_pl in reused_updates:
                        await qc.set_payload(
                            collection_name=COLLECTION_NAME,
                            payload=meta_pl,
                            points=[pid],
                        )
                    # Note: obsolete deactivation runs right after SQLite commit in fallback mode too

            toc_entries = build_compact_toc(chunks)
            toc_json_str = json.dumps(toc_entries, ensure_ascii=False)

            committed_row = await commit_version_cutover(
                row_id=staging_row_id,
                doc_family_id=fam_id,
                chunk_count=len(chunks),
                delta_reused_chunks=len(reused_updates),
                delta_embedded_chunks=len(to_embed),
                delta_deleted_chunks=len(obsolete_ids),
                stored_path=rel_stored,
                file_sha256=file_hash,
                visibility=vis,
                is_approved=eff_approved,
                strict_local_only=1 if strict_local_only else 0,
                display_name=eff_disp,
                effective_date=eff_date,
                toc_json=toc_json_str,
            )

            # Delete obsolete Qdrant points AFTER SQLite commit so active queries stay consistent & Qdrant stays lean
            if qc is not None and obsolete_ids:
                try:
                    await qc.set_payload(
                        collection_name=COLLECTION_NAME,
                        payload={"is_active": False},
                        points=obsolete_ids,
                    )
                    await qc.delete(
                        collection_name=COLLECTION_NAME,
                        points_selector=PointIdsList(points=obsolete_ids),
                    )
                except Exception as del_err:
                    logger.warning(f"[DeltaSync] Non-fatal obsolete point cleanup warning for {clean_name}: {del_err}")

            # Keep legacy top-level file copy updated cleanly if any existing flat path was used
            try:
                flat_path = Path(upload_dir) / clean_name
                if existing_active is None or flat_path.exists():
                    flat_path.write_bytes(content_bytes)
            except Exception:
                pass

            bump_kb_acl_version()

            await _sync_offline_kb_if_ready(
                chunks=chunks,
                doc_family_id=fam_id,
                filename=clean_name,
                display_name=eff_disp,
                doc_version=int(new_ver),
                visibility=vis,
                is_approved=bool(eff_approved),
                strict_local_only=bool(strict_local_only),
                effective_date=eff_date,
            )

            logger.info(
                f"[DeltaSync] Cutover complete for '{clean_name}' (family={fam_id}, v{new_ver}): "
                f"total={len(chunks)}, reused={len(reused_updates)}, embedded={len(to_embed)}, deleted={len(obsolete_ids)}"
            )
            return {
                "status": "indexed",
                "version_status": "active",
                "doc_family_id": fam_id,
                "doc_version": int(new_ver),
                "filename": clean_name,
                "display_name": eff_disp,
                "format_type": fmt,
                "chunk_count": len(chunks),
                "reused_chunks": len(reused_updates),
                "embedded_chunks": len(to_embed),
                "deleted_chunks": len(obsolete_ids),
                "document": committed_row,
            }

        except Exception as exc:
            logger.error(f"[DeltaSync] Rollback triggered for {clean_name} v{new_ver}: {exc}", exc_info=True)
            await _cleanup_staged_qdrant_points(qc, fam_id, int(new_ver), staged_point_ids)
            await mark_version_failed(
                staging_row_id,
                status_label=f"failed: {str(exc)[:220]}",
                version_status="failed",
                error_detail=str(exc),
            )
            return {
                "status": "failed",
                "version_status": "failed",
                "doc_family_id": fam_id,
                "doc_version": int(new_ver),
                "filename": clean_name,
                "chunk_count": 0,
                "reused_chunks": 0,
                "embedded_chunks": 0,
                "deleted_chunks": 0,
                "error": str(exc),
            }
        finally:
            reset_telemetry_context(tel_token)


async def rollback_document_version(
    *,
    upload_dir: str,
    doc_family_id: str,
    target_version: int,
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Promote an archived historical version back to head as v(N+1) via zero-downtime delta sync."""
    target_row = await get_document_version(doc_family_id, target_version)
    if not target_row:
        raise FileNotFoundError(f"Version v{target_version} not found for family {doc_family_id}.")

    file_path = resolve_stored_file_path(upload_dir, target_row.get("stored_path"), target_row.get("filename") or "")
    if not file_path:
        raise FileNotFoundError(
            f"Archived source file for v{target_version} ({target_row.get('filename')}) is no longer on disk."
        )

    content_bytes = Path(file_path).read_bytes()
    active_row = await get_document(doc_family_id)
    vis = (active_row or target_row).get("visibility") or "admin_only"
    if vis not in ("public", "admin_only"):
        vis = "admin_only"
    eff_approved = int((active_row or target_row).get("is_approved", 1) or 1)
    strict_local = bool(int((active_row or target_row).get("strict_local_only", 0) or 0))
    disp = target_row.get("display_name") or target_row.get("filename") or "Document"

    return await sync_document_version(
        upload_dir=upload_dir,
        original_filename=target_row["filename"],
        content_bytes=content_bytes,
        visibility=vis,
        strict_local_only=strict_local,
        doc_family_id=doc_family_id,
        display_name=disp,
        is_approved=eff_approved,
        user_id=user_id,
        allow_unchanged_short_circuit=False,
    )
