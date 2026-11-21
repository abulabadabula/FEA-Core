"""Preview-only operator acceptance of a fixed, synthetic demo model.

This module is deliberately absent from main/Production. It never accepts model,
identity, database, bucket, command or solver input from a caller.
"""

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from fastapi import Header, HTTPException, Response

from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.queries import ResultQuery, SubmitJobRequest
from fea_backend.domain.security import AuthenticatedIdentity
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.workers.cloud.dispatch import notify

PROJECT = UUID("104bb758-e727-4c03-b6b0-3f061f967b93")
PRINCIPAL = UUID("2882699a-5443-40a8-bfef-f7449e13329f")
SUBJECT = "326ec963-a360-4ee6-9fa1-78fe15e9d3a9"
NAME = "FEA fixed cloud acceptance 512MiB v2"


def install(app):
    if os.environ.get("VERCEL_ENV") != "preview":
        return

    def identity(authorization):
        token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
        if not token or not hmac.compare_digest(authorization, "Bearer " + token):
            raise HTTPException(401)
        store = app.state.authorization.store
        assert isinstance(store, PostgresIdentityStore)
        binding = store.resolve(app.state.settings.identity_issuer, SUBJECT)
        if binding is None or binding[0] != PRINCIPAL:
            raise HTTPException(403)
        # resolve() returns (principal_id, binding_id), exactly as OIDCProvider uses.
        return AuthenticatedIdentity(
            principal_id=binding[0],
            identity_binding_id=binding[1],
            kind="oidc",
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )

    def revision(who):
        models = app.state.models
        found = [m for m in models.list(who, PROJECT, limit=100) if m.name == NAME]
        if len(found) > 1:
            raise HTTPException(409, "Acceptance model is ambiguous")
        if found:
            model = found[0]
            branch = models.branches(who, PROJECT, model.model_id)[0]
            if branch.head_revision_id is not None:
                return branch.head_revision_id
            branch_etag = '"branch:' + str(branch.branch_id) + ':0"'
        else:
            created = models.create(who, PROJECT, NAME, 2)
            branch, branch_etag = created.branch, created.etag
        source = Path(__file__).with_name("cloud_acceptance_model.json").read_bytes()
        saved = models.save_draft(who, PROJECT, branch.branch_id, source, "canonical-si/1", None)
        published = models.publish(
            who,
            PROJECT,
            branch.branch_id,
            saved.draft.draft_id,
            source,
            "canonical-si/1",
            None,
            if_match=branch_etag,
            draft_etag=saved.etag,
        )
        return published.revision.revision_id

    @app.post("/acceptance/start", status_code=202)
    def start(response: Response, authorization: str = Header(default="")):
        who = identity(authorization)
        rev = revision(who)
        existing = [
            j for j in app.state.jobs.list(who, PROJECT, limit=100).items if j.revision_id == rev
        ]
        if existing:
            job = min(existing, key=lambda j: j.created_at)
        else:
            frozen = app.state.analysis_plans.create(
                who,
                PROJECT,
                rev,
                PlanInput.model_validate(
                    {
                        "analysis": {
                            "kind": "linear_static",
                            "case_ids": ["case:1"],
                            "output_fields": ["nodal_translation", "support_force", "member_force"],
                            "wall_time_seconds": 30,
                            "memory_mib": 512,
                        },
                    }
                ),
            )
            body = SubmitJobRequest(
                plan_id=frozen.plan.plan_id, expected_plan_hash=frozen.plan.plan_hash
            )
            job = app.state.jobs.submit_plan(who, PROJECT, body, "cloud-acceptance-native-v2")
            replay = app.state.jobs.submit_plan(who, PROJECT, body, "cloud-acceptance-native-v2")
            assert replay.job_id == job.job_id
        notify(job)
        response.headers["Location"] = "/acceptance/jobs/" + str(job.job_id)
        response.headers["Cache-Control"] = "no-store"
        return job.model_dump(mode="json")

    @app.post("/acceptance/storage-sentinel")
    def storage_sentinel(authorization: str = Header(default="")):
        import io

        from fea_backend.errors import BackendError
        from fea_backend.infrastructure.artifacts.factory import artifact_store
        from fea_backend.workers.cloud.health import SENTINEL_BYTES, SENTINEL_KEY

        identity(authorization)
        store = artifact_store(app.state.settings)
        try:
            store.put_new(SENTINEL_KEY, io.BytesIO(SENTINEL_BYTES))
        except BackendError as exc:
            if exc.code != "ARTIFACT_EXISTS":
                raise
        descriptor = store.head(SENTINEL_KEY)
        assert descriptor.byte_length == len(SENTINEL_BYTES)
        assert descriptor.checksum == "sha256:" + hashlib.sha256(SENTINEL_BYTES).hexdigest()
        return {"verified": True, "checksum": descriptor.checksum}

    @app.post("/acceptance/admission-check", status_code=202)
    def admission_check(authorization: str = Header(default="")):
        who = identity(authorization)
        rev = revision(who)
        frozen = app.state.analysis_plans.create(
            who,
            PROJECT,
            rev,
            PlanInput.model_validate(
                {
                    "analysis": {
                        "kind": "linear_static",
                        "case_ids": ["case:1"],
                        "output_fields": ["nodal_translation", "support_force"],
                        "wall_time_seconds": 30,
                        "memory_mib": 512,
                    }
                }
            ),
        )
        # The current operator account has exhausted its two real admissions.
        # This fixed request must be rejected without a job, outbox or VM.
        job = app.state.jobs.submit_plan(
            who,
            PROJECT,
            SubmitJobRequest(
                plan_id=frozen.plan.plan_id,
                expected_plan_hash=frozen.plan.plan_hash,
            ),
            "cloud-acceptance-admission-check-v1",
        )
        return {"unexpected_job_id": str(job.job_id)}

    @app.post("/acceptance/redeliver")
    def redeliver(authorization: str = Header(default="")):
        import asyncio

        from fea_backend.workers.cloud.dispatch import publish
        from fea_backend.workers.cloud.messages import Notification

        who = identity(authorization)
        rev = revision(who)
        jobs = [
            j
            for j in app.state.jobs.list(who, PROJECT, limit=100).items
            if j.revision_id == rev and j.state == "succeeded"
        ]
        if len(jobs) != 1:
            raise HTTPException(409)
        for generation in (1, 3):
            asyncio.run(
                publish(
                    Notification(job_id=jobs[0].job_id, generation=generation),
                    f"acceptance-stale-{jobs[0].job_id}-{generation}",
                )
            )
        return {"job_id": str(jobs[0].job_id), "sent": 2}

    @app.get("/acceptance/jobs/{job_id}")
    def status(job_id: UUID, authorization: str = Header(default="")):
        who = identity(authorization)
        job = app.state.jobs.get(who, PROJECT, job_id)
        if job.revision_id != revision(who):
            raise HTTPException(404)
        value = {
            "job": job.model_dump(mode="json"),
            "events": [
                e.model_dump(mode="json") for e in app.state.jobs.events(who, PROJECT, job_id)
            ],
        }
        if job.state == "succeeded":
            result = app.state.results.for_job(who, PROJECT, job_id)
            value["result"] = result.model_dump(mode="json")
            value["displacement"] = app.state.result_queries.query(
                who,
                PROJECT,
                result.result_id,
                ResultQuery(
                    field="nodal_translation", case_ids=("case:1",), entity_ids=("node:2",)
                ),
            ).model_dump(mode="json")
            value["reaction"] = app.state.result_queries.query(
                who,
                PROJECT,
                result.result_id,
                ResultQuery(field="support_force", case_ids=("case:1",), entity_ids=("node:1",)),
            ).model_dump(mode="json")
            verified = []
            for ref in (result.manifest_artifact, result.fields_artifact, result.raw_artifact):
                with app.state.artifacts.open_range(who, PROJECT, ref.artifact_id) as (
                    descriptor,
                    chunks,
                ):
                    data = b"".join(chunks)
                digest = "sha256:" + hashlib.sha256(data).hexdigest()
                assert digest == ref.checksum and len(data) == ref.byte_length
                verified.append(
                    {
                        "artifact_id": str(ref.artifact_id),
                        "checksum": digest,
                        "byte_length": len(data),
                    }
                )
            value["verified_downloads"] = verified
        return value
