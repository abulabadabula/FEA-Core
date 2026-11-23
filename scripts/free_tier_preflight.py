"""Offline-only policy check; never calls a hosted application or provider."""

import argparse
import hashlib
import importlib.util
import json
import re
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(root: Path) -> list[str]:
    errors = []
    rules = root / "docs/FREE-TIER-OPERATIONS.zh-CN.md"
    if not rules.is_file():
        errors.append("Mandatory operating rules are missing")
    if (root / ".github/workflows").is_dir() and any(
        (root / ".github/workflows").iterdir()
    ):
        errors.append("GitHub Actions workflows are forbidden")
    for folder in ("backend", "frontend"):
        config = json.loads((root / folder / "vercel.json").read_text(encoding="utf-8"))
        if config.get("git", {}).get("deploymentEnabled") is not False:
            errors.append(folder + ": Git deployments must remain disabled")
        for command in (
            config.get("buildCommand", ""),
            config.get("installCommand", ""),
        ):
            if re.search(
                r"\b(pytest|unittest|playwright|vitest|jest|locust|k6|newman)\b|npm\s+(run\s+)?test",
                command,
            ):
                errors.append(folder + ": hosted test commands are forbidden")
        for entrypoint, function in config.get("functions", {}).items():
            maximum = (
                120 if folder == "backend" and entrypoint == "queues/native.py" else 30
            )
            if (
                function.get("maxDuration", 30) > maximum
                or function.get("memory", 2048) > 2048
            ):
                errors.append(
                    folder + ": function allocation exceeds the reviewed free profile"
                )
        if config.get("crons") or config.get("services"):
            errors.append(folder + ": unexpected hosted scheduling/services")
    project = (root / "backend/pyproject.toml").read_text(encoding="utf-8")
    subscribers = (
        tomllib.loads(project).get("tool", {}).get("vercel", {}).get("subscribers", [])
    )
    if subscribers != [{"entrypoint": "queues.native"}]:
        errors.append(
            "Only the reviewed free static private subscriber is permitted"
        )
    policy = (root / "backend/src/fea_backend/workers/cloud/policy.py").read_text(
        encoding="utf-8"
    )
    if "native-static-free-v2" not in policy or "cloud_compute_profile" not in policy:
        errors.append("Fixed free-compute admission policy is missing")
    if "raise BackendError" not in (
        root / "backend/src/fea_backend/workers/cloud/policy.py"
    ).read_text(encoding="utf-8"):
        errors.append("Cloud execution lock is missing")
    try:
        source = root / "backend/src/fea_backend"
        receipt = json.loads(
            (source / "solvers/native/cloud_receipt.json").read_text(encoding="utf-8")
        )
        hashes = {
            p.relative_to(source).as_posix(): "sha256:"
            + hashlib.sha256(p.read_text(encoding="utf-8").encode()).hexdigest()
            for p in sorted(source.rglob("*.py"))
            if "_migrations" not in p.relative_to(source).parts
        }
        if (
            receipt.get("generated_locally") is not True
            or receipt.get("source_hashes") != hashes
        ):
            errors.append(
                "Local cloud qualification is stale: regenerate it locally before release"
            )
    except (OSError, ValueError, TypeError):
        errors.append("Fixed local cloud qualification is missing or invalid")
    try:
        alignment = root / "backend/runtime/align_release.py"
        spec = importlib.util.spec_from_file_location("fea_artifact_review", alignment)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.approved_sources(
            root / "backend"
        )  # Read-only artifact checks, no imports/numerics.
        backend_config = json.loads((root / "backend/vercel.json").read_text(encoding="utf-8"))
        for entrypoint in ("main.py", "queues/native.py"):
            if backend_config["functions"][entrypoint].get("includeFiles") != (
                "runtime/{release.json,fea_backend-0.1.0-py3-none-any.whl}"
            ):
                errors.append("Fixed runtime wheel must be bundled with API and queue functions")
        command = json.loads(
            (root / "backend/vercel.json").read_text(encoding="utf-8")
        )["installCommand"]
        if not command.startswith("python runtime/align_release.py && uv sync"):
            errors.append(
                "API must install exactly the approved snapshot package bytes"
            )
    except (OSError, ValueError, KeyError, RuntimeError):
        errors.append("Approved runtime artifact is missing, stale or inconsistent")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--operation", required=True, choices=("push", "deploy", "server-config")
    )
    parser.add_argument("--platform-reviewed", action="store_true")
    parser.add_argument("--deployment-authorized", action="store_true")
    args = parser.parse_args()
    errors = check(ROOT)
    if args.operation != "push" and not args.platform_reviewed:
        errors.append(
            "Review free plans, disabled automation and shared quotas in the administration UI first"
        )
    if args.operation == "deploy" and not args.deployment_authorized:
        errors.append("Deployment requires explicit user authorization")
    if errors:
        for error in errors:
            print("BLOCKED:", error)
        return 1
    rules = ROOT / "docs/FREE-TIER-OPERATIONS.zh-CN.md"
    receipt = {
        "time_utc": datetime.now(UTC).isoformat(),
        "operation": args.operation,
        "rules_sha256": hashlib.sha256(rules.read_bytes()).hexdigest(),
        "commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "platform_reviewed": args.platform_reviewed,
        "local_checks_passed": True,
    }
    directory = ROOT / ".operations"
    directory.mkdir(exist_ok=True)
    (directory / (args.operation + ".json")).write_text(
        json.dumps(receipt, indent=2), encoding="utf-8"
    )
    print("Policy reviewed:", rules)
    print(
        "PASS: local automation/build checks and cloud lock; review the diff for paid operations."
    )
    print("PASS: automatic deployments disabled. Push does not authorize deployment.")
    print(
        "Reminder: check actual shared platform Usage; this offline check is not a billing audit."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
