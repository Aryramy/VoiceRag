"""Enterprise Branding & White-Labeling service, validation, and hardened asset storage."""

import hashlib
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.auth.audit import record_audit_event
from app.auth.models import BrandingSettings
from app.auth.schemas import BrandingPublicResponse, BrandingStarterPrompt, BrandingUpdateRequest
from app.config import settings

logger = logging.getLogger("branding")

DEFAULT_STARTER_PROMPTS: List[Dict[str, str]] = [
    {
        "title": "Emergency Task SLA Policy",
        "query": "What is the emergency task SLA policy and how should urgent requests be handled?",
    },
    {
        "title": "Compressed Delivery (Section 2.3)",
        "query": "Explain compressed delivery requirements under Section 2.3 of the SLA.",
    },
    {
        "title": "Priority Escalation Workflow",
        "query": "What is the required procedure for escalating critical priority tasks?",
    },
]

BRANDING_DEFAULTS: Dict[str, Any] = {
    "app_title": "VoiceRag",
    "app_subtitle": "Enterprise AI Voice & Knowledge Assistant",
    "app_description": "Multilingual voice and document RAG platform.",
    "organization_name": "",
    "admin_portal_title": "Control Plane",
    "primary_color": "#2563EB",
    "accent_color": "#4F46E5",
    "default_theme": "dark",
    "welcome_headline": "What can I help you find?",
    "welcome_subtext": "Voice-first grounded answers backed by verified internal documentation.",
    "starter_prompts": DEFAULT_STARTER_PROMPTS,
    "ai_disclaimer": "",
    "login_notice": "",
    "support_email": "",
    "support_url": "",
    "privacy_url": "",
    "terms_url": "",
    "copyright_text": "",
}

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
EMAIL_RE = re.compile(r"^[^@\s<>()\[\],;:\\\"]+@[^@\s<>()\[\],;:\\\"]+\.[^@\s<>()\[\],;:\\\"]+$")
ASSET_FILENAME_RE = re.compile(
    r"^(logo_light|logo_dark|logo_mark|favicon)_[a-f0-9]{12}\.(png|jpg|webp|ico)$"
)

VALID_SLOTS = ("logo_light", "logo_dark", "logo_mark", "favicon")
SLOT_DB_ATTR = {
    "logo_light": "logo_light_file",
    "logo_dark": "logo_dark_file",
    "logo_mark": "logo_mark_file",
    "favicon": "favicon_file",
}
SLOT_MAX_BYTES = {
    "logo_light": 2 * 1024 * 1024,
    "logo_dark": 2 * 1024 * 1024,
    "logo_mark": 2 * 1024 * 1024,
    "favicon": 512 * 1024,
}
SLOT_ALLOWED_EXTS = {
    "logo_light": {"png", "jpg", "webp"},
    "logo_dark": {"png", "jpg", "webp"},
    "logo_mark": {"png", "jpg", "webp"},
    "favicon": {"png", "ico", "webp"},
}
EXT_MEDIA_TYPE = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "webp": "image/webp",
    "ico": "image/x-icon",
}


def get_branding_dir() -> Path:
    raw = os.environ.get("VOICERAG_BRANDING_DIR") or getattr(settings, "VOICERAG_BRANDING_DIR", "./data/branding")
    p = Path(raw).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def validate_hex_color(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not HEX_COLOR_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a 6-digit hex color (e.g. #2563EB).",
        )
    return cleaned.upper()


def validate_http_url(value: str, field_name: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    if any(ch in cleaned for ch in ("\r", "\n", "\x00")):
        raise HTTPException(status_code=400, detail=f"{field_name} contains invalid control characters.")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid http:// or https:// URL.",
        )
    return cleaned


def validate_support_email(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    if any(ch in cleaned for ch in ("\r", "\n", "\x00")) or len(cleaned) > 255 or not EMAIL_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="support_email must be blank or a valid email address.",
        )
    return cleaned


def detect_verified_image_ext(
    slot: str,
    raw_bytes: bytes,
    original_filename: Optional[str],
    content_type: Optional[str],
) -> str:
    """Strictly verify magic bytes against slot allowlist; block SVG/HTML/XML unconditionally."""
    if slot not in VALID_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid branding asset slot: {slot}")

    orig_low = (original_filename or "").lower().strip()
    ctype_low = (content_type or "").lower().strip()
    if orig_low.endswith(".svg") or orig_low.endswith(".svgz") or "svg" in ctype_low:
        raise HTTPException(status_code=400, detail="SVG uploads are disabled for security reasons.")

    head = raw_bytes[:512].lstrip().lower()
    if head.startswith(b"<svg") or head.startswith(b"<?xml") or b"<svg" in head or b"<html" in head or b"<script" in head:
        raise HTTPException(status_code=400, detail="Rejected potentially unsafe XML/SVG/HTML payload.")

    detected: Optional[str] = None
    if len(raw_bytes) >= 8 and raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "png"
    elif len(raw_bytes) >= 3 and raw_bytes.startswith(b"\xff\xd8\xff"):
        detected = "jpg"
    elif len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        detected = "webp"
    elif len(raw_bytes) >= 4 and raw_bytes[:4] == b"\x00\x00\x01\x00":
        detected = "ico"

    if detected is None:
        raise HTTPException(
            status_code=400,
            detail="Unsupported or corrupted image file. Magic bytes do not match PNG, JPEG, WEBP, or ICO.",
        )
    if detected not in SLOT_ALLOWED_EXTS[slot]:
        allowed_str = ", ".join(sorted(SLOT_ALLOWED_EXTS[slot])).upper()
        raise HTTPException(
            status_code=400,
            detail=f"Format '{detected.upper()}' is not allowed for '{slot}'. Allowed: {allowed_str}.",
        )
    return detected


def _parse_starter_prompts(raw_json: Optional[str]) -> List[BrandingStarterPrompt]:
    if raw_json is None:
        return [BrandingStarterPrompt(**p) for p in DEFAULT_STARTER_PROMPTS]
    try:
        parsed = json.loads(raw_json)
    except Exception:
        return [BrandingStarterPrompt(**p) for p in DEFAULT_STARTER_PROMPTS]
    if not isinstance(parsed, list):
        return [BrandingStarterPrompt(**p) for p in DEFAULT_STARTER_PROMPTS]
    out: List[BrandingStarterPrompt] = []
    for item in parsed[:4]:
        if isinstance(item, dict):
            t = str(item.get("title") or "").strip()
            q = str(item.get("query") or "").strip()
            if t and q:
                out.append(BrandingStarterPrompt(title=t[:80], query=q[:240]))
    return out


def get_or_create_branding_settings(db: Session) -> BrandingSettings:
    """Return the singleton branding_settings row (id = 1), seeding defaults if absent."""
    row = db.get(BrandingSettings, 1)
    if row is None:
        row = BrandingSettings(
            id=1,
            app_title=BRANDING_DEFAULTS["app_title"],
            app_subtitle=BRANDING_DEFAULTS["app_subtitle"],
            app_description=BRANDING_DEFAULTS["app_description"],
            organization_name=BRANDING_DEFAULTS["organization_name"],
            admin_portal_title=BRANDING_DEFAULTS["admin_portal_title"],
            primary_color=BRANDING_DEFAULTS["primary_color"],
            accent_color=BRANDING_DEFAULTS["accent_color"],
            default_theme=BRANDING_DEFAULTS["default_theme"],
            welcome_headline=BRANDING_DEFAULTS["welcome_headline"],
            welcome_subtext=BRANDING_DEFAULTS["welcome_subtext"],
            starter_prompts_json=json.dumps(DEFAULT_STARTER_PROMPTS),
            ai_disclaimer="",
            login_notice="",
            support_email="",
            support_url="",
            privacy_url="",
            terms_url="",
            copyright_text="",
            version=1,
            updated_at=datetime.now(timezone.utc),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def serialize_branding_public(row: BrandingSettings) -> BrandingPublicResponse:
    ver = int(row.version or 1)

    def _asset_url(filename: Optional[str]) -> Optional[str]:
        if not filename or not ASSET_FILENAME_RE.match(filename):
            return None
        return f"/api/branding/assets/{filename}?v={ver}"

    return BrandingPublicResponse(
        app_title=row.app_title or BRANDING_DEFAULTS["app_title"],
        app_subtitle=row.app_subtitle or "",
        app_description=row.app_description or "",
        organization_name=row.organization_name or "",
        admin_portal_title=row.admin_portal_title or BRANDING_DEFAULTS["admin_portal_title"],
        logo_light_url=_asset_url(row.logo_light_file),
        logo_dark_url=_asset_url(row.logo_dark_file),
        logo_mark_url=_asset_url(row.logo_mark_file),
        favicon_url=_asset_url(row.favicon_file),
        primary_color=row.primary_color or BRANDING_DEFAULTS["primary_color"],
        accent_color=row.accent_color or BRANDING_DEFAULTS["accent_color"],
        default_theme=(row.default_theme or "dark"),  # type: ignore[arg-type]
        welcome_headline=row.welcome_headline or BRANDING_DEFAULTS["welcome_headline"],
        welcome_subtext=row.welcome_subtext or BRANDING_DEFAULTS["welcome_subtext"],
        starter_prompts=_parse_starter_prompts(row.starter_prompts_json),
        ai_disclaimer=row.ai_disclaimer or "",
        login_notice=row.login_notice or "",
        support_email=row.support_email or "",
        support_url=row.support_url or "",
        privacy_url=row.privacy_url or "",
        terms_url=row.terms_url or "",
        copyright_text=row.copyright_text or "",
        version=ver,
        updated_at=row.updated_at or datetime.now(timezone.utc),
    )


def update_branding_metadata(
    db: Session,
    req: BrandingUpdateRequest,
    *,
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> BrandingSettings:
    """Validate and persist updated branding configuration, incrementing version."""
    primary_color = validate_hex_color(req.primary_color, "primary_color")
    accent_color = validate_hex_color(req.accent_color, "accent_color")
    support_email = validate_support_email(req.support_email)
    support_url = validate_http_url(req.support_url, "support_url")
    privacy_url = validate_http_url(req.privacy_url, "privacy_url")
    terms_url = validate_http_url(req.terms_url, "terms_url")

    clean_title = req.app_title.strip()
    clean_admin_title = req.admin_portal_title.strip()
    if not clean_title or not clean_admin_title:
        raise HTTPException(status_code=400, detail="app_title and admin_portal_title cannot be blank.")

    if len(req.starter_prompts) > 4:
        raise HTTPException(status_code=400, detail="At most 4 starter prompts are allowed.")

    prompts_payload = [{"title": p.title.strip(), "query": p.query.strip()} for p in req.starter_prompts[:4]]

    row = get_or_create_branding_settings(db)
    row.app_title = clean_title
    row.app_subtitle = req.app_subtitle.strip()
    row.app_description = req.app_description.strip()
    row.organization_name = req.organization_name.strip()
    row.admin_portal_title = clean_admin_title
    row.primary_color = primary_color
    row.accent_color = accent_color
    row.default_theme = req.default_theme
    row.welcome_headline = req.welcome_headline.strip()
    row.welcome_subtext = req.welcome_subtext.strip()
    row.starter_prompts_json = json.dumps(prompts_payload)
    row.ai_disclaimer = req.ai_disclaimer.strip()
    row.login_notice = req.login_notice.strip()
    row.support_email = support_email
    row.support_url = support_url
    row.privacy_url = privacy_url
    row.terms_url = terms_url
    row.copyright_text = req.copyright_text.strip()
    row.version = int(row.version or 1) + 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        actor_email=actor_email,
        action="BRANDING_UPDATED",
        target=clean_title,
        details=f"version={row.version} theme={row.default_theme} primary={primary_color} accent={accent_color}",
        request_id=request_id,
    )
    db.commit()
    db.refresh(row)
    return row


def _safe_unlink_asset(filename: Optional[str]) -> None:
    if not filename or not ASSET_FILENAME_RE.match(filename):
        return
    try:
        target = (get_branding_dir() / filename).resolve()
        if target.parent == get_branding_dir() and target.is_file():
            target.unlink(missing_ok=True)
    except Exception as exc:
        logger.warning(f"[Branding] Failed removing old asset '{filename}': {exc}")


def save_branding_asset(
    db: Session,
    *,
    slot: str,
    raw_bytes: bytes,
    original_filename: Optional[str],
    content_type: Optional[str],
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> BrandingSettings:
    """Validate uploaded bytes, store deterministically, commit DB, and clean up replaced file."""
    if slot not in VALID_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid asset slot '{slot}'.")

    max_bytes = SLOT_MAX_BYTES[slot]
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded asset file is empty.")
    if len(raw_bytes) > max_bytes:
        limit_lbl = "512 KB" if max_bytes == 512 * 1024 else "2 MB"
        raise HTTPException(status_code=400, detail=f"Asset exceeds maximum size limit ({limit_lbl}).")

    ext = detect_verified_image_ext(slot, raw_bytes, original_filename, content_type)
    digest = hashlib.sha256(raw_bytes).hexdigest()[:12]
    new_filename = f"{slot}_{digest}.{ext}"
    if not ASSET_FILENAME_RE.match(new_filename):
        raise HTTPException(status_code=400, detail="Generated invalid asset filename.")

    branding_dir = get_branding_dir()
    target_path = (branding_dir / new_filename).resolve()
    if target_path.parent != branding_dir:
        raise HTTPException(status_code=400, detail="Invalid asset storage path.")

    tmp_path = (branding_dir / f".tmp_{new_filename}").resolve()
    try:
        with open(tmp_path, "wb") as fh:
            fh.write(raw_bytes)
        os.replace(tmp_path, target_path)
    except Exception as exc:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise HTTPException(status_code=500, detail=f"Failed saving branding asset: {exc}") from exc

    row = get_or_create_branding_settings(db)
    col_attr = SLOT_DB_ATTR[slot]
    old_filename = getattr(row, col_attr, None)

    setattr(row, col_attr, new_filename)
    row.version = int(row.version or 1) + 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        actor_email=actor_email,
        action="BRANDING_ASSET_UPLOADED",
        target=slot,
        details=f"file={new_filename} bytes={len(raw_bytes)} version={row.version}",
        request_id=request_id,
    )
    try:
        db.commit()
    except Exception:
        db.rollback()
        if old_filename != new_filename:
            _safe_unlink_asset(new_filename)
        raise
    db.refresh(row)

    # Guard: never delete the active file when re-uploading the exact same image bytes
    if old_filename and old_filename != new_filename:
        _safe_unlink_asset(old_filename)

    return row


def delete_branding_asset(
    db: Session,
    *,
    slot: str,
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> BrandingSettings:
    """Clear a branding asset slot and unlink its file cleanly after DB commit."""
    if slot not in VALID_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid asset slot '{slot}'.")

    row = get_or_create_branding_settings(db)
    col_attr = SLOT_DB_ATTR[slot]
    old_filename = getattr(row, col_attr, None)
    setattr(row, col_attr, None)
    row.version = int(row.version or 1) + 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        actor_email=actor_email,
        action="BRANDING_ASSET_REMOVED",
        target=slot,
        details=f"removed={old_filename or 'none'} version={row.version}",
        request_id=request_id,
    )
    db.commit()
    db.refresh(row)

    if old_filename:
        _safe_unlink_asset(old_filename)
    return row


def reset_branding_to_defaults(
    db: Session,
    *,
    actor_email: str,
    actor_user_id: str,
    request_id: Optional[str] = None,
) -> BrandingSettings:
    """Restore all branding metadata and custom asset slots back to VoiceRag defaults."""
    row = get_or_create_branding_settings(db)
    old_files = [
        row.logo_light_file,
        row.logo_dark_file,
        row.logo_mark_file,
        row.favicon_file,
    ]

    row.app_title = BRANDING_DEFAULTS["app_title"]
    row.app_subtitle = BRANDING_DEFAULTS["app_subtitle"]
    row.app_description = BRANDING_DEFAULTS["app_description"]
    row.organization_name = BRANDING_DEFAULTS["organization_name"]
    row.admin_portal_title = BRANDING_DEFAULTS["admin_portal_title"]
    row.logo_light_file = None
    row.logo_dark_file = None
    row.logo_mark_file = None
    row.favicon_file = None
    row.primary_color = BRANDING_DEFAULTS["primary_color"]
    row.accent_color = BRANDING_DEFAULTS["accent_color"]
    row.default_theme = BRANDING_DEFAULTS["default_theme"]
    row.welcome_headline = BRANDING_DEFAULTS["welcome_headline"]
    row.welcome_subtext = BRANDING_DEFAULTS["welcome_subtext"]
    row.starter_prompts_json = json.dumps(DEFAULT_STARTER_PROMPTS)
    row.ai_disclaimer = ""
    row.login_notice = ""
    row.support_email = ""
    row.support_url = ""
    row.privacy_url = ""
    row.terms_url = ""
    row.copyright_text = ""
    row.version = int(row.version or 1) + 1
    row.updated_by_user_id = actor_user_id
    row.updated_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        actor_email=actor_email,
        action="BRANDING_RESET",
        target="branding_settings",
        details=f"Reset to built-in VoiceRag defaults (version={row.version})",
        request_id=request_id,
    )
    db.commit()
    db.refresh(row)

    for old_f in old_files:
        if old_f:
            _safe_unlink_asset(old_f)

    return row


def resolve_safe_asset_path(filename: str) -> Tuple[Path, str]:
    """Validate asset filename strictly against regex and containment rules."""
    clean = (filename or "").strip()
    if not ASSET_FILENAME_RE.match(clean):
        raise HTTPException(status_code=400, detail="Invalid branding asset filename.")
    ext = clean.rsplit(".", 1)[1].lower()
    branding_dir = get_branding_dir()
    target = (branding_dir / clean).resolve()
    if target.parent != branding_dir or not target.is_file():
        raise HTTPException(status_code=404, detail="Branding asset not found.")
    return target, EXT_MEDIA_TYPE.get(ext, "application/octet-stream")
