"""Run with the noneditable interpreter and -I; audit bytes and native modal math."""

import hashlib
import importlib.metadata
import json
import math
import sys
import zipfile
from pathlib import Path


def main():
    workspace, wheel, output = map(Path, sys.argv[1:])
    import fea_backend
    from fea_backend.native_policy import imported_vendor_modules, install

    install()
    package = Path(fea_backend.__file__).resolve().parent
    assert "site-packages" in package.parts
    source = workspace / "backend/src/fea_backend"
    expected = {p.relative_to(source).as_posix(): p.read_bytes() for p in source.rglob("*.py")}
    source_count = len(expected)
    actual = {
        p.relative_to(package).as_posix()
        for p in package.rglob("*.py")
        if "_migrations" not in p.parts
    }
    assert actual == set(expected)
    migrations = workspace / "backend/migrations"
    expected.update(
        {
            "_migrations/" + p.relative_to(migrations).as_posix(): p.read_bytes()
            for p in migrations.rglob("*.py")
        }
    )
    expected["_migrations/alembic.ini"] = (workspace / "backend/alembic.ini").read_bytes()
    expected["_migrations/script.py.mako"] = (migrations / "script.py.mako").read_bytes()
    with zipfile.ZipFile(wheel) as archive:
        for name, data in expected.items():
            assert archive.read("fea_backend/" + name) == data
            assert (package / name).read_bytes() == data
    distributions = sorted(
        [[d.metadata["Name"], d.version] for d in importlib.metadata.distributions()]
    )
    assert distributions == json.loads((output.parent / "distributions-before.json").read_text())

    from fea_backend.domain.advanced3d import MassDefinition, ModalSettings
    from fea_backend.domain.modal import ModalInput, ModalRawResult
    from fea_backend.postprocessing.modal import verify_modal_result
    from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs
    from fea_backend.solvers.native.advanced3d.common import source_hash
    from fea_backend.solvers.native.advanced3d.modal import solve_modal
    from fea_backend.solvers.native.connected3d.verification import POLICY
    from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled

    fingerprint = (
        "sha256:"
        + hashlib.sha256(
            b"".join(
                p.relative_to(source).as_posix().encode() + b"\0" + p.read_bytes() + b"\0"
                for p in sorted(source.rglob("*.py"))
            )
        ).hexdigest()
    )
    assert source_hash() == fingerprint
    model = compiled(benchmark_model(), POLICY)
    mass = MassDefinition(nodal=({"node_id": "node:j", "mass_kg": 1000},))
    reference = [
        math.sqrt(k / 1000) / (2 * math.pi)
        for k in [3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3]
    ]
    results = []
    for method, verification in [
        ("reciprocal_symmetric_dense/1", None),
        ("reciprocal_symmetric_dense/1", "dense_spectral/1"),
        ("reciprocal_sparse_coordinate/1", None),
        ("reciprocal_sparse_coordinate/1", "dense_spectral/1"),
        ("reciprocal_sparse_coordinate/1", "sparse_inertia/1"),
    ]:
        settings = ModalSettings(modes=3, method=method, verification=verification)
        frozen = freeze_modal_inputs(
            model, ModalInput(case_id="modal:1", mass=mass, settings=settings)
        )
        result = solve_modal(model, mass, settings).result
        raw = ModalRawResult(input_hash=contract_hash(frozen), result=result)
        report = verify_modal_result(model, frozen, raw)
        assert report.status == "passed" and result.method == method
        assert report.reference_version == verification
        assert (report.sparse_reference is not None) == (verification == "sparse_inertia/1")
        diagnostics = result.solver_diagnostics
        assert (diagnostics is not None) == (method == "reciprocal_sparse_coordinate/1")
        if diagnostics is not None:
            assert diagnostics.version == frozen.solver_diagnostics_version
            assert diagnostics.reduced_dofs == result.reduced_dofs
            assert diagnostics.requested_modes == len(result.modes)
            assert diagnostics.inverse_applications == (
                diagnostics.arpack_inverse_applications
                + diagnostics.refinement_inverse_applications
            )
        actual = [m.frequency_hz for m in result.modes]
        errors = [abs(a / b - 1) for a, b in zip(actual, reference, strict=True)]
        assert max(errors) < 1e-9
        results.append(
            dict(
                method=method,
                verification=verification,
                frequencies=actual,
                relative_errors=errors,
                quality="passed",
                solver_diagnostics=(
                    diagnostics.model_dump(mode="json") if diagnostics is not None else None
                ),
                sparse_reference=(
                    report.sparse_reference.model_dump(mode="json")
                    if report.sparse_reference is not None
                    else None
                ),
            )
        )
    assert not imported_vendor_modules()
    output.write_text(
        json.dumps(
            dict(
                status="passed",
                package=str(package),
                wheel=str(wheel),
                wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(),
                source_count=source_count,
                migration_python_count=sum(
                    p.startswith("_migrations/") and p.endswith(".py") for p in expected
                ),
                sources={
                    name: hashlib.sha256(data).hexdigest()
                    for name, data in sorted(expected.items())
                },
                runtime_source_hash=fingerprint,
                distributions=distributions,
                modal_results=results,
                expected_frequencies=reference,
                vendor_modules_imported=imported_vendor_modules(),
            ),
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
