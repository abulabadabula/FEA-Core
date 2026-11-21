"""Package existing verified fixtures for a manual demo; no solve or acceptance grant."""

import hashlib
import json
import math
from pathlib import Path

from fea_backend.native_policy import install

ROOT = Path(__file__).resolve().parents[2]
DESTINATION = ROOT / "backend/examples/demos/windows-local-cantilever-2026-11-17"


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def main():
    install()
    from fea_backend.domain.modal import ModalInput
    from fea_backend.preprocessing.importers import import_document
    from tests.numerical.native3d.test_spectrum_quality import spectrum
    from tests.r05_cases import IY, IZ, A, E, L, document, source_profile

    DESTINATION.mkdir(parents=True, exist_ok=True)
    project = document(3)
    modal = ModalInput(
        case_id="modal:1",
        mass=dict(nodal=[dict(node_id="node:2", mass_kg=1000)]),
        settings=dict(modes=3),
    )
    settings = spectrum()
    project["model"]["modalAnalysis"] = modal.model_dump(mode="json")
    project["model"]["spectrumDefinitions"] = [settings.model_dump(mode="json")]
    raw = (json.dumps(project, indent=2) + "\n").encode("utf-8")
    imported = import_document(raw, source_profile(3))
    assert imported.canonical_model is not None, imported.issues
    assert imported.source_json == raw
    assert imported.canonical_model.metadata["modal_analysis"] == modal.model_dump(mode="json")
    assert imported.canonical_model.metadata["spectrum_definitions"] == [
        settings.model_dump(mode="json")
    ]
    mass, acceleration = 1000.0, 2.0
    stiffness_y = 3 * E * IZ / L**3
    frequencies = sorted(
        math.sqrt(k / mass) / (2 * math.pi) for k in (3 * E * IY / L**3, stiffness_y, E * A / L)
    )
    reference = dict(
        kind="INDEPENDENT_ANALYTICAL_REFERENCE_NOT_A_SOLVER_RESULT",
        synthetic=True,
        engineering_default=False,
        assumptions="Prismatic linear-elastic EB cantilever; nodal translation mass only; "
        "three retained modes; uncoupled axes; constant dimensionless spectrum1",
        inputs=dict(
            length_m=L,
            youngs_modulus_pa=E,
            area_m2=A,
            iy_m4=IY,
            iz_m4=IZ,
            tip_mass_kg=mass,
            scale_m_s2=acceleration,
            damping_ratio=0.05,
        ),
        formulas=dict(
            frequency_hz="sqrt(k/m)/(2*pi); k=3EI/L^3 or EA/L",
            static_tip_uy="-1000/(3*E*Iz/L^3)",
            spectrum_tip_uy="m*scale*Sa/(3*E*Iz/L^3)",
            base_fy="m*scale*Sa",
            base_mz="m*scale*Sa*L",
        ),
        modal_frequency_hz=frequencies,
        static_case_2_tip_uy_m=-1000 / stiffness_y,
        spectrum_uy_translation_peak_m=mass * acceleration / stiffness_y,
        spectrum_base_fy_peak_n=mass * acceleration,
        spectrum_base_mz_peak_nm=mass * acceleration * L,
        result_semantics="Spectrum peaks are unsigned and nonsimultaneous; not a signed vector",
    )
    prior = (
        ROOT
        / "backend/examples/native-completion/R14/browser-map-2026-11-16-a/browser-spectrum.json"
    )
    receipt = json.loads(prior.read_text(encoding="utf-8"))
    assert receipt["status"] == "passed" and receipt["statisticalMap"] and receipt["mapProbe"]
    assert all(
        math.isclose(a, b, rel_tol=1e-10)
        for a, b in zip(frequencies, receipt["frequencies"], strict=True)
    )
    assert math.isclose(reference["spectrum_base_fy_peak_n"], receipt["baseFY"], rel_tol=1e-10)
    assert math.isclose(
        reference["spectrum_uy_translation_peak_m"], receipt["mapTip"], rel_tol=1e-10
    )
    (DESTINATION / "SYNTHETIC-cantilever-fea3d.json").write_bytes(raw)
    write(DESTINATION / "modal-input.json", modal.model_dump(mode="json"))
    write(DESTINATION / "spectrum-settings.json", settings.model_dump(mode="json"))
    write(DESTINATION / "analytical-reference.json", reference)
    paths = [p for p in DESTINATION.glob("*.json") if p.name != "manifest.json"]
    if (DESTINATION / "README.md").is_file():
        paths.append(DESTINATION / "README.md")
    write(
        DESTINATION / "manifest.json",
        dict(
            status="PREPARED_IMPORT_VALIDATED",
            synthetic=True,
            real_model_acceptance="NOT_RUN_PENDING_MODEL",
            user_acceptance_granted=False,
            clean_os_qualification="BLOCKED_NOT_RUN",
            numerical_or_browser_tests_rerun=False,
            source_fixture="tests.r05_cases.document(3)",
            reference_receipt=str(prior.relative_to(ROOT)),
            reference_receipt_sha256=hashlib.sha256(prior.read_bytes()).hexdigest(),
            validation="Production importer accepts the source and retains modal/spectrum inputs; "
            "elementary reference values match the previously qualified browser receipt",
            files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
            source_files={
                str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in (
                    Path(__file__).resolve(),
                    ROOT / "backend/tests/r05_cases.py",
                    ROOT / "backend/tests/numerical/native3d/test_spectrum_quality.py",
                )
            },
        ),
    )
    print(
        json.dumps(
            dict(
                status="PREPARED_IMPORT_VALIDATED",
                project=str(DESTINATION),
                solver_or_browser_rerun=False,
                user_acceptance_granted=False,
            )
        )
    )


if __name__ == "__main__":
    main()
