"""External SDK example. Requires a configured API and a separate running worker.

Only synthetic/authorized input should be supplied. Credentials come from memory/env;
the resume file stores IDs/ETags/key, never a token or numerical result array.
"""

import argparse
import json
import os
from pathlib import Path
from uuid import UUID, uuid4

from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.publication import CreatedModel
from fea_backend.domain.queries import FrozenPlan, ResultQuery
from fea_backend.sdk import FEAClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--project", type=UUID, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--dimension", type=int, choices=(2, 3), required=True)
    parser.add_argument("--case", default="case:1")
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    scope = {"origin": args.url, "project": str(args.project), "dimension": args.dimension}
    state = json.loads(args.state.read_text()) if args.state.exists() else {"scope": scope}
    if state.get("scope") != scope:
        parser.error("Resume file belongs to a different API/project/dimension")

    def persist(**patch):
        state.update(patch)
        temporary = args.state.with_suffix(args.state.suffix + ".tmp")
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        temporary.replace(args.state)

    def draft_saved(draft):
        persist(draft={"id": str(draft.draft.draft_id), "etag": draft.etag})

    with FEAClient(args.url, lambda: os.environ["FEA_ACCESS_TOKEN"]) as client:
        if "binding" not in state:
            persist(
                binding=client.create_model(
                    args.project, "External SDK example", args.dimension
                ).model_dump(mode="json")
            )
        binding = CreatedModel.model_validate(state["binding"])
        if "revision" not in state:
            draft = state.get("draft")
            published = client.save_revision(
                args.project,
                binding.branch.branch_id,
                args.source.read_text(encoding="utf-8"),
                args.profile,
                branch_etag=binding.etag,
                base_revision_id=binding.branch.head_revision_id,
                draft_id=UUID(draft["id"]) if draft else None,
                draft_etag=draft["etag"] if draft else None,
                on_draft=draft_saved,
            )
            persist(revision=str(published.revision.revision_id))
        revision = UUID(state["revision"])
        if "plan" not in state:
            if not client.validate(args.project, revision).compilation_ready:
                raise SystemExit(
                    "MODEL_VALIDATION_FAILED; inspect saved revision, local source retained"
                )
            request = PlanInput.model_validate(
                {
                    "analysis": {
                        "kind": "linear_static",
                        "case_ids": [args.case],
                        "output_fields": ["nodal_translation"],
                        "wall_time_seconds": 120,
                        "memory_mib": 512,
                    }
                }
            )
            plan = client.create_plan(args.project, revision, request)
            persist(plan=plan.model_dump(mode="json"), key=str(uuid4()))
        plan = FrozenPlan.model_validate(state["plan"])
        print("Reviewed", plan.plan.solver.engine, plan.plan.plan_hash)
        if "job" not in state:
            persist(job=str(client.submit(args.project, plan, idempotency_key=state["key"]).job_id))
        job = UUID(state["job"])
        client.wait(args.project, job, timeout=300)
        overview = client.summary(args.project, job_id=job)
        print("Published", overview.result_id, overview.quality, "revision", overview.revision_id)
        for row in client.query_results(
            args.project,
            overview.result_id,
            ResultQuery(
                field="nodal_translation",
                entity_ids=("node:2",),
                components=("UY",),
                limit=1,
            ),
        ):
            print(row.entity_id, row.components, row.unit)


if __name__ == "__main__":
    main()
