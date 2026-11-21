"""One-off protected Preview probe. Never retrieves or returns storage credentials."""

import base64
import hashlib
import hmac
import os
import sys
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import FastAPI, Header, HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
SHARED_PREFIX = "/".join(["0" * 32, "f" * 32, "f" * 32]) + "/"
SHARED_VALUE = b"fea-core-cross-deployment-storage/1"


@app.post("/probe")
def probe(authorization: str = Header(default="")) -> dict[str, object]:
    token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(401)
    if not os.environ.get("AWS_ACCESS_KEY_ID") or not os.environ.get("AWS_SECRET_ACCESS_KEY"):
        return {"status": "unavailable", "code": "S3_CREDENTIALS_MISSING"}
    client = boto3.client(
        "s3",
        endpoint_url="https://lokiupxjwajjrpafcweu.storage.supabase.co/storage/v1/s3",
        region_name="ap-northeast-1",
        config=Config(connect_timeout=5, read_timeout=10, retries={"max_attempts": 1}),
    )
    bucket = "fea-core-artifacts"
    key = "/".join(uuid4().hex for _ in range(4)) + ".bin"
    data = b"fea-core-private-storage-probe/1"
    checksum = base64.b64encode(hashlib.sha256(data).digest()).decode()
    stage = "put"
    created = False
    report: dict[str, object] = {"status": "failed"}
    try:
        client.put_object(
            Bucket=bucket, Key=key, Body=data, IfNoneMatch="*", ChecksumSHA256=checksum
        )
        created = True
        stage = "head_checksum"
        head = client.head_object(Bucket=bucket, Key=key, ChecksumMode="ENABLED")
        report["server_sha256"] = head.get("ChecksumSHA256") == checksum
        stage = "range"
        response = client.get_object(Bucket=bucket, Key=key, Range="bytes=0-7")
        with response["Body"] as body:
            report["range_matches"] = body.read(9) == data[:8]
        stage = "duplicate"
        try:
            client.put_object(Bucket=bucket, Key=key, Body=b"replacement", IfNoneMatch="*")
            report["overwrite_refused"] = False
        except ClientError as exc:
            report["overwrite_refused"] = str(exc.response["Error"]["Code"]) in {
                "PreconditionFailed",
                "412",
                "ConditionalRequestConflict",
                "409",
            }
        stage = "readback"
        response = client.get_object(Bucket=bucket, Key=key)
        with response["Body"] as body:
            report["content_unchanged"] = body.read(len(data) + 1) == data
        report["status"] = (
            "passed"
            if all(v is True for k, v in report.items() if k != "status")
            else "incompatible"
        )
        return report
    except ClientError as exc:
        return {"status": "failed", "stage": stage, "code": str(exc.response["Error"]["Code"])}
    except Exception:
        return {"status": "failed", "stage": stage, "code": "STORAGE_PROBE_FAILED"}
    finally:
        if created:
            try:
                client.delete_object(Bucket=bucket, Key=key)
            except Exception:
                report["cleanup"] = "failed"


@app.post("/probe-supabase")
def probe_supabase(authorization: str = Header(default="")) -> dict[str, object]:
    token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(401)
    service_key = os.environ.get("FEA_ARTIFACT_SUPABASE_KEY", "")
    if not service_key:
        return {"status": "unavailable", "code": "SUPABASE_STORAGE_KEY_MISSING"}
    import io
    from concurrent.futures import ThreadPoolExecutor

    from fea_backend.errors import BackendError
    from fea_backend.infrastructure.artifacts.supabase import SupabaseArtifactStore

    adapter = SupabaseArtifactStore(
        "https://lokiupxjwajjrpafcweu.supabase.co", "fea-core-artifacts", service_key
    )
    key = "/".join(uuid4().hex for _ in range(4)) + ".bin"
    race_key = "/".join(uuid4().hex for _ in range(4)) + ".bin"
    report: dict[str, object] = {}
    created = False
    try:
        value = b"fea-core-supabase-rest-integrity/1"
        expected = adapter.put_new(key, io.BytesIO(value))
        created = True
        report["full_sha256"] = expected.checksum == "sha256:" + hashlib.sha256(value).hexdigest()
        report["repeat_read"] = adapter.head(key) == expected
        with adapter.open_range(key, offset=2, length=7, expected=expected) as chunks:
            report["verified_range"] = b"".join(chunks) == value[2:9]
        try:
            adapter.put_new(key, io.BytesIO(b"replacement"))
            report["overwrite_refused"] = False
        except BackendError as exc:
            report["overwrite_refused"] = exc.code == "ARTIFACT_ALREADY_EXISTS"
        report["content_unchanged"] = adapter.head(key) == expected
        import urllib.error
        import urllib.request

        public_url = adapter.endpoint + "/storage/v1/object/public/" + adapter.bucket + "/" + key
        try:
            with urllib.request.urlopen(public_url, timeout=10) as response:
                report["anonymous_read_refused"] = not 200 <= response.status < 300
        except urllib.error.HTTPError as exc:
            report["anonymous_read_refused"] = exc.code in {400, 401, 403, 404}
            exc.close()

        def upload(data: bytes) -> str:
            try:
                adapter.put_new(race_key, io.BytesIO(data))
                return "created"
            except BackendError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(upload, [b"first", b"second"]))
        report["concurrent_one_winner"] = results == ["ARTIFACT_ALREADY_EXISTS", "created"]
        # Corrupt only this disposable probe object; the old descriptor must refuse it.
        adapter.delete(key)
        adapter.put_new(key, io.BytesIO(value[:-1] + b"X"))
        try:
            with adapter.open_range(key, offset=0, length=1, expected=expected) as chunks:
                b"".join(chunks)
            report["tamper_refused"] = False
        except BackendError as exc:
            report["tamper_refused"] = exc.code == "ARTIFACT_CORRUPT"
        report["status"] = "passed" if all(value is True for value in report.values()) else "failed"
        return report
    except BackendError as exc:
        return {"status": "failed", "code": exc.code}
    finally:
        if created:
            for name in (key, race_key):
                try:
                    adapter.delete(name)
                except BackendError:
                    report["cleanup"] = "failed"


def shared_adapter(authorization: str):
    token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(401)
    service_key = os.environ.get("FEA_ARTIFACT_SUPABASE_KEY", "")
    if not service_key:
        raise HTTPException(503, "SUPABASE_STORAGE_KEY_MISSING")
    from fea_backend.infrastructure.artifacts.supabase import SupabaseArtifactStore

    return SupabaseArtifactStore(
        "https://lokiupxjwajjrpafcweu.supabase.co", "fea-core-artifacts", service_key
    )


@app.post("/probe-supabase/write-shared")
def write_shared(authorization: str = Header(default="")) -> dict[str, str]:
    import io

    adapter = shared_adapter(authorization)
    key = SHARED_PREFIX + uuid4().hex + ".bin"
    adapter.put_new(key, io.BytesIO(SHARED_VALUE))
    return {"key": key, "status": "created"}


@app.post("/probe-supabase/read-shared")
def read_shared(body: dict[str, str], authorization: str = Header(default="")) -> dict[str, bool]:
    import io

    from fea_backend.infrastructure.artifacts.local import hash_stream

    adapter = shared_adapter(authorization)
    key = body.get("key", "")
    if not key.startswith(SHARED_PREFIX):
        raise HTTPException(400)
    expected = hash_stream(io.BytesIO(SHARED_VALUE), limit=1_048_576)
    try:
        with adapter.open_range(key, expected=expected) as chunks:
            return {"shared_content_verified": b"".join(chunks) == SHARED_VALUE}
    finally:
        adapter.delete(key)
