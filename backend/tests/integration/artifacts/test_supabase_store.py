import io
import json
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from urllib.parse import urlsplit

import pytest

from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.supabase import SupabaseArtifactStore

KEY = "/".join(["a" * 32] * 4) + ".bin"


class MemoryTransport:
    """HTTP fault model; actual provider concurrency is checked by the Preview probe."""

    def __init__(self):
        self.objects = {}
        self.requests = []
        self.lock = Lock()
        self.truncated = False

    def open(self, request, *, timeout):
        assert timeout == 10
        path = urlsplit(request.full_url).path
        method = request.get_method()
        with self.lock:
            self.requests.append(request)
            if method == "POST":
                assert request.get_header("X-upsert") == "false"
                if path in self.objects:
                    raise urllib.error.HTTPError(
                        request.full_url,
                        400,
                        "duplicate",
                        {},
                        io.BytesIO(b'{"statusCode":"409","error":"Duplicate"}'),
                    )
                self.objects[path] = request.data
                return io.BytesIO(b"{}")
            if method == "DELETE":
                for key in json.loads(request.data)["prefixes"]:
                    self.objects.pop(path + "/" + key, None)
                return io.BytesIO(b"[]")
            if path not in self.objects:
                raise urllib.error.HTTPError(
                    request.full_url, 404, "missing", {}, io.BytesIO(b"{}")
                )
            data = self.objects[path]
            response = io.BytesIO(data)
            if self.truncated:
                response.headers = {"Content-Length": str(len(data) + 1)}
            return response


def store(transport=None, **kwargs):
    return SupabaseArtifactStore(
        "https://storage.invalid",
        "private",
        "sb_secret_TEST_ONLY",
        transport=transport or MemoryTransport(),
        **kwargs,
    )


def test_readback_ranges_and_immutable_identity():
    adapter = store()
    value = b"0123456789"
    expected = adapter.put_new(KEY, io.BytesIO(value))
    assert expected.checksum == digest(value) and expected.byte_length == len(value)
    assert adapter.head(KEY) == expected
    assert (
        adapter.read_verified_range(
            KEY, offset=3, length=4, expected=expected, checksum=digest(b"3456")
        )
        == b"3456"
    )
    adapter.delete(KEY)
    with pytest.raises(BackendError) as error:
        adapter.head(KEY)
    assert error.value.code == "RESOURCE_NOT_FOUND"


def test_simultaneous_immutable_uploads_have_one_winner():
    adapter = store()

    def upload(data):
        try:
            return adapter.put_new(KEY, io.BytesIO(data))
        except BackendError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(upload, [b"first", b"second"]))
    assert sum(item == "ARTIFACT_ALREADY_EXISTS" for item in results) == 1
    assert adapter.head(KEY) in [item for item in results if not isinstance(item, str)]


def test_persisted_artifact_metadata_reads_verified_full_object_and_indexed_window():
    adapter = store()
    value = b"0123456789"
    uploaded = adapter.put_new(KEY, io.BytesIO(value))
    # ArtifactService reconstructs this from the immutable DB record. Its ETag
    # placeholder is the checksum; provider-specific ETags are not persisted.
    persisted = uploaded.model_copy(update={"etag": uploaded.checksum})
    with adapter.open_range(KEY, expected=persisted) as chunks:
        assert b"".join(chunks) == value
    assert (
        adapter.read_verified_range(
            KEY, offset=3, length=4, expected=persisted, checksum=digest(b"3456")
        )
        == b"3456"
    )


def test_tampering_outside_requested_range_is_detected_before_yielding():
    transport = MemoryTransport()
    adapter = store(transport)
    expected = adapter.put_new(KEY, io.BytesIO(b"0123456789"))
    transport.objects["/storage/v1/object/private/" + KEY] = b"012345678X"
    with pytest.raises(BackendError) as error:
        with adapter.open_range(KEY, offset=0, length=1, expected=expected):
            pytest.fail("Corrupt object must not expose any bytes")
    assert error.value.code == "ARTIFACT_CORRUPT"


def test_input_budget_and_failed_input_do_not_publish():
    transport = MemoryTransport()
    adapter = store(transport, max_bytes=1024)
    with pytest.raises(BackendError) as error:
        adapter.put_new(KEY, io.BytesIO(b"x" * 1025))
    assert error.value.code == "ARTIFACT_TOO_LARGE"

    class FailedInput:
        def read(self, count):
            raise OSError("TEST_ONLY_STREAM_FAILURE")

    with pytest.raises(BackendError):
        adapter.put_new(KEY, FailedInput())
    assert not transport.requests and not transport.objects


def test_short_source_reads_are_not_mistaken_for_eof():
    class ShortReads(io.BytesIO):
        def read(self, count=-1):
            return super().read(min(2, count))

    adapter = store()
    assert adapter.put_new(KEY, ShortReads(b"abcdefghij")).checksum == digest(b"abcdefghij")


def test_truncated_and_oversized_reads_are_refused():
    transport = MemoryTransport()
    adapter = store(transport, max_bytes=1024)
    adapter.put_new(KEY, io.BytesIO(b"valid"))
    transport.truncated = True
    with pytest.raises(BackendError) as error:
        adapter.head(KEY)
    assert error.value.code == "ARTIFACT_CORRUPT"
    transport.truncated = False
    transport.objects["/storage/v1/object/private/" + KEY] = b"x" * 1025
    with pytest.raises(BackendError) as error:
        adapter.head(KEY)
    assert error.value.code == "ARTIFACT_TOO_LARGE"


@pytest.mark.parametrize("key", ["../secret", "a.bin", KEY + "?token=x"])
def test_invalid_names_never_make_network_requests(key):
    transport = MemoryTransport()
    with pytest.raises(BackendError):
        store(transport).head(key)
    assert not transport.requests


def test_secret_keys_use_apikey_without_being_sent_as_jwt():
    transport = MemoryTransport()
    store(transport).put_new(KEY, io.BytesIO(b"data"))
    assert all(r.get_header("Apikey") == "sb_secret_TEST_ONLY" for r in transport.requests)
    assert all(r.get_header("Authorization") is None for r in transport.requests)
