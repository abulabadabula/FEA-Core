import json

import numpy as np
import pytest

from fea_backend.domain.execution import PublishedResult
from fea_backend.solvers.registry import production_registry
from tests.integration.db.r05_support import submit
from tests.integration.db.r07_support import review, save_source
from tests.integration.db.test_http_jobs import http as http
from tests.integration.db.test_http_jobs import jobs as jobs
from tests.integration.db.test_http_jobs import pipeline as pipeline
from tests.integration.db.test_r06_surface_production import query_all
from tests.r07_cases import column_expected, document, original

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


@pytest.fixture(scope="session")
def registry():
    return production_registry(("native-connected-3d",))


@pytest.mark.parametrize(
    "kind", ["floor", "eccentric", "body", "modified", "rigid-uniform", "columns", "building"]
)
def test_r07_source_frozen_child_and_formal_connected_building_fields(
    http, pipeline, registry, tmp_path, kind
):
    client, headers, worker, _ = http
    prefix, frozen = save_source(http, pipeline, kind)
    baseline = 0.002 if kind in ("columns", "building") else 0
    prescribed = None
    if kind == "building":
        prescribed = [
            dict(node_id=s["node_id"], dof="UX", value=baseline)
            for s in frozen["canonical_model"]["supports"]
            if "UX" in s["fixed_dofs"]
        ] + [dict(node_id="node:1", dof="UZ", value=-1e-5)]
    response = review(http, prefix, frozen, registry, tmp_path, baseline, prescribed)
    assert response.status_code == 201, response.text
    plan = response.json()["plan"]
    created, body = submit(http, prefix, plan, "r07-" + kind)
    repeat = client.post(
        prefix + "/analysis-jobs",
        headers={**headers[0], "Idempotency-Key": "r07-" + kind},
        json=body,
    )

    assert repeat.json()["job_id"] == created.json()["job_id"]
    result = worker.tick()
    assert isinstance(result, PublishedResult), result
    assert result.quality == "passed" and result.measurements.exit_code == 0
    base = prefix + f"/results/{result.result_id}"
    summary = client.get(base + "/summary", headers=headers[0]).json()
    assert (
        summary["revision_id"] == frozen["metadata"]["revision_id"]
        and summary["plan_id"] == plan["plan_id"]
    )
    assert summary["attempt_id"] == str(result.attempt_id)
    assert (
        client.get(prefix + f"/revisions/{summary['revision_id']}", headers=headers[0]).json()
        == frozen
    )
    observations = []
    if kind in ("columns", "building"):
        for level in (1, 2, 3):
            values = []
            expected = np.zeros(6)
            source = original(kind)
            points = {n["id"]: np.array(n["coordinates"]) for n in source["nodes"]}
            for load in source["loads"]:
                if points[load["target_id"]][2] > (level - 1) * 3:
                    f = np.array(load["force"])
                    expected[:3] += f
                    expected[3:] += np.array(load["moment"]) + np.cross(
                        points[load["target_id"]] - [0, 0, (level - 1) * 3], f
                    )
            for field in ("story_force", "story_moment"):
                rows = query_all(client, base, headers[0], field, entity_ids=[f"story{level}"])
                assert len(rows) == 1
                values += rows[0]["components"]
                assert rows[0]["building_location"]["story_id"] == f"story{level}"
            assert values == pytest.approx(expected, rel=2e-9, abs=1e-7)
            observations.append(
                dict(
                    story=level,
                    field="cut_wrench",
                    expected=expected.tolist(),
                    actual=values,
                    absolute_errors=np.abs(np.array(values) - expected).tolist(),
                )
            )
            if kind == "columns":
                actual = query_all(
                    client,
                    base,
                    headers[0],
                    "story_translation",
                    entity_ids=[f"story{level}"],
                    components=["UX"],
                )[0]["components"][0]
                expected_u = baseline + column_expected(level)
                assert actual == pytest.approx(expected_u, rel=2e-9, abs=1e-12)
                observations.append(
                    dict(
                        story=level,
                        field="story_translation",
                        expected=expected_u,
                        actual=actual,
                        absolute_error=abs(actual - expected_u),
                    )
                )
        maximum = query_all(
            client,
            base,
            headers[0],
            "story_max_drift_ratio",
            entity_ids=["story2"],
            components=["DX"],
        )
        assert maximum[0]["co_occurring_vector"] is False
        assert maximum[0]["building_controls"][0]["component"] == "DX"
        if kind == "building":
            pier = query_all(client, base, headers[0], "pier_force", entity_ids=["pierX_1"])
            assert {r["building_location"]["interface"] for r in pier} == {"top", "bottom"}
            settlement = query_all(
                client,
                base,
                headers[0],
                "nodal_translation",
                entity_ids=["node:1"],
                components=["UZ"],
            )[0]
            assert settlement["components"][0] == pytest.approx(-1e-5, abs=1e-12)
        for support in frozen["canonical_model"]["supports"]:
            if "UX" not in support["fixed_dofs"]:
                continue
            row = query_all(
                client,
                base,
                headers[0],
                "nodal_translation",
                entity_ids=[support["node_id"]],
                components=["UX"],
            )[0]
            assert row["components"][0] == pytest.approx(baseline, abs=1e-12)
    else:
        fields = query_all(client, base, headers[0], "constraint_force")
        if kind != "modified":
            assert fields
        if kind in ("eccentric", "rigid-uniform", "body"):
            assert any(
                r.get("generated_for_member") and r.get("rigid_reference_node_id") for r in fields
            )
            member = query_all(client, base, headers[0], "member_displacement")
            assert member and all(r["station_reference"] == "elastic_face" for r in member)
    assert client.get(base + "/summary", headers=headers[2]).status_code == 404
    from tests.evidence import completion_evidence

    (completion_evidence("R07") / f"production-{kind}-{result.job_id}.json").write_text(
        json.dumps(
            dict(
                kind=kind,
                job_id=str(result.job_id),
                revision_id=summary["revision_id"],
                plan_id=plan["plan_id"],
                engine=plan["solver"],
                quality=result.quality,
                process_exit_code=result.measurements.exit_code,
                prescribed_displacements=plan["execution"]["settings"]["compiler"][
                    "prescribed_displacements"
                ],
                measurements=observations,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


@pytest.mark.parametrize(
    "fault", ["physical-reference-dof", "duplicate", "dependent", "conflict", "pier-story", "cut"]
)
def test_r07_invalid_spatial_and_building_plans_are_located_without_job(
    http, pipeline, registry, tmp_path, fault
):
    import copy

    value = document("building" if fault in ("pier-story", "cut") else "floor")
    model = value["model"]
    ref = model["constraints"][0]["referenceNodeId"]
    if fault == "physical-reference-dof":
        # Reference is a real member of the group, but no physical element supplies its RZ.
        model["nodes"].append(dict(id=99, x=0, y=0, z=3, restraints=[]))
        model["constraints"][0]["nodes"].append(99)
        model["constraints"][0]["referenceNodeId"] = 99
    elif fault in ("duplicate", "dependent"):
        other = copy.deepcopy(model["constraints"][0])
        other.update(id=99, name="explicit repeated equations")
        if fault == "dependent":
            other["nodes"] = [ref, next(n for n in other["nodes"] if n != ref)]
        model["constraints"].append(other)
    elif fault == "conflict":
        # Fixed reference UX=0 conflicts with explicitly prescribed slave UX=0.1m.
        for n in model["nodes"]:
            if n["id"] in model["constraints"][0]["nodes"]:
                n["restraints"] = ["UX", "UY", "RZ"]
    elif fault == "pier-story":
        model["building"]["piers"][0]["story_id"] = "story3"
    else:
        # A member bypassing an explicit story boundary makes the cut ambiguous.
        model["frames"][0]["nodes"][1] = int(
            model["building"]["stories"][1]["reference_node_id"].split(":")[1]
        )
    prefix, frozen = save_source(http, pipeline, "floor", value=value)
    prescribed = None
    if fault == "conflict":
        slave = next(n for n in model["constraints"][0]["nodes"] if n != ref)
        prescribed = [dict(node_id=f"node:{slave}", dof="UX", value=0.1)]
    response = review(http, prefix, frozen, registry, tmp_path, prescribed=prescribed)
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] and body["issues"]
    assert any(i.get("path") or i.get("pointer") or i.get("entity_id") for i in body["issues"]), (
        body
    )
    assert http[0].get(prefix + "/analysis-jobs", headers=http[1][0]).json()["items"] == []
    from tests.evidence import completion_evidence

    (completion_evidence("R07") / f"rejection-{fault}.json").write_text(
        json.dumps(body, indent=2) + "\n", encoding="utf-8"
    )
