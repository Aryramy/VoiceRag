"""FastAPI public and admin REST endpoints for Enterprise Branding & White-Labeling."""

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app.auth.branding import (
    SLOT_MAX_BYTES,
    VALID_SLOTS,
    delete_branding_asset,
    get_or_create_branding_settings,
    reset_branding_to_defaults,
    resolve_safe_asset_path,
    save_branding_asset,
    serialize_branding_public,
    update_branding_metadata,
)
from app.auth.database import get_auth_db
from app.auth.dependencies import AuthenticatedUser, require_admin
from app.auth.schemas import BrandingPublicResponse, BrandingUpdateRequest

public_router = APIRouter(prefix="/api/branding", tags=["branding-public"])
admin_router = APIRouter(
    prefix="/api/admin/branding",
    tags=["branding-admin"],
    dependencies=[Depends(require_admin)],
)


@public_router.get("", response_model=BrandingPublicResponse)
def get_public_branding(
    request: Request,
    db: Session = Depends(get_auth_db),
):
    """Return safe public white-label metadata & versioned asset URLs with ETag + no-cache."""
    row = get_or_create_branding_settings(db)
    dto = serialize_branding_public(row)
    ts_part = int(dto.updated_at.timestamp()) if dto.updated_at else 0
    etag = f'W/"branding-{dto.version}-{ts_part}"'
    headers = {
        "Cache-Control": "no-cache",
        "ETag": etag,
    }
    inm = (request.headers.get("if-none-match") or "").strip()
    if inm and inm == etag:
        return Response(status_code=304, headers=headers)
    return JSONResponse(content=dto.model_dump(mode="json"), headers=headers)


@public_router.get("/assets/{filename}")
def get_public_branding_asset(filename: str):
    """Serve verified branding logo/favicon from hardened storage with nosniff + immutable cache."""
    asset_path, media_type = resolve_safe_asset_path(filename)
    return FileResponse(
        path=str(asset_path),
        media_type=media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "public, max-age=31536000, immutable",
        },
    )


@admin_router.put("", response_model=BrandingPublicResponse)
def put_admin_branding(
    req: BrandingUpdateRequest,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> BrandingPublicResponse:
    """Update enterprise branding metadata, colors, default theme, and legal/support fields."""
    row = update_branding_metadata(
        db,
        req,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    return serialize_branding_public(row)


@admin_router.post("/assets/{slot}", response_model=BrandingPublicResponse)
async def upload_admin_branding_asset(
    slot: str,
    request: Request,
    file: UploadFile = File(...),
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> BrandingPublicResponse:
    """Upload & verify a logo/favicon image using bounded reads and magic-byte validation."""
    if slot not in VALID_SLOTS:
        raise HTTPException(status_code=400, detail=f"Invalid asset slot '{slot}'.")

    max_bytes = SLOT_MAX_BYTES[slot]
    raw_bytes = await file.read(max_bytes + 1)
    row = save_branding_asset(
        db,
        slot=slot,
        raw_bytes=raw_bytes,
        original_filename=file.filename,
        content_type=file.content_type,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    return serialize_branding_public(row)


@admin_router.delete("/assets/{slot}", response_model=BrandingPublicResponse)
def remove_admin_branding_asset(
    slot: str,
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> BrandingPublicResponse:
    """Remove custom image for a slot cleanly and revert to built-in icon."""
    row = delete_branding_asset(
        db,
        slot=slot,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    return serialize_branding_public(row)


@admin_router.post("/reset", response_model=BrandingPublicResponse)
def reset_admin_branding(
    request: Request,
    admin_user: AuthenticatedUser = Depends(require_admin),
    db: Session = Depends(get_auth_db),
) -> BrandingPublicResponse:
    """Reset all branding configuration and unlink custom asset files back to VoiceRag defaults."""
    row = reset_branding_to_defaults(
        db,
        actor_email=admin_user.email,
        actor_user_id=admin_user.id,
        request_id=request.headers.get("X-Request-ID"),
    )
    return serialize_branding_public(row)
