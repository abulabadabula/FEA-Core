"""Source boundary body-force, traction and explicit self-weight SI resultants."""

import json

import pytest

from fea_backend.preprocessing.importers import import_document
from tests.contracts.test_r06_surfaces import cases as cases
from tests.contracts.test_r06_surfaces import frontend_requests, solve
from tests.r06_cases import dimension, document, source_profile


@pytest.mark.parametrize(
    "kind", ["plane-stress", "plane-strain", "membrane", "plate-thin", "shell-thick"]
)
@pytest.mark.parametrize("selfweight", [False, True])
def test_r06_source_body_traction_and_selfweight_have_distinct_SI_resultants(
    cases, kind, selfweight, tmp_path
):
    value = document(kind)
    model = value if dimension(kind) == 2 else value["model"]
    model["loads"] = []
    normal = kind in ("plate-thin", "shell-thick")
    axis = 2 if normal else 0
    direction = -1 if normal else 1
    if selfweight:
        model["gravity"] = [direction if i == axis else 0 for i in range(3)]
        (model["definitions"] if dimension(kind) == 2 else model)["patterns"][0]["selfWeight"] = 1
        magnitude = 100 * 0.1  # Explicit rho * thickness * unit area * unit acceleration.
    else:
        model["loads"] = [
            dict(
                id=1,
                patternId=1,
                target="area:1" if dimension(kind) == 2 else "shell:1",
                values=[
                    (0.001 * direction if i == axis else 0)
                    for i in range(3 if dimension(kind) == 2 else 6)
                ],
            )
        ]
        magnitude = 0.1 if dimension(kind) == 2 else 1  # N/m³ * t versus N/m².
    imported = import_document(json.dumps(value).encode(), source_profile(kind))
    assert imported.canonical_model is not None, imported.issues
    request = frontend_requests([imported.canonical_model], cases[0], tmp_path / "body.json")[0]
    bundle, _, _ = solve(cases[0], imported.canonical_model, request)
    reaction = [
        sum((r.components[i] or 0) for r in bundle.fields if r.field == "support_force")
        for i in range(3)
    ]
    for i in range(3):
        assert reaction[i] == pytest.approx(-direction * magnitude if i == axis else 0, abs=1e-10)
    moments = [
        sum((r.components[i] or 0) for r in bundle.fields if r.field == "support_moment")
        for i in range(3)
    ]
    for row in (r for r in bundle.fields if r.field == "support_force"):
        x, y, z = row.coordinates
        fx, fy, fz = (v or 0 for v in row.components)
        for i, v in enumerate((y * fz - z * fy, z * fx - x * fz, x * fy - y * fx)):
            moments[i] += v
    expected_moment = [magnitude / 2, -magnitude / 2, 0] if normal else [0, 0, magnitude / 2]
    assert moments == pytest.approx(expected_moment, abs=1e-10)
