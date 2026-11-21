"""Offline botocore request/response contracts; NOT a real bucket acceptance test."""

import base64
import hashlib
import io
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import boto3
import pytest
from botocore.config import Config
from botocore.response import StreamingBody
from botocore.stub import ANY, Stubber

from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.s3 import S3ArtifactStore


@pytest.fixture
def s3():
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="TEST_ONLY",
        aws_secret_access_key="TEST_ONLY",
        config=Config(signature_version="s3v4"),
    )
    with Stubber(client) as stub:
        yield S3ArtifactStore(client, "test-private-bucket", namespace="test-only"), stub
        stub.assert_no_pending_responses()
    client.close()


def key():
    return "/".join(uuid4().hex for _ in range(4)) + ".bin"


def head(payload=b"0123456789"):
    return dict(
        ContentLength=len(payload),
        ETag='"opaque-etag"',
        VersionId="version-1",
        ChecksumSHA256=base64.b64encode(hashlib.sha256(payload).digest()).decode(),
        ChecksumType="FULL_OBJECT",
    )


def add_head(stub, name, response=None):
    stub.add_response(
        "head_object",
        head() if response is None else response,
        {"Bucket": "test-private-bucket", "Key": name, "ChecksumMode": "ENABLED"},
    )


def test_sdk_conditional_create_and_server_full_object_checksum(s3):
    store, stub = s3
    name, payload = key(), b"0123456789"
    stub.add_response(
        "put_object",
        {},
        dict(
            Bucket=store.bucket,
            Key=name,
            Body=ANY,
            ContentLength=10,
            ContentType="application/octet-stream",
            IfNoneMatch="*",
            ChecksumSHA256=head()["ChecksumSHA256"],
        ),
    )
    add_head(stub, name)
    actual = store.put_new(name, io.BytesIO(payload))
    assert actual.checksum == "sha256:" + hashlib.sha256(payload).hexdigest()
    assert actual.version_id == "version-1" and actual.byte_length == 10


def test_sdk_conflict_never_overwrites(s3):
    store, stub = s3
    stub.add_client_error("put_object", "PreconditionFailed", http_status_code=412)
    with pytest.raises(BackendError) as error:
        store.put_new(key(), io.BytesIO(b"other bytes"))
    assert error.value.code == "ARTIFACT_ALREADY_EXISTS"


@pytest.mark.parametrize(
    "change",
    [
        {"ChecksumSHA256": None},
        {"ChecksumType": "COMPOSITE"},
        {"ChecksumSHA256": "not-base64"},
        {"ChecksumSHA256": "eA=="},
    ],
)
def test_missing_or_composite_server_checksums_fail_closed(s3, change):
    store, stub = s3
    response, name = {**head(), **change}, key()
    response = {k: v for k, v in response.items() if v is not None}
    add_head(stub, name, response)
    with pytest.raises(BackendError):
        store.head(name)


@pytest.mark.parametrize("damage", [None, "range", "etag", "version", "truncated"])
def test_sdk_ranges_are_bound_to_head_identity_and_body_is_closed(s3, damage):
    store, stub = s3
    name = key()
    add_head(stub, name)
    source = io.BytesIO(b"234" if damage != "truncated" else b"2")
    response = dict(
        ContentLength=3,
        ContentRange="bytes 2-4/10",
        ETag='"opaque-etag"',
        VersionId="version-1",
        Body=StreamingBody(source, 3),
    )
    if damage in {"range", "etag", "version"}:
        response[{"range": "ContentRange", "etag": "ETag", "version": "VersionId"}[damage]] = "bad"
    stub.add_response(
        "get_object",
        response,
        dict(
            Bucket=store.bucket,
            Key=name,
            Range="bytes=2-4",
            IfMatch='"opaque-etag"',
            VersionId="version-1",
        ),
    )
    if damage is None:
        with store.open_range(name, offset=2, length=3) as chunks:
            assert b"".join(chunks) == b"234"
    else:
        with pytest.raises(BackendError):
            with store.open_range(name, offset=2, length=3) as chunks:
                b"".join(chunks)
    assert source.closed


def test_sdk_signature_parameters_are_bounded_but_expiry_not_cloud_verified(s3):
    store, stub = s3
    name = key()
    add_head(stub, name)
    # This only verifies local SDK signing parameters, not bucket access or wall-clock expiry.
    query = parse_qs(urlsplit(store.presigned_get(name, expires_seconds=12)).query)
    assert query["X-Amz-Expires"] == ["12"]
    assert query["versionId"] == ["version-1"]
    assert query["response-content-disposition"] == ["attachment"]
    for invalid in (0, 61, True):
        with pytest.raises(BackendError):
            store.presigned_get(name, expires_seconds=invalid)


@pytest.mark.parametrize("code", ["AccessDenied", "NoSuchKey"])
def test_sdk_storage_details_are_not_in_public_errors(s3, code):
    store, stub = s3
    stub.add_client_error("head_object", code, service_message="SECRET TEST ONLY bucket/path")
    with pytest.raises(BackendError) as error:
        store.head(key())
    assert error.value.code == "RESOURCE_NOT_FOUND"
    assert "SECRET" not in str(error.value)


@pytest.mark.parametrize("corrupt", [False, True])
def test_indexed_window_checks_digest_in_addition_to_s3_version(s3, corrupt):
    store, stub = s3
    name = key()
    add_head(stub, name)
    expected = store.head(name)
    add_head(stub, name)
    source = io.BytesIO(b"bad" if corrupt else b"234")
    stub.add_response(
        "get_object",
        dict(
            ContentLength=3,
            ContentRange="bytes 2-4/10",
            ETag='"opaque-etag"',
            VersionId="version-1",
            Body=StreamingBody(source, 3),
        ),
        dict(
            Bucket=store.bucket,
            Key=name,
            Range="bytes=2-4",
            IfMatch='"opaque-etag"',
            VersionId="version-1",
        ),
    )
    digest = "sha256:" + hashlib.sha256(b"234").hexdigest()
    if corrupt:
        with pytest.raises(BackendError) as failure:
            store.read_verified_range(name, offset=2, length=3, expected=expected, checksum=digest)
        assert failure.value.code == "ARTIFACT_CORRUPT"
    else:
        assert (
            store.read_verified_range(name, offset=2, length=3, expected=expected, checksum=digest)
            == b"234"
        )
    assert source.closed
