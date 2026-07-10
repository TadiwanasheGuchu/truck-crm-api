# app/services/storage.py
"""File storage behind one interface: local disk now, S3-compatible later."""
import uuid
from pathlib import Path
from typing import BinaryIO, Protocol

from app.core.config import settings


class Storage(Protocol):
    def save(self, company_id: int, filename: str, stream: BinaryIO) -> str:
        """Persist the stream; return the storage key."""
        ...

    def read(self, storage_key: str) -> bytes: ...

    def delete(self, storage_key: str) -> None: ...


class LocalDiskStorage:
    """Dev/default backend: files under FILE_STORAGE_DIR/<company>/<uuid>-<name>."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def save(self, company_id: int, filename: str, stream: BinaryIO) -> str:
        safe_name = Path(filename).name.replace(" ", "_")
        key = f"{company_id}/{uuid.uuid4().hex}-{safe_name}"
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as out:
            while chunk := stream.read(1024 * 1024):
                out.write(chunk)
        return key

    def read(self, storage_key: str) -> bytes:
        return (self.root / storage_key).read_bytes()

    def delete(self, storage_key: str) -> None:
        path = self.root / storage_key
        if path.exists():
            path.unlink()


def get_storage() -> Storage:
    if settings.STORAGE_PROVIDER == "local":
        return LocalDiskStorage(settings.FILE_STORAGE_DIR)
    raise RuntimeError(
        f"Storage provider '{settings.STORAGE_PROVIDER}' is not configured. "
        "Implement an S3Storage (boto3) with the same interface to use a bucket."
    )
