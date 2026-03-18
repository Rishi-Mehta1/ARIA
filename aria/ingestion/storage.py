"""File persistence helpers for ingestion uploads."""

from __future__ import annotations

import shutil
from pathlib import Path

import aiofiles
from fastapi import UploadFile

from core.config import get_settings


async def save_upload(file: UploadFile, doc_id: str) -> tuple[str, int]:
    settings = get_settings()
    base_dir = Path(settings.LOCAL_STORAGE_PATH).resolve()
    doc_dir = base_dir / doc_id
    filename = Path(file.filename or "uploaded_file").name
    destination = doc_dir / filename

    doc_dir.mkdir(parents=True, exist_ok=True)

    size = 0
    try:
        await file.seek(0)
        async with aiofiles.open(destination, "wb") as out_file:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                await out_file.write(chunk)
        await file.seek(0)
        return str(destination), size
    except Exception:
        shutil.rmtree(doc_dir, ignore_errors=True)
        raise


def delete_upload(doc_id: str) -> None:
    settings = get_settings()
    base_dir = Path(settings.LOCAL_STORAGE_PATH).resolve()
    doc_dir = base_dir / doc_id
    if not doc_dir.exists():
        return
    shutil.rmtree(doc_dir, ignore_errors=True)
