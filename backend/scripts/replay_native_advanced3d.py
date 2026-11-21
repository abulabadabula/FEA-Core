"""Installed non-editable, no-Pynite replay for the local advanced numerical API."""

import importlib.metadata
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import UUID

from fea_backend.domain.advanced3d import AdvancedDocument, AdvancedResult
from fea_backend.solvers.native.advanced3d.api import analyze
from fea_backend.solvers.native.connected3d.building_benchmarks import benchmark
from fea_backend.solvers.native.connected3d.verification import POLICY
from fea_backend.solvers.native.frame3d.verification import benchmark_model

ROOT = Path(__file__).resolve().parents[1]


def documents() -> dict[str, AdvancedDocument]:
    cantilever = benchmark_model()
    cantilever["loads"][0]["force"] = [-15000, -1000, 0]
    spectrum = dict(
        id="EQ",
        modal_combination="CQC",
        direction_combination="SRSS",
        minimum_mass_ratio=0.9,
        insufficient_mass="warn",
        excitations=[
            dict(
                direction=d,
                scale_m_s2=2.0,
                extrapolation="constant",
                function=dict(
                    id="spectrum",
                    kind="response_spectrum",
                    damping=0.05,
                    points=[[0, 1], [0.5, 1], [2, 0.25], [10, 0.05]],
                ),
            )
            for d in ("UX", "UY")
        ],
    )
    inputs = {
        "cantilever": dict(
            model=cantilever,
            analysis=dict(
                mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
                modal=dict(modes=3),
                spectra=[spectrum],
                p_delta=dict(case_ids=["case:1"]),
            ),
        ),
        "frame-wall": dict(
            model=benchmark("frame-wall"),
            analysis=dict(
                mass=dict(element_self_mass=True), modal=dict(modes=12), spectra=[spectrum]
            ),
        ),
        "rigid-gravity": dict(
            model=benchmark("rigid-gravity"),
            analysis=dict(
                mass=dict(element_self_mass=True), modal=dict(modes=12), spectra=[spectrum]
            ),
        ),
    }
    return {
        name: AdvancedDocument.model_validate(
            dict(**value, revision_id=str(UUID(int=2527)), compiler=POLICY.model_dump(mode="json"))
        )
        for name, value in inputs.items()
    }


def main() -> None:
    assert not any(
        dist.metadata["Name"].casefold() == "pynitefea"
        for dist in importlib.metadata.distributions()
    )
    output = ROOT / "examples/native-advanced"
    output.mkdir(exist_ok=True)
    runs = []
    with tempfile.TemporaryDirectory(prefix="advanced-replay-", dir=ROOT / ".tools") as directory:
        for name, document in documents().items():
            source = output / f"{name}.request.json"
            source.write_text(document.model_dump_json(indent=2) + "\n", encoding="utf-8")
            target = Path(directory) / f"{name}.result.json"
            process = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-m",
                    "fea_backend.solvers.native.advanced3d",
                    str(source),
                    str(target),
                ],
                capture_output=True,
                text=True,
                timeout=120,
            )
            assert process.returncode == 0, process.stdout + process.stderr
            result = AdvancedResult.model_validate_json(target.read_bytes())
            direct = analyze(document)
            assert result == direct
            (output / f"{name}.result.json").write_text(
                result.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
            runs.append(
                dict(
                    name=name,
                    input_hash=result.input_hash,
                    runtime_source_hash=result.runtime_source_hash,
                    frequencies_hz=[m.frequency_hz for m in result.modal.modes],
                    mass_coverage={
                        d.direction: d.accessible_ratio for d in result.modal.direction_mass
                    },
                    spectrum_warnings=[w for s in result.spectra for w in s.warnings],
                    p_delta_cases=len(result.p_delta),
                    cli_exit_code=process.returncode,
                )
            )
    for cls in (AdvancedDocument, AdvancedResult):
        (output / f"{cls.__name__}.schema.json").write_text(
            json.dumps(cls.model_json_schema(), indent=2) + "\n", encoding="utf-8"
        )
    (output / "installed-replay.json").write_text(
        json.dumps(
            dict(
                execution="local numerical API and isolated Python CLI (not application Worker)",
                python=sys.executable,
                pynite_installed=False,
                runs=runs,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(runs))


if __name__ == "__main__":
    main()
