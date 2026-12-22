import json
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from trace_bite.persistence.models.runtime import PrivateUpload


def validated_media(filename, content):
    extension = Path(filename or "").suffix.lower()
    if extension == ".pdf" and content.startswith(b"%PDF-"):
        return "application/pdf"
    if extension in {".csv", ".json", ".txt"} and b"\0" not in content:
        try:
            decoded = content.decode("utf-8-sig")
            if extension == ".json":
                json.loads(decoded)
        except (UnicodeError, ValueError, RecursionError):
            pass
        else:
            return {".csv": "text/csv", ".json": "application/json", ".txt": "text/plain"}[extension]
    raise HTTPException(415, "Choose a valid PDF, UTF-8 CSV, JSON, or text file.")


async def store_upload(db, settings, file, purpose, *, actor=None):
    content = await file.read(settings.max_upload_size + 1)
    if not content:
        raise HTTPException(422, "The upload is empty.")
    if len(content) > settings.max_upload_size:
        raise HTTPException(413, "The upload is too large.")
    media = validated_media(file.filename, content)
    key = uuid4().hex
    settings.private_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = settings.private_directory / key
    row = PrivateUpload(
        id=uuid4(), user_id=actor.user_id if actor else None,
        organisation_id=actor.organisation_id if actor else None,
        purpose=purpose, storage_key=key, media_type=media, size_bytes=len(content),
        is_synthetic=actor.is_synthetic if actor else settings.environment == "development",
    )
    with path.open("xb") as stream:
        stream.write(content)
    db.add(row)
    try:
        db.flush()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return row
