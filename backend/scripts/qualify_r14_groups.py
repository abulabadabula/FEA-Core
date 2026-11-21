"""Focused R14 real-PG refresh; each module owns a separate disposable database."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
BASE = BACKEND / "examples/native-completion/R14"


def main():
    for label, target, browser in [
        ("qualification-2026-11-16-c", "test_r14_qualification.py", False),
        ("api-2026-11-16-a", "test_r14_api.py", False),
        ("waiting-2026-11-16-a", "test_r14_waiting.py", False),
        ("csv-2026-11-16-a", "test_r14_csv.py", False),
        ("installed-2026-11-16-a", "test_r14_current_installed.py", False),
        *[
            (
                "browser-" + mode + "-2026-11-16-a",
                "test_r14_browser.py::test_r14_real_spectrum_ui_and_worker[" + mode + "]",
                True,
            )
            for mode in ("map", "wait", "csv")
        ],
    ]:
        if "--early-core" in sys.argv[1:] and not label.startswith(("api-", "waiting-")):
            continue
        if "--browsers-only" in sys.argv[1:] and not label.startswith("browser-"):
            continue
        directory = BASE / label
        if (directory / "acceptance.json").exists():
            prior = json.loads((directory / "acceptance.json").read_text())
            assert prior["exit_code"] == 0, "Use a new suffix for a failed group"
            continue
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "owner.json").open("x", encoding="utf-8") as owner:
            json.dump(dict(pid=os.getpid(), label=label), owner)
        env = {
            **os.environ,
            "PYTHONPATH": "src",
            "FEA_NATIVE_EVIDENCE_STEP": "R14",
            "FEA_NATIVE_EVIDENCE_RUN": label,
            "FEA_TEST_RUNTIME_PYTHON": str(
                BACKEND / ".tools/r30-advanced-2026-11-16/runtime/Scripts/python.exe"
            ),
            "FEA_BROWSER_MODULE": (
                "C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/"
                "dependencies/node/node_modules/playwright"
            ),
            "FEA_BROWSER_EXECUTABLE": (
                "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
            ),
        }
        selected = "tests/integration/db/" + target
        targets = [selected]
        command = [
            sys.executable,
            "scripts/run_postgres_tests.py",
            "--timeout-seconds",
            "1200" if "qualification" in label else "600",
            "--no-periodic-traceback",
        ]
        for item in targets:
            command += ["--test-path", item]
        if browser:
            command += ["--run-browser"]
        (directory / "command.json").write_text(json.dumps(command, indent=2))
        before = set((BACKEND / ".pg-test").glob("run-*"))
        print(label + ": started", flush=True)
        with (directory / "runner.log").open("w") as stream:
            result = subprocess.run(
                command, cwd=BACKEND, env=env, stdout=stream, stderr=subprocess.STDOUT
            )
        candidates = [
            p
            for p in set((BACKEND / ".pg-test").glob("run-*")) - before
            if (p / "result.json").exists()
            and json.loads((p / "result.json").read_text()).get("selected_test_paths") == targets
        ]
        assert len(candidates) == 1, "Ambiguous owned run"
        for name, destination in [
            ("result.json", "acceptance.json"),
            ("pytest.xml", "junit.xml"),
            ("native-profile.json", "native-profile.json"),
            ("pytest.log", "pytest.log"),
        ]:
            if (candidates[0] / name).exists():
                shutil.copy2(candidates[0] / name, directory / destination)
        print(label + ": exit " + str(result.returncode), flush=True)
        assert result.returncode == 0, "Failure preserved; inspect before continuing"


if __name__ == "__main__":
    main()
