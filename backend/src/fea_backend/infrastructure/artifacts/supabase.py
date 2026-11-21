"""Small immutable Supabase objects, verified by bounded full-content readback."""

import io
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.client import HTTPException
from typing import IO, Any, Protocol, cast
from urllib.parse import quote, urlsplit

from fea_backend.domain.artifacts import StoredObject
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import check_range, hash_stream, validate_key
from fea_backend.infrastructure.artifacts.read_scope import reads

MAX_OBJECT_BYTES = 1_048_576


class Transport(Protocol):
    def open(self, request: urllib.request.Request, *, timeout: float) -> IO[bytes]: ...


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: Any, msg: Any, headers: Any, newurl: Any
    ) -> None:
        return None


class SupabaseArtifactStore:
    def __init__(
        self,
        endpoint: str,
        bucket: str,
        service_key: str,
        *,
        max_bytes: int = MAX_OBJECT_BYTES,
        transport: Transport | None = None,
        admit: Callable[[str, int], None] | None = None,
    ) -> None:
        parsed = urlsplit(endpoint)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
            or re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", bucket) is None
            or not service_key
            or not 1024 <= max_bytes <= MAX_OBJECT_BYTES
        ):
            raise BackendError("CONFIG_ARTIFACT", "Bounded private Supabase storage required")
        self.endpoint, self.bucket, self.max_bytes = endpoint.rstrip("/"), bucket, max_bytes
        self._service_key = service_key
        self._admit = admit
        self._transport = transport or cast(Transport, urllib.request.build_opener(NoRedirect()))

    @property
    def store_id(self) -> str:
        return "supabase:" + digest((self.endpoint + "\0" + self.bucket).encode())

    def _request(
        self, method: str, path: str, data: bytes | None = None, *, maximum: int = 4096
    ) -> bytes:
        headers = {
            "apikey": self._service_key,
            "Cache-Control": "no-cache, no-store",
            "Content-Type": "application/json"
            if method == "DELETE"
            else "application/octet-stream",
        }
        if not self._service_key.startswith("sb_secret_"):
            headers["Authorization"] = "Bearer " + self._service_key
        if method == "POST":
            headers["x-upsert"] = "false"
        request = urllib.request.Request(
            self.endpoint + "/storage/v1/object/" + path, data=data, method=method, headers=headers
        )
        try:
            with self._transport.open(request, timeout=10) as response:
                result = response.read(maximum + 1)
                declared = getattr(response, "headers", {}).get("Content-Length")
            if len(result) > maximum:
                raise BackendError("ARTIFACT_TOO_LARGE", "Storage response exceeds byte limit")
            if declared is not None and (
                not str(declared).isdigit() or int(declared) != len(result)
            ):
                raise BackendError("ARTIFACT_CORRUPT", "Incomplete storage response")
            return result
        except urllib.error.HTTPError as exc:
            try:
                value = json.loads(exc.read(4096))
                code = str(value.get("statusCode", ""))
                reason = str(value.get("error", "")).lower()
            except (ValueError, AttributeError, OSError):
                code, reason = "", ""
            finally:
                exc.close()
            if method == "POST" and (
                exc.code in {409, 412}
                or code == "409"
                or reason in {"duplicate", "resourceexists", "asset already exists"}
            ):
                raise BackendError(
                    "ARTIFACT_ALREADY_EXISTS", "Immutable object key conflict"
                ) from None
            if exc.code in {401, 403, 404} or code == "404" or reason == "not_found":
                raise BackendError("RESOURCE_NOT_FOUND", "Artifact is unavailable") from None
            raise BackendError(
                "ARTIFACT_STORAGE_FAILURE", "Private storage operation failed"
            ) from None
        except (OSError, HTTPException):
            raise BackendError(
                "ARTIFACT_STORAGE_FAILURE", "Private storage is unavailable"
            ) from None

    def _path(self, key: str) -> str:
        validate_key(key)
        return quote(self.bucket, safe="") + "/" + quote(key, safe="/")

    def _read(self, key: str) -> bytes:
        path = self._path(key)
        cache = reads.get()
        identity = (self.store_id, key)
        if cache is not None and identity in cache:
            return cache[identity]
        if self._admit is not None:
            self._admit("read", self.max_bytes)
        data = self._request("GET", path, maximum=self.max_bytes)
        if cache is not None:
            if len(cache) >= 16 or sum(map(len, cache.values())) + len(data) > MAX_OBJECT_BYTES:
                cache.clear()
            cache[identity] = data
        return data

    def _invalidate(self, key: str) -> None:
        cache = reads.get()
        if cache is not None:
            cache.pop((self.store_id, key), None)

    def _describe(self, data: bytes) -> StoredObject:
        # ETag is a content identity computed from verified bytes, independent of
        # the storage provider's multipart/MD5 metadata.
        return hash_stream(io.BytesIO(data), limit=self.max_bytes)

    def put_new(self, key: str, source: IO[bytes]) -> StoredObject:
        path = self._path(key)
        chunks: list[bytes] = []
        total = 0
        try:
            while chunk := source.read(min(65_536, self.max_bytes - total + 1)):
                if not isinstance(chunk, bytes):
                    raise BackendError("ARTIFACT_STORAGE_FAILURE", "Binary input required")
                total += len(chunk)
                if total > self.max_bytes:
                    raise BackendError("ARTIFACT_TOO_LARGE", "Artifact exceeds byte limit")
                chunks.append(chunk)
        except OSError:
            raise BackendError("ARTIFACT_STORAGE_FAILURE", "Input stream failed") from None
        data = b"".join(chunks)
        expected = self._describe(data)
        if self._admit is not None:
            self._admit("upload", len(data) or 1)
        self._invalidate(key)
        self._request("POST", path, data)
        actual = self.head(key)
        if actual != expected:
            raise BackendError("ARTIFACT_CORRUPT", "Stored object differs from uploaded bytes")
        return actual

    def head(self, key: str) -> StoredObject:
        return self._describe(self._read(key))

    @contextmanager
    def open_range(
        self,
        key: str,
        *,
        offset: int = 0,
        length: int | None = None,
        expected: StoredObject | None = None,
    ) -> Iterator[Iterator[bytes]]:
        data = self._read(key)
        actual = self._describe(data)
        # Application metadata persists size and SHA-256, not a provider ETag.
        # Verify these against the complete downloaded bytes before slicing.
        if expected is not None and (actual.byte_length, actual.checksum) != (
            expected.byte_length,
            expected.checksum,
        ):
            raise BackendError("ARTIFACT_CORRUPT", "Stored object content identity differs")
        count = check_range(actual.byte_length, offset, length)
        # Verify the complete object before exposing even the first requested byte.
        yield iter((data[offset : offset + count],)) if count else iter(())

    def read_verified_range(
        self, key: str, *, offset: int, length: int, expected: StoredObject, checksum: str
    ) -> bytes:
        if (
            type(length) is not int
            or not 0 < length <= self.max_bytes
            or type(offset) is not int
            or offset < 0
            or offset + length > expected.byte_length
        ):
            raise BackendError("ARTIFACT_RANGE_INVALID", "Bounded exact result window required")
        with self.open_range(key, offset=offset, length=length, expected=expected) as chunks:
            data = b"".join(chunks)
        if len(data) != length or digest(data) != checksum:
            raise BackendError("ARTIFACT_CORRUPT", "Result window checksum differs")
        return data

    def delete(self, key: str) -> None:
        self._invalidate(key)
        validate_key(key)
        self._request(
            "DELETE", quote(self.bucket, safe=""), json.dumps({"prefixes": [key]}).encode()
        )
