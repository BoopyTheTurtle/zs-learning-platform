"""Original files behind an interface.

The service keeps the uploaded bytes so a version can be audited, re-extracted, or re-indexed
later. The local adapter writes to a directory (a named volume in compose). An S3-compatible
adapter implements the same protocol and registers under a new name; `KNOWLEDGE_BLOB_STORE`
selects it. The choice of object store stays open.
"""

import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from app.config import Settings

STREAM_PIECE_BYTES = 64 * 1024


class BlobError(Exception):
    """The store could not complete the operation."""


class BlobNotFound(BlobError):
    """The key holds no blob: a version stored before its pages were rendered, or a deleted one."""


class BlobStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def stream(self, key: str) -> tuple[int, Iterator[bytes]]:
        """The size in bytes and the content in pieces. A missing blob raises here, before the
        caller starts a response."""
        ...

    def delete(self, key: str) -> None: ...


class LocalBlobStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()) or path == self.root.resolve():
            raise BlobError("blob key escapes the store")
        return path

    def put(self, key: str, data: bytes) -> None:
        """Write atomically: a reader never sees half a file."""
        path = self._path(key)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".part-")
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(data)
                os.replace(tmp, path)
            except BaseException:
                Path(tmp).unlink(missing_ok=True)
                raise
        except OSError as exc:
            raise BlobError(f"cannot write blob: {exc.strerror}") from exc

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise BlobNotFound("no such blob") from exc
        except OSError as exc:
            raise BlobError(f"cannot read blob: {exc.strerror}") from exc

    def stream(self, key: str) -> tuple[int, Iterator[bytes]]:
        try:
            handle = self._path(key).open("rb")
            size = os.fstat(handle.fileno()).st_size
        except FileNotFoundError as exc:
            raise BlobNotFound("no such blob") from exc
        except OSError as exc:
            raise BlobError(f"cannot read blob: {exc.strerror}") from exc

        def pieces() -> Iterator[bytes]:
            with handle:
                while piece := handle.read(STREAM_PIECE_BYTES):
                    yield piece

        return size, pieces()

    def delete(self, key: str) -> None:
        try:
            path = self._path(key)
            if path.is_dir():  # a prefix such as `<key>.render`: the rendered files of a version
                shutil.rmtree(path)
            else:
                path.unlink(missing_ok=True)
        except OSError as exc:
            raise BlobError(f"cannot delete blob: {exc.strerror}") from exc


BLOB_STORES = {"local": lambda settings: LocalBlobStore(settings.blob_dir)}


def build_blob_store(settings: Settings) -> BlobStore:
    try:
        return BLOB_STORES[settings.blob_store](settings)
    except KeyError:
        raise RuntimeError(f"unknown KNOWLEDGE_BLOB_STORE {settings.blob_store!r}") from None
