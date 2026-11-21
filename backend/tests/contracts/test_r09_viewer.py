"""Real native results for cross-language viewer/probe validation, without golden FE outputs."""

import json
from pathlib import Path

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.queries import ResultProvenance
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from tests.contracts.test_r06_surfaces import frontend_requests, imported, solve
from tests.evidence import completion_evidence
from tests.r07_cases import BACKEND, document


def test_real_native_viewer_fixtures_and_independent_beam_probe(tmp_path):
    registry = production_registry(("native-2d", "native-shell-3d", "native-connected-3d"))
    beam = CanonicalModel.model_validate_json(
        (BACKEND / "examples/canonical/cantilever.json").read_bytes()
    )
    # Additional actual static case verifies that the view cannot mix case values.
    value = beam.model_dump(mode="json")
    original = value["load_cases"][0]
    value["load_cases"].append(
        {
            **original,
            "id": "case:reverse",
            "patterns": [
                {**term, "factor": -0.5 * term.get("factor", 1)} for term in original["patterns"]
            ],
        }
    )
    beam = CanonicalModel.model_validate(value)
    connected = import_document(
        json.dumps(document("body")).encode(), "frontend-fea3d-workspace-v1"
    ).canonical_model
    assert connected is not None
    models = [beam, imported("shell-thick"), connected]
    requests = frontend_requests(models, registry, tmp_path / "requests.json")
    rows = []
    for kind, model, request in zip(("beam2d", "shell", "body"), models, requests, strict=True):
        if kind == "beam2d":
            request = request.model_copy(
                update={
                    "analysis": request.analysis.model_copy(
                        update={"case_ids": ("case:1", "case:reverse")}
                    )
                }
            )
        bundle = solve(registry, model, request)[0]
        if kind == "beam2d":
            tip = next(
                r
                for r in bundle.fields
                if r.field == "nodal_translation"
                and r.entity_id == "node:2"
                and r.case_id == "case:1"
            )
            expected = -1000 * 3**3 / (3 * 200e9 * 8.33e-6)
            assert abs(tip.components[1] - expected) < 1e-12
            assert tip.components[2] is None and tip.availability[2] is False
        metadata = bundle.normalization
        rows.append(
            dict(
                kind=kind,
                model=model.model_dump(mode="json"),
                rows=[row.model_dump(mode="json") for row in bundle.fields],
                overview=dict(
                    result_id=str(bundle.manifest.result_id),
                    quality=bundle.quality,
                    provenance=ResultProvenance.model_validate(
                        metadata.model_dump(include=set(ResultProvenance.model_fields))
                    ).model_dump(mode="json"),
                    summary=metadata.summary.model_dump(mode="json"),
                ),
            )
        )
    target: Path = completion_evidence("R09") / "native-viewer-fixtures.json"
    target.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
