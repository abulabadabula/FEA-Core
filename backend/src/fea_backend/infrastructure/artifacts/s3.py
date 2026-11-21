"""Optional pinned AWS S3 general-purpose bucket adapter; target-cloud verification is separate."""

import base64
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from importlib.metadata import version
from typing import IO, Any

from fea_backend.domain.artifacts import StoredObject
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import CHUNK, check_range, hash_stream, validate_key


class S3ArtifactStore:
    def __init__(
        self, client: Any, bucket: str, *, namespace: str, max_bytes: int = 268_435_456
    ) -> None:
        if version("boto3") != "1.43.116":
            raise BackendError("ARTIFACT_BACKEND_VERSION_UNAVAILABLE", "S3 SDK pin differs")
        self.client, self.bucket, self.namespace, self.max_bytes = (
            client,
            bucket,
            namespace,
            max_bytes,
        )

    @property
    def store_id(self) -> str:
        return "s3:" + digest((self.bucket + "\0" + self.namespace).encode())

    @staticmethod
    def _error(exc: Exception) -> BackendError:
        response = getattr(exc, "response", {})
        code = str(response.get("Error", {}).get("Code", ""))
        if code in {"412", "PreconditionFailed", "ConditionalRequestConflict"}:
            return BackendError("ARTIFACT_ALREADY_EXISTS", "Immutable object key conflict")
        if code in {"404", "NoSuchKey", "NotFound", "AccessDenied", "403"}:
            return BackendError("RESOURCE_NOT_FOUND", "Artifact is unavailable")
        return BackendError("ARTIFACT_STORAGE_FAILURE", "Private S3 operation failed")

    def put_new(self, key: str, source: IO[bytes]) -> StoredObject:
        validate_key(key)
        with tempfile.SpooledTemporaryFile(max_size=CHUNK, mode="w+b") as staged:
            while chunk := source.read(CHUNK):
                if staged.tell() + len(chunk) > self.max_bytes:
                    raise BackendError("ARTIFACT_TOO_LARGE", "Artifact exceeds byte budget")
                staged.write(chunk)
            staged.seek(0)
            expected = hash_stream(staged, limit=self.max_bytes)
            staged.seek(0)
            checksum = base64.b64encode(bytes.fromhex(expected.checksum[7:])).decode("ascii")
            try:
                self.client.put_object(
                    Bucket=self.bucket,
                    Key=key,
                    Body=staged,
                    ContentLength=expected.byte_length,
                    ContentType="application/octet-stream",
                    IfNoneMatch="*",
                    ChecksumSHA256=checksum,
                )
            except Exception as exc:
                raise self._error(exc) from exc
            actual = self.head(key)
            if (actual.byte_length, actual.checksum) != (expected.byte_length, expected.checksum):
                raise BackendError(
                    "ARTIFACT_CORRUPT", "Completed S3 object differs from uploaded bytes"
                )
            return actual

    def head(self, key: str) -> StoredObject:
        validate_key(key)
        try:
            response = self.client.head_object(Bucket=self.bucket, Key=key, ChecksumMode="ENABLED")
        except Exception as exc:
            raise self._error(exc) from exc
        encoded = response.get("ChecksumSHA256")
        if not encoded or response.get("ChecksumType", "FULL_OBJECT") != "FULL_OBJECT":
            raise BackendError(
                "ARTIFACT_BACKEND_UNVERIFIED", "A full-object server SHA256 is required"
            )
        try:
            value = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise BackendError("ARTIFACT_CORRUPT", "Invalid server object checksum") from exc
        if len(value) != 32:
            raise BackendError("ARTIFACT_CORRUPT", "Invalid server checksum length")
        return StoredObject(
            byte_length=response["ContentLength"],
            checksum="sha256:" + value.hex(),
            etag=response["ETag"],
            version_id=response.get("VersionId"),
        )

    @contextmanager
    def open_range(
        self,
        key: str,
        *,
        offset: int = 0,
        length: int | None = None,
        expected: StoredObject | None = None,
    ) -> Iterator[Iterator[bytes]]:
        actual = self.head(key)
        if expected is not None and (actual.byte_length, actual.checksum) != (
            expected.byte_length,
            expected.checksum,
        ):
            raise BackendError("ARTIFACT_CORRUPT", "Stored object differs from artifact metadata")
        count = check_range(actual.byte_length, offset, length)
        if not count:
            yield iter(())
            return
        request = dict(
            Bucket=self.bucket,
            Key=key,
            Range=f"bytes={offset}-{offset + count - 1}",
            IfMatch=actual.etag,
        )
        if actual.version_id is not None:
            request["VersionId"] = actual.version_id
        try:
            response = self.client.get_object(**request)
        except Exception as exc:
            raise self._error(exc) from exc
        body = response["Body"]
        try:
            if (
                response["ContentLength"] != count
                or response.get("ContentRange")
                != f"bytes {offset}-{offset + count - 1}/{actual.byte_length}"
                or response.get("ETag") != actual.etag
                or (
                    actual.version_id is not None and response.get("VersionId") != actual.version_id
                )
            ):
                raise BackendError("ARTIFACT_CORRUPT", "S3 range identity or length differs")

            def chunks() -> Iterator[bytes]:
                remaining = count
                while remaining:
                    try:
                        chunk = body.read(min(CHUNK, remaining))
                    except Exception as exc:
                        raise BackendError(
                            "ARTIFACT_STORAGE_FAILURE", "Private S3 stream failed"
                        ) from exc
                    if not chunk or len(chunk) > remaining:
                        raise BackendError("ARTIFACT_CORRUPT", "Truncated S3 range")
                    remaining -= len(chunk)
                    yield chunk

            yield chunks()
        finally:
            body.close()

    def read_verified_range(
        self, key: str, *, offset: int, length: int, expected: StoredObject, checksum: str
    ) -> bytes:
        import hashlib

        if (
            type(length) is not int
            or not 0 < length <= 2097152
            or type(offset) is not int
            or offset < 0
            or offset + length > expected.byte_length
        ):
            raise BackendError("ARTIFACT_RANGE_INVALID", "Bounded exact result window required")
        with self.open_range(key, offset=offset, length=length, expected=expected) as chunks:
            data = b"".join(chunks)
        if len(data) != length or "sha256:" + hashlib.sha256(data).hexdigest() != checksum:
            raise BackendError("ARTIFACT_CORRUPT", "Result window checksum differs")
        return data

    def delete(self, key: str) -> None:
        validate_key(key)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            raise self._error(exc) from exc

    def presigned_get(self, key: str, *, expires_seconds: int = 60) -> str:
        validate_key(key)
        if type(expires_seconds) is not int or not 1 <= expires_seconds <= 60:
            raise BackendError("ARTIFACT_SIGNATURE_INVALID", "Download expiry must be 1–60 seconds")
        actual = self.head(key)
        params = dict(Bucket=self.bucket, Key=key, ResponseContentDisposition="attachment")
        if actual.version_id is not None:
            params["VersionId"] = actual.version_id
        # Opt-in private worker/operator port only. Authorized proxy is the revocable default.
        return str(
            self.client.generate_presigned_url(
                "get_object", Params=params, ExpiresIn=expires_seconds, HttpMethod="GET"
            )
        )
