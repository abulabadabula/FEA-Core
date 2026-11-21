"""Run with the isolated noneditable interpreter; this is local, not PG evidence."""

import hashlib
import importlib.metadata
import json
import math
import subprocess
import sys
import zipfile
from pathlib import Path

import fea_backend
from fea_backend.native_policy import imported_vendor_modules, install

install()

from fea_backend.domain.advanced3d import AdvancedResult  # noqa: E402
from fea_backend.domain.modal import ModalInput, ModalRawResult  # noqa: E402
from fea_backend.postprocessing.modal import verify_modal_result  # noqa: E402
from fea_backend.postprocessing.modal_inputs import contract_hash, freeze_modal_inputs  # noqa: E402
from fea_backend.solvers.native.advanced3d.modal import solve_modal  # noqa: E402
from fea_backend.solvers.native.connected3d.verification import POLICY  # noqa: E402
from fea_backend.solvers.native.frame3d.verification import benchmark_model, compiled  # noqa: E402

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent / "installed"
out.mkdir(exist_ok=False)
package = Path(fea_backend.__file__).resolve().parent
assert "site-packages" in package.parts and ".venv-native" in package.parts
wheel = root / ".tools/native-completion-r11/fea_backend-0.1.0-py3-none-any.whl"
sources = {
    p.relative_to(backend / "src").as_posix(): p.read_bytes()
    for p in sorted((backend / "src/fea_backend").rglob("*.py"))
}
with zipfile.ZipFile(wheel) as archive:
    wheel_sources = {
        n: archive.read(n) for n in archive.namelist()
        if n.endswith(".py") and n.startswith("fea_backend/")
        and not n.startswith("fea_backend/_migrations/")
    }
assert wheel_sources == sources
for name, data in sources.items():
    assert (package.parent / name).read_bytes() == data, name
model = compiled(benchmark_model(), POLICY)
request = ModalInput.model_validate(dict(
    case_id="modal:installed", mass=dict(nodal=[dict(node_id="node:j", mass_kg=1000)]),
    settings=dict(modes=3),
))
frozen = freeze_modal_inputs(model, request)
raw = ModalRawResult(input_hash=contract_hash(frozen), result=solve_modal(model, request.mass, request.settings).result)
quality = verify_modal_result(model, frozen, raw)
assert quality.status == "passed"
expected = [math.sqrt(k / 1000) / (2 * math.pi) for k in (
    3 * 200e9 * 4e-6 / 27, 3 * 200e9 * 8e-6 / 27, 200e9 * 0.01 / 3,
)]
observations = []
for mode, value in zip(raw.result.modes, expected, strict=True):
    error = abs(mode.frequency_hz - value)
    assert math.isclose(mode.frequency_hz, value, rel_tol=1e-10)
    observations.append(dict(mode=mode.index, expected_hz=value, observed_hz=mode.frequency_hz, absolute_error_hz=error))
for name, contract in (("input", frozen), ("raw", raw), ("quality", quality)):
    (out / f"{name}.json").write_text(contract.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (out / f"{type(contract).__name__}.schema.json").write_text(json.dumps(type(contract).model_json_schema(), indent=2) + "\n", encoding="utf-8")
command = [sys.executable, "-I", "-m", "fea_backend.solvers.native.advanced3d",
           str(backend / "examples/native-advanced/cantilever.request.json"), str(out / "cli-result.json")]
completed = subprocess.run(command, capture_output=True, text=True, timeout=60)
(out / "cli.log").write_text(completed.stdout + completed.stderr, encoding="utf-8")
assert completed.returncode == 0, completed.stdout + completed.stderr
cli = AdvancedResult.model_validate_json((out / "cli-result.json").read_bytes())
assert len(cli.modal.modes) == 3 and cli.modal.shape_is_physical_displacement is False
assert cli.spectra and cli.p_delta[0].converged
assert not imported_vendor_modules()
distributions = sorted((d.metadata["Name"], d.version) for d in importlib.metadata.distributions())
assert not any(any(term in name.casefold() for term in ("pynite", "femaster")) for name, _ in distributions)
receipt = dict(
    scope="Windows noneditable installed local numerical API/CLI; no production Worker claim",
    status="passed", executable=sys.executable, package=str(package),
    wheel_sha256=hashlib.sha256(wheel.read_bytes()).hexdigest(), source_count=len(sources),
    sources={name: hashlib.sha256(data).hexdigest() for name, data in sources.items()},
    distributions=distributions, vendor_modules_imported=imported_vendor_modules(),
    observations=observations, quality=quality.model_dump(mode="json"), cli_command=command,
)
(out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
print(json.dumps(dict(status="passed", sources=len(sources), distributions=len(distributions), maximum_frequency_error_hz=max(v["absolute_error_hz"] for v in observations))))
