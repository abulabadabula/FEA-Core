"""Sequential owned-PG evidence refresh; preserve failures and reuse passing groups."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[4]
ROOT = BACKEND.parent
BASE = BACKEND / "examples/native-completion/R30"
HERE = Path(__file__).resolve().parent
RUNTIME = BACKEND / ".tools/r30-advanced-2026-11-16"
REPLAY_TAGS = {"s3-safety-r18": "b"}
GROUPS = [
    ("s2-installed", "S2", ["test_history_installed_restore"], 600),
    ("s3-installed", "S3", ["test_s3_installed_restore"], 600),
    ("s2-history", "S2", ["test_r15_history"], 600),
    ("s2-failures", "S2", ["test_r15_failures"], 600),
    *[
        (f"s3-prod-r{step}", "S3", ["test_" + module], 600)
        for step, module in (
            (16, "r16_refusals"),
            (17, "r17_axial"),
            (18, "r18_material_static"),
            (19, "r19_layers"),
            (20, "r20_direct"),
        )
    ],
    *[
        (f"s3-safety-r{step}", "S3", ["test_" + module], 600)
        for step, module in (
            (16, "r16_limits"),
            (17, "r17_limits"),
            (18, "r18_limits"),
            (19, "r19_revocation"),
            (20, "r20_limits"),
        )
    ],
    ("s2-browser", "S2", ["test_r15_browser"], 360),
    *[(f"s3-browser-r{n}", "S3", [f"test_r{n}_browser"], 360) for n in range(16, 21)],
]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def profile_dir(short):
    return BASE / (short + "-Windows-local-2026-11-16")


def declare():
    for short in ["S2", "S3"]:
        directory = profile_dir(short)
        profile = read(directory / "profile.json")
        original = directory / "profile-before-grouping.json"
        if not original.exists():
            shutil.copy2(directory / "profile.json", original)
        profile["required_profiles"] = (
            ["ordinary"]
            + (["test_result_not_ready"] if short == "S3" else [])
            + [label for label, owner, _, _ in GROUPS if owner == short]
        )
        write(directory / "profile.json", profile)
        runs = read(directory / "runs.json")
        pending = [
            dict(
                label=label,
                kind="postgres",
                targets=["tests/integration/db/" + name + ".py" for name in names],
            )
            for label, owner, names, _ in GROUPS
            if owner == short and label not in runs
        ]
        write(directory / "pending-runs.json", pending)


def bind_browser(group, directory):
    if group == "s2-browser":
        label, relative = "history", "r15-replay/history/browser.json"
    else:
        step = int(group.rsplit("r", 1)[1])
        label, workflow = {
            16: ("pdelta", "ordinary"),
            17: ("axial", "success"),
            18: ("hinge", "displacement"),
            19: ("layers", "layers"),
            20: ("direct", "success"),
        }[step]
        relative = f"r{step}-replay/{workflow}/browser.json"
    source = directory / relative
    assert source.exists(), (group, "Required representative browser receipt missing")
    receipt = read(source)
    assert receipt["status"] == "passed" and not receipt["external"] and not receipt["pageErrors"]
    owner = "S2" if group == "s2-browser" else "S3"
    destination = profile_dir(owner) / "browsers" / label / "browser.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def run_group(label, owner, names, timeout):
    directory = BASE / ("refresh-" + label + "-2026-11-16-" + REPLAY_TAGS.get(label, "a"))
    receipt = directory / "acceptance.json"
    if receipt.exists():
        value = read(receipt)
        assert value["exit_code"] == 0, "Failed evidence requires a new explicit replay suffix"
        print(label + ": already passed; reused", flush=True)
        return
    directory.mkdir(parents=True, exist_ok=True)
    targets = ["tests/integration/db/" + name + ".py" for name in names]
    browser = "browser" in label
    env = {
        **os.environ,
        "PYTHONPATH": "src",
        "FEA_NATIVE_EVIDENCE_STEP": "R30",
        "FEA_NATIVE_EVIDENCE_RUN": directory.name,
        "FEA_TEST_RUNTIME_PYTHON": str(RUNTIME / "runtime/Scripts/python.exe"),
        "FEA_HISTORY_INSTALLED_ROOT": str(RUNTIME),
        "FEA_S3_INSTALLED_ROOT": str(RUNTIME),
        "FEA_BROWSER_MODULE": "C:/Users/CSEen/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright",
        "FEA_BROWSER_EXECUTABLE": "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    }
    command = [
        sys.executable,
        "scripts/run_postgres_tests.py",
        "--timeout-seconds",
        str(timeout),
        "--no-periodic-traceback",
    ]
    if browser:
        command.append("--run-browser")
    for target in targets:
        command.extend(["--test-path", target])
    before = set((BACKEND / ".pg-test").glob("run-*"))
    started = time.time()
    write(
        directory / "command.json",
        dict(
            argv=command,
            targets=targets,
            browser=browser,
            runtime=str(RUNTIME),
            per_job_limits_changed=False,
        ),
    )
    print(label + ": started", flush=True)
    with (directory / "runner.log").open("w", encoding="utf-8") as stream:
        result = subprocess.run(
            command, cwd=BACKEND, env=env, stdout=stream, stderr=subprocess.STDOUT
        )
    candidates = []
    for path in set((BACKEND / ".pg-test").glob("run-*")) - before:
        if (path / "result.json").exists():
            metadata = read(path / "result.json")
            if metadata.get("selected_test_paths") == targets:
                candidates.append(path)
    assert len(candidates) == 1, "Owned run identity is ambiguous; no evidence rebound"
    cluster = candidates[0]
    for source, target in [
        ("result.json", "acceptance.json"),
        ("pytest.xml", "junit.xml"),
        ("native-profile.json", "native-profile.json"),
        ("pytest.log", "pytest.log"),
    ]:
        shutil.copy2(cluster / source, directory / target)
    value = read(receipt)
    write(
        directory / "group.json",
        dict(
            label=label,
            cluster=cluster.name,
            elapsed_seconds=round(time.time() - started, 2),
            exit_code=result.returncode,
            totals=value["test_totals"],
        ),
    )
    assert result.returncode == value["exit_code"] == 0, label + ": failed; receipts retained"
    assert value["stopped_after_tests"] and not value["database_data_retained"]
    native = read(directory / "native-profile.json")
    assert native["native_policy_gate_passed"] and not native["vendor_modules_imported"]
    sys.path.insert(0, str(BACKEND))
    from scripts.check_milestone import verify_run

    frozen = read(profile_dir(owner) / "frozen-inputs.json")
    sources = {k.removeprefix("backend/"): v for k, v in frozen["backend"].items()}
    spec = dict(
        kind="postgres",
        targets=targets,
        junit=(directory / "junit.xml").relative_to(ROOT).as_posix(),
        native=(directory / "native-profile.json").relative_to(ROOT).as_posix(),
        runner=receipt.relative_to(ROOT).as_posix(),
    )
    verify_run(ROOT, spec, sources, frozen["locks"]["backend/uv.lock"])
    runs = read(profile_dir(owner) / "runs.json")
    runs[label] = spec
    write(profile_dir(owner) / "runs.json", runs)
    if browser:
        bind_browser(label, directory)
    declare()
    print(
        label + ": passed " + str(value["test_totals"]["tests"]) + " cases; stopped/cleaned",
        flush=True,
    )


if __name__ == "__main__":
    assert BACKEND.name == "backend" and (BACKEND / "src/fea_backend").is_dir()
    declare()
    for group in GROUPS:
        run_group(*group)
    print(
        "All declared PG refresh groups passed; ordinary/frontend/final milestone checks remain separate.",
        flush=True,
    )
