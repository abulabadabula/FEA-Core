"""Immutable local blobs: bounded streaming, exclusive publish and checked private paths."""

import hashlib
import os
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO
from uuid import uuid4

from fea_backend.domain.artifacts import StoredObject
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError

KEY = re.compile(r"^[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}/[a-f0-9]{32}\.(json|npy|npz|bin|csv)$")
CHUNK = 1024 * 1024


def validate_key(key: str) -> None:
    if not isinstance(key, str) or KEY.fullmatch(key) is None:
        raise BackendError("ARTIFACT_KEY_INVALID", "Invalid private storage key")


def check_range(size: int, offset: int, length: int | None) -> int:
    if (
        type(offset) is not int
        or offset < 0
        or offset > size
        or length is not None
        and (type(length) is not int or length < 0)
        or offset == size
        and length not in (None, 0)
    ):
        raise BackendError("ARTIFACT_RANGE_INVALID", "Byte range is not satisfiable")
    return size - offset if length is None else min(length, size - offset)


def hash_stream(source: IO[bytes], *, limit: int) -> StoredObject:
    checksum, size = hashlib.sha256(), 0
    while chunk := source.read(CHUNK):
        size += len(chunk)
        if size > limit:
            raise BackendError("ARTIFACT_TOO_LARGE", "Artifact exceeds byte limit")
        checksum.update(chunk)
    value = "sha256:" + checksum.hexdigest()
    return StoredObject(byte_length=size, checksum=value, etag='"' + checksum.hexdigest() + '"')


class LocalArtifactStore:
    def __init__(self, root: Path, *, max_bytes: int = 268_435_456) -> None:
        self.root = root.absolute()
        self.max_bytes = max_bytes
        self._safe(self.root)
        if self.root == Path(self.root.anchor):
            raise BackendError("ARTIFACT_PATH_UNSAFE", "A private data subdirectory is required")
        self.root = self.root.resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._safe(self.root)

    @property
    def store_id(self) -> str:
        marker = self.root / ".store-id"
        self._safe(marker)
        if marker.exists():
            with self._open(marker) as stream:
                data = stream.read(129)
            try:
                value = data.decode("ascii").strip()
            except UnicodeDecodeError:
                raise BackendError(
                    "ARTIFACT_NAMESPACE_INVALID", "Invalid restored store namespace"
                ) from None
            if len(data) > 128 or re.fullmatch(r"local:sha256:[a-f0-9]{64}", value) is None:
                raise BackendError("ARTIFACT_NAMESPACE_INVALID", "Invalid restored store namespace")
            return value
        return "local:" + digest(os.path.normcase(str(self.root)).encode())

    @staticmethod
    def _safe(path: Path) -> None:
        for part in (*reversed(path.parents), path):
            if part.is_symlink() or part.is_junction():
                raise BackendError(
                    "ARTIFACT_PATH_UNSAFE", "Symlink/reparse storage paths are forbidden"
                )

    def _path(self, key: str, *, create: bool = False) -> Path:
        validate_key(key)
        path = self.root.joinpath(*key.split("/"))
        self._safe(path)
        if not path.resolve().is_relative_to(self.root.resolve()):
            raise BackendError("ARTIFACT_PATH_UNSAFE", "Storage path escaped private root")
        if create:
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._safe(path)
        return path

    def _open(self, path: Path) -> IO[bytes]:
        self._safe(path)
        try:
            flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(path, flags)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                os.close(fd)
                raise BackendError(
                    "ARTIFACT_PATH_UNSAFE", "Only regular artifact files can be read"
                )
            return os.fdopen(fd, "rb")
        except FileNotFoundError as exc:
            raise BackendError("RESOURCE_NOT_FOUND", "Artifact is unavailable") from exc
        except OSError as exc:
            raise BackendError("ARTIFACT_STORAGE_FAILURE", "Private file cannot be opened") from exc

    def put_new(self, key: str, source: IO[bytes]) -> StoredObject:
        path = self._path(key, create=True)
        temporary = path.with_name(".upload-" + uuid4().hex)
        checksum, size = hashlib.sha256(), 0
        try:
            with temporary.open("xb") as stream:
                while chunk := source.read(CHUNK):
                    if not isinstance(chunk, bytes):
                        raise BackendError("ARTIFACT_INPUT_INVALID", "Binary source required")
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise BackendError("ARTIFACT_TOO_LARGE", "Artifact exceeds byte limit")
                    checksum.update(chunk)
                    stream.write(chunk)
                stream.flush()
                os.fsync(stream.fileno())
            self._safe(path)
            # An atomic exclusive hard link works on POSIX and Windows NTFS. Unlike replace,
            # it cannot overwrite another writer's completed object. No fallback to copying.
            os.link(temporary, path, follow_symlinks=False)
            value = checksum.hexdigest()
            return StoredObject(
                byte_length=size, checksum="sha256:" + value, etag='"' + value + '"'
            )
        except FileExistsError as exc:
            raise BackendError(
                "ARTIFACT_ALREADY_EXISTS", "Immutable artifact key already exists"
            ) from exc
        except OSError as exc:
            raise BackendError("ARTIFACT_STORAGE_FAILURE", "Private file write failed") from exc
        finally:
            temporary.unlink(missing_ok=True)

    def head(self, key: str) -> StoredObject:
        try:
            with self._open(self._path(key)) as source:
                return hash_stream(source, limit=self.max_bytes)
        except OSError as exc:
            raise BackendError("ARTIFACT_STORAGE_FAILURE", "Private file read failed") from exc

    @contextmanager
    def open_range(
        self,
        key: str,
        *,
        offset: int = 0,
        length: int | None = None,
        expected: StoredObject | None = None,
    ) -> Iterator[Iterator[bytes]]:
        with self._open(self._path(key)) as source:
            actual = hash_stream(source, limit=self.max_bytes)
            if expected is not None and (actual.byte_length, actual.checksum) != (
                expected.byte_length,
                expected.checksum,
            ):
                raise BackendError("ARTIFACT_CORRUPT", "Stored artifact checksum/length differs")
            count = check_range(actual.byte_length, offset, length)
            source.seek(offset)

            def chunks() -> Iterator[bytes]:
                remaining = count
                while remaining:
                    try:
                        chunk = source.read(min(CHUNK, remaining))
                    except OSError as exc:
                        raise BackendError(
                            "ARTIFACT_STORAGE_FAILURE", "Private file stream failed"
                        ) from exc
                    if not chunk:
                        raise BackendError("ARTIFACT_CORRUPT", "Artifact truncated during read")
                    remaining -= len(chunk)
                    yield chunk

            yield chunks()

    def read_verified_range(
        self, key: str, *, offset: int, length: int, expected: StoredObject, checksum: str
    ) -> bytes:
        """Trusted published directory binds the window digest; no full-file scan."""
        if (
            type(length) is not int
            or not 0 < length <= 2097152
            or type(offset) is not int
            or offset < 0
            or offset + length > expected.byte_length
        ):
            raise BackendError("ARTIFACT_RANGE_INVALID", "Bounded exact result window required")
        with self._open(self._path(key)) as stream:
            if os.fstat(stream.fileno()).st_size != expected.byte_length:
                raise BackendError("ARTIFACT_CORRUPT", "Result pack length differs")
            stream.seek(offset)
            data = stream.read(length)
        if len(data) != length or digest(data) != checksum:
            raise BackendError("ARTIFACT_CORRUPT", "Result window checksum differs")
        return data

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink(missing_ok=True)
        except OSError as exc:
            raise BackendError("ARTIFACT_STORAGE_FAILURE", "Private file delete failed") from exc
