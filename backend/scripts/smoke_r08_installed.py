"""Installed native child -> verified pack -> exact float64 binary page, no source imports."""

import hashlib
import json
import struct
import tempfile
from pathlib import Path
from uuid import UUID

import fea_backend
from fea_backend.application.analysis_plans.planner import Planner
from fea_backend.application.result_queries.codec import decode_rows, encode_rows, read_file_rows
from fea_backend.domain.contracts import PlanInput
from fea_backend.domain.execution import ProcessLimits, SolveContext
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.native_policy import imported_vendor_modules
from fea_backend.preprocessing.importers import import_document
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.numerical import execute

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "examples/native-completion/R08"
installed = Path(fea_backend.__file__).resolve().parent
assert not installed.is_relative_to(ROOT / "src")
sources = sorted((ROOT / "src/fea_backend").rglob("*.py"))
source_sha = {}
for path in sources:
    assert (
        path.read_bytes() == (installed / path.relative_to(ROOT / "src/fea_backend")).read_bytes()
    )
    source_sha[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
observations = []
for kind in ("beam2d", "shell-thick"):
    if kind == "beam2d":
        model = CanonicalModel.model_validate_json(
            (ROOT / "examples/canonical/cantilever.json").read_bytes()
        )
        engine = "native-2d"
        fields = ["nodal_translation", "member_force", "member_displacement"]
    else:
        imported = import_document(
            (ROOT / "examples/native-completion/R06/browser-source-shell-thick.json").read_bytes(),
            "frontend-fea3d-workspace-v1",
        )
        assert imported.canonical_model is not None, imported.issues
        model = imported.canonical_model
        engine = "native-shell-3d"
        fields = ["nodal_translation", "shell_surface_stress"]
    request = json.loads((ROOT / "examples/plans/static-normalized-request.json").read_bytes())
    request["analysis"]["output_fields"] = fields
    request["settings"]["compiler"]["shell_policy"] = (
        "reject" if kind == "beam2d" else "planar_surface_cartesian"
    )
    preview = Planner(production_registry((engine,))).preview(
        model,
        UUID(int=808),
        content_hash(model),
        PlanInput.model_validate(request),
        ResourceLimits(),
    )
    assert preview.plan is not None, preview.code
    with tempfile.TemporaryDirectory(prefix="fea-installed-r08-") as work:
        directory = Path(work) / "attempt"
        header, measurements = execute(
            SolveContext(
                model=model,
                plan=preview.plan,
                attempt_id=UUID(int=809),
                result_id=UUID(int=810),
                limits=ProcessLimits(wall_seconds=30, cpu_seconds=25, memory_mib=512),
            ),
            directory,
        )
        assert header.fields_encoding == "fea-indexed-npy/1" and header.fields_index is not None
        assert header.quality == "passed" and measurements.error_code is None
        rows = tuple(
            read_file_rows(directory / "output/fields.bin", header.fields_index, header.field_rows)
        )
        binary = encode_rows(rows[:100])
        decoded, page = decode_rows(binary)
        assert decoded == rows[:100] and page is None
        for a, b in zip(rows[:100], decoded, strict=True):
            for original, restored in zip(a.components, b.components, strict=True):
                assert original is restored is None or struct.pack("<d", original) == struct.pack(
                    "<d", restored
                )
        observations.append(
            dict(
                kind=kind,
                rows=len(rows),
                binary_bytes=len(binary),
                pack_bytes=(directory / "output/fields.bin").stat().st_size,
                measurements=measurements.model_dump(mode="json"),
                fields_checksum=header.fields_checksum,
            )
        )
assert not imported_vendor_modules()
receipt = dict(
    installed_sources_equal=len(sources),
    source_sha256=source_sha,
    observations=observations,
    vendor_modules_imported=imported_vendor_modules(),
)
(OUT / "installed-indexed.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(
    json.dumps(
        dict(
            installed_sources_equal=len(sources),
            observations=observations,
            vendor_modules_imported=imported_vendor_modules(),
        )
    )
)
