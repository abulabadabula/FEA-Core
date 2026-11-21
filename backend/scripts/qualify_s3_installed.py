"""Current installed S3 CLI and exact backup/restore on owned test databases only."""

import argparse
import io
import json
import runpy
from contextlib import redirect_stdout
from pathlib import Path
from uuid import UUID, uuid4


def restore_cases(config, tick):
    from fastapi.testclient import TestClient

    from fea_backend.api.app import create_app
    from fea_backend.config import Settings
    from fea_backend.infrastructure.backup.common import HEAD, checksum, local_url
    from fea_backend.infrastructure.backup.restore import restore
    from fea_backend.infrastructure.backup.snapshot import backup, inspect_backup
    from fea_backend.infrastructure.db.engine import make_engine

    assert local_url(config["target_url"]).database.startswith("fea_test_recovery_")
    archive, destination = Path(config["archive"]), Path(config["destination"])
    engine = make_engine(config["source_url"], pool_size=1, max_overflow=0)
    try:
        saved = backup(
            engine,
            config["source_url"],
            Settings(_env_file=None, **config["settings"]),
            archive,
            Path(config["pg_bin"]),
        )
    finally:
        engine.dispose()
    manifest = inspect_backup(archive)
    assert manifest.schema_revision == HEAD and manifest.references is not None
    manifest_checksum = checksum(archive / "manifest.json")
    restored = restore(
        config["target_url"],
        archive,
        destination,
        UUID(config["credential_id"]),
        Path(config["pg_bin"]),
    )
    assert restored["references"] == manifest.references.model_dump(mode="json")
    credential = json.loads((destination / "credential.json").read_text())
    headers = {"Authorization": "Bearer " + credential["token"]}
    old_headers = {"Authorization": "Bearer " + config["old_token"]}
    settings = Settings(_env_file=destination / ".env")
    fresh_jobs = []
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        assert client.get("/api/v1/auth/me", headers=old_headers).status_code == 401
        for case in config["readbacks"]:
            response = client.get(case["endpoint"], headers=headers)
            assert response.status_code == 200 and response.json() == case["status"], case["label"]
            for query in case["queries"]:
                response = client.request(
                    query["method"],
                    case["endpoint"] + "/" + query["route"],
                    headers=headers,
                    **({"json": query["body"]} if query["method"] == "POST" else {}),
                )
                assert response.status_code == query["status_code"], case["label"]
                if query["status_code"] == 200:
                    assert response.json() == query["expected"], (case["label"], query["route"])
                else:
                    # Error traces identify the new HTTP request, not restored data.
                    assert response.json()["trace_id"] and query["expected"]["trace_id"]
                    assert {k: v for k, v in response.json().items() if k != "trace_id"} == {
                        k: v for k, v in query["expected"].items() if k != "trace_id"
                    }, (case["label"], query["route"])
        # Claiming rejects captured old authority before creating an attempt.
        for _ in config["pending"]:
            assert tick(settings) == dict(status="idle", job_id=None)
        for endpoint in config["pending"]:
            status = client.get(endpoint, headers=headers).json()
            assert status["job"]["state"] == "cancelled" and status["output"] is None
            assert status["job"]["error_code"] == "AUTHORIZATION_REVOKED"
            assert status["job"]["attempt_count"] == status["job"]["reserved_ms"] == 0
            assert status.get("diagnostic") is None
        for case in config["readbacks"]:
            if case["status"]["job"]["state"] != "succeeded":
                continue
            response = client.post(case["review_url"], headers=headers, json=case["review_body"])
            assert response.status_code == 200, response.text
            review = response.json()
            assert review["task"] is not None and not review["issues"], case["label"]
            body = dict(task=review["task"], expected_review_hash=review["review_hash"])
            assert (
                client.post(
                    case["submit_url"],
                    json=body,
                    headers={**old_headers, "Idempotency-Key": "old-" + uuid4().hex},
                ).status_code
                == 401
            )
            response = client.post(
                case["submit_url"],
                json=body,
                headers={**headers, "Idempotency-Key": "fresh-" + uuid4().hex},
            )
            assert response.status_code == 202, response.text
            job_id = response.json()["job"]["job_id"]
            assert tick(settings) == dict(status="processed", job_id=job_id)
            endpoint = case["endpoint"].rsplit("/", 1)[0] + "/" + job_id
            current = client.get(endpoint, headers=headers).json()
            assert current["job"]["state"] == "succeeded", current
            assert current["source"] == case["status"]["source"], case["label"]
            assert current["job"]["attempt_count"] == 1 and current["job"]["reserved_ms"] == 0
            for key in ("task_hash", "receipt_hash", "dependency_hash"):
                if key in case["status"]["output"]:
                    assert current["output"][key] == case["status"]["output"][key], (
                        case["label"],
                        key,
                    )
            for query in case["queries"]:
                response = client.request(
                    query["method"],
                    endpoint + "/" + query["route"],
                    headers=headers,
                    **({"json": query["body"]} if query["method"] == "POST" else {}),
                )
                assert response.status_code == 200, response.text
                actual, expected = response.json(), query["expected"]
                # Fresh envelopes bind the fresh job/artifact; signed payloads
                # and all nested provenance/numerical values remain exact.
                if "artifact_checksum" in actual:
                    assert actual["artifact_checksum"] == current["output"]["artifact"]["checksum"]
                assert {
                    k: v for k, v in actual.items() if k not in {"job_id", "artifact_checksum"}
                } == {
                    k: v for k, v in expected.items() if k not in {"job_id", "artifact_checksum"}
                }, (case["label"], query["route"])
            fresh_jobs.append(
                dict(
                    label=case["label"],
                    job_id=job_id,
                    endpoint=endpoint,
                    receipt_hash=current["output"]["receipt_hash"],
                )
            )
        assert checksum(archive / "manifest.json") == manifest_checksum
    return dict(
        backup_objects=saved["objects"],
        restore_objects=restored["objects"],
        manifest_references=manifest.references.model_dump(mode="json"),
        exact_original_statuses=len(config["readbacks"]),
        exact_query_readbacks=sum(len(c["queries"]) for c in config["readbacks"]),
        failed_diagnostics_exact=sum(
            c["status"]["job"]["state"] == "failed" for c in config["readbacks"]
        ),
        old_credentials_rejected=True,
        queued_old_authority_cancelled_without_attempt=True,
        pending_count=len(config["pending"]),
        archive_unchanged=True,
        fresh_authority_jobs=fresh_jobs,
    )


def main():
    parser = argparse.ArgumentParser()
    for option in ("config", "workspace", "wheel", "output"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--action", choices=["worker", "restore"], required=True)
    args = parser.parse_args()
    from fea_backend.native_policy import imported_vendor_modules, install

    install()
    shared = runpy.run_path(str(Path(__file__).with_name("qualify_history_installed.py")))
    evidence = shared["audit"](args.workspace.resolve(), args.wheel.resolve(), args.expected_source)
    config = json.loads(args.config.read_text())
    from fea_backend.infrastructure.backup.common import local_url

    assert local_url(config["source_url"]).database.startswith("fea_test_")
    if args.action == "worker":
        from fea_backend.cli import main as cli

        records = []
        for expected in config["job_ids"]:
            output = io.StringIO()
            with redirect_stdout(output):
                code = cli(["worker", "--once", "--env-file", config["env_file"]])
            record = json.loads(output.getvalue())
            assert code == 0 and record == dict(status="processed", job_id=expected), record
            records.append(record)
        evidence["worker_cli_records"] = records
    else:
        evidence.update(restore_cases(config, shared["tick"]))
    assert not imported_vendor_modules()
    evidence.update(
        status="passed", action=args.action, vendor_modules_imported=imported_vendor_modules()
    )
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(evidence, stream, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
