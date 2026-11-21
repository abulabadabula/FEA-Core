"""One-off protected Preview probe. Never retrieves or returns storage credentials."""

import base64
import hashlib
import hmac
import os
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from fastapi import FastAPI, Header, HTTPException

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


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
