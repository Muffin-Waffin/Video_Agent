from __future__ import annotations

import os
from pathlib import Path

import cloudinary
import cloudinary.uploader

_CONFIGURED = False


def is_cloudinary_configured() -> bool:
    return bool(
        os.getenv("CLOUDINARY_URL")
        or (
            os.getenv("CLOUDINARY_CLOUD_NAME")
            and os.getenv("CLOUDINARY_API_KEY")
            and os.getenv("CLOUDINARY_API_SECRET")
        )
    )


def _ensure_configured() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return
    if os.getenv("CLOUDINARY_URL"):
        cloudinary.config(secure=True)
    else:
        cloudinary.config(
            cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
            api_key=os.getenv("CLOUDINARY_API_KEY"),
            api_secret=os.getenv("CLOUDINARY_API_SECRET"),
            secure=True,
        )
    _CONFIGURED = True


def upload_media_if_configured(
    file_path: str | None,
    *,
    story_id: str,
    public_id: str,
    resource_type: str = "auto",
) -> str | None:
    """Upload a local media file to Cloudinary when configured and return its secure_url."""
    if not file_path or not is_cloudinary_configured():
        return None
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        return None

    _ensure_configured()
    result = cloudinary.uploader.upload(
        str(p),
        folder=f"video_agent/{story_id}",
        public_id=public_id,
        overwrite=True,
        resource_type=resource_type,
    )
    return result.get("secure_url")
