"""Fresh source/import/mesh fixtures for frontend and frozen Worker acceptance."""

import json

import pytest

from fea_backend.domain.mesh import MeshRequest
from fea_backend.preprocessing.importers import import_document
from fea_backend.preprocessing.meshing import build_mesh
from tests.evidence import completion_evidence
from tests.numerical.meshing.test_cartesian import opening
from tests.r06_cases import document, source_profile


def mesh_document(kind):
    value = document(kind)
    model = value if kind.startswith("plane-") else value["model"]
    region = model["areas" if kind.startswith("plane-") else "shells"][0]
    region["openings"] = [opening()]
    model["meshSettings"] = dict(
        generator="generate",
        generator_version="structured-cartesian/1",
        target_size_m=0.25,
        seed=19,
        generation=dict(output_topology="plane4"),
    )
    return value


@pytest.mark.parametrize("kind", ["plane-stress", "shell-thick", "mixed"])
def test_source_opening_and_mesh_definition_import_lossless(kind):
    doc = mesh_document(kind)
    imported = import_document(json.dumps(doc).encode(), source_profile(kind))
    assert imported.canonical_model is not None, imported.issues
    model = imported.canonical_model
    face = next(e for e in model.elements if e.kind == "surface")
    assert face.openings[0].model_dump() == opening()
    assert model.metadata["mesh_settings"]["seed"] == 19
    result = build_mesh(
        MeshRequest.model_validate(
            dict(
                model=model.model_dump(mode="json"),
                revision_id="00000000-0000-0000-0000-000000001010",
                settings=model.metadata["mesh_settings"],
            )
        )
    )
    assert result.mesh is not None, result.quality.issues
    out = completion_evidence("R10")
    out.mkdir(parents=True, exist_ok=True)
    (out / f"mesh-{kind}.json").write_text(
        json.dumps(
            dict(
                document=doc,
                model=model.model_dump(mode="json"),
                mesh=result.mesh.model_dump(mode="json"),
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def test_installed_input_documents_are_canonical_and_explicit():
    from fea_backend.domain.models import CanonicalModel
    from tests.r10_cases import wall_piers

    inputs = []
    for kind in ("plane-stress", "shell-thick", "mixed"):
        result = import_document(json.dumps(mesh_document(kind)).encode(), source_profile(kind))
        assert result.canonical_model is not None, result.issues
        inputs.append(dict(kind=kind, model=result.canonical_model.model_dump(mode="json")))
    inputs.append(
        dict(
            kind="wall-piers",
            model=CanonicalModel.model_validate(wall_piers()).model_dump(mode="json"),
        )
    )
    target = completion_evidence("R10") / "installed-inputs.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(inputs, indent=2) + "\n", encoding="utf-8")
