"""Installed adapter checks for stable beam RX/RY/RZ releases in a shell model.

The RY reference is independently derived from strip shear/bending energy plus
the two root-hinged EB beams, rather than from the tested element implementation.
The unloaded RZ joint coordinate is explicitly restrained in that synthetic model.
"""

import json
import math
from pathlib import Path
from uuid import UUID, uuid4

from fea_backend.application.analysis_plans.planner import Planner, require_frozen_adapter
from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.contracts import PlanInput, ResultManifest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import ResourceLimits
from fea_backend.domain.serialization import content_hash
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.shell.adapter import ENGINE
from fea_backend.solvers.native.shell.verification import POLICY, benchmark_model
from fea_backend.solvers.registry import production_registry

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    registry = production_registry((ENGINE,))
    observations = []
    for release in ("RX", "RY", "RZ"):
        value = benchmark_model(mixed=True)
        for element in value["elements"]:
            if element["kind"] == "frame3d":
                element["releases_j" if release == "RZ" else "releases_i"] = [release]
        if release == "RZ":
            value["supports"] += [dict(node_id=n, fixed_dofs=["RZ"]) for n in ("n1", "n2")]
        canonical = CanonicalModel.model_validate(value)
        request = PlanInput.model_validate(
            dict(
                analysis=dict(
                    kind="linear_static",
                    case_ids=["case"],
                    output_fields=[
                        "nodal_translation",
                        "nodal_rotation",
                        "support_force",
                        "support_moment",
                        "member_force",
                        "member_displacement",
                        "shell_surface_stress",
                    ],
                    wall_time_seconds=60,
                    memory_mib=512,
                ),
                solver=dict(mode="auto", allowed_engines=[ENGINE]),
                settings=dict(compiler=POLICY.model_dump(mode="json"), postprocessing={}),
            )
        )
        preview = Planner(registry).preview(
            canonical, UUID(int=23), content_hash(canonical), request, ResourceLimits()
        )
        assert preview.plan is not None, preview
        plan = preview.plan
        assert plan.execution is not None
        compiled = compile_model(
            canonical,
            CompileRequest(
                revision_id=plan.revision_id,
                revision_hash=plan.revision_hash,
                settings=plan.execution.settings.compiler,
            ),
        ).model
        assert compiled is not None
        adapter = require_frozen_adapter(plan, compiled, registry).adapter
        raw = adapter.solve(adapter.prepare(compiled, plan), uuid4())
        manifest = ResultManifest(
            result_id=uuid4(),
            revision_id=plan.revision_id,
            plan_id=plan.plan_id,
            attempt_id=raw.attempt_id,
            engine=ENGINE,
            engine_version=plan.solver.engine_version,
            adapter_version=plan.solver.adapter_version,
            artifacts=(),
        )
        bundle = adapter.normalize_results(raw, manifest, model=compiled, plan=plan)
        assert bundle.quality == "passed"
        EI_shell, EI_beam = 1e7 * 0.1**3 / 12, 100.0
        expected_w, expected_ry = -1 / (2 * (EI_shell + 2 * EI_beam)), 1 / (EI_shell + 2 * EI_beam)
        if release == "RY":
            shear = (5 / 6) * (1e7 / 2) * 0.1  # kappa*G*t*b, L=b=1m, nu=0
            a, b, c = (
                shear + 6 * EI_beam,
                shear / 2 + 6 * EI_beam,
                shear / 4 + EI_shell + 6 * EI_beam,
            )
            determinant = a * c - b * b
            expected_w, expected_ry = -b / determinant, a / determinant
        w = next(
            r.components[2]
            for r in bundle.fields
            if r.entity_id == "n1" and r.field == "nodal_translation"
        )
        ry = next(
            r.components[1]
            for r in bundle.fields
            if r.entity_id == "n1" and r.field == "nodal_rotation"
        )
        assert w is not None and ry is not None
        assert math.isclose(w, expected_w, rel_tol=2e-10, abs_tol=1e-12)
        assert math.isclose(ry, expected_ry, rel_tol=2e-10, abs_tol=1e-12)
        observations.append(
            dict(
                release=release,
                quality=bundle.quality,
                tip_uz=w,
                expected_uz=expected_w,
                tip_ry=ry,
                expected_ry=expected_ry,
            )
        )
    output = ROOT / "examples/native-shell/release-checks.json"
    output.write_text(
        json.dumps(
            dict(scope="installed_adapter_independent_release_checks", observations=observations),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
