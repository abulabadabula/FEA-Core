"""Run real integration tests in a new loopback-only PostgreSQL cluster, then stop it.

No system service, existing database or global account is used. Runtime is supplied by
--pg-bin / FEA_PG_BIN or the workspace's ignored portable installation.
"""

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree

import psycopg
from psycopg import sql
from sqlalchemy import URL

ROOT = Path(__file__).resolve().parents[1]


def discard_successful_database(run_dir: Path, data: Path, evidence: dict, *, keep: bool) -> str:
    """Only remove this runner's fresh, stopped, successful cluster; preserve all receipts."""
    if keep:
        return "kept_by_request"
    totals = evidence.get("test_totals", {})
    if (
        evidence.get("exit_code") != 0
        or evidence.get("timed_out") is not False
        or evidence.get("stopped_after_tests") is not True
        or not isinstance(totals, dict)
        or totals.get("tests", 0) <= 0
        or any(totals.get(key) != 0 for key in ("failures", "errors", "skipped"))
    ):
        return "retained_failed_or_incomplete"
    try:
        base = ROOT.resolve() / ".pg-test"
        resolved_run, resolved_data = run_dir.resolve(), data.resolve()
        if (
            base.is_symlink()
            or base.is_junction()
            or base.resolve() != base
            or run_dir.is_symlink()
            or run_dir.is_junction()
            or data.is_symlink()
            or data.is_junction()
            or resolved_run.parent != base
            or re.fullmatch(r"run-[0-9a-f]{32}", resolved_run.name) is None
            or resolved_data != resolved_run / "data"
            or (data / "postmaster.pid").exists()
            or not (data / "PG_VERSION").is_file()
            or not (data / "global/pg_control").is_file()
        ):
            return "retained_unsafe_path_or_live_cluster"
        # Refuse nested directory links before any recursive deletion on Windows.
        for parent, directories, _files in os.walk(data, followlinks=False):
            if any(
                (Path(parent) / name).is_symlink() or (Path(parent) / name).is_junction()
                for name in directories
            ):
                return "retained_unsafe_path_or_live_cluster"
        shutil.rmtree(resolved_data)
        return "removed_after_success"
    except OSError:
        return "retained_cleanup_error"


def resolve_test_targets(values: list[str]) -> tuple[list[str], list[str]]:
    """Allow exact pytest nodes while keeping filesystem selection inside the DB suite."""
    targets, labels = [], []
    for value in values:
        file, separator, node = value.partition("::")
        path = (ROOT / file).resolve()
        if not path.is_relative_to((ROOT / "tests/integration/db").resolve()) or not path.exists():
            raise ValueError("Every test path must exist within tests/integration/db")
        if separator and (
            not path.is_file()
            or not node
            or any(
                not re.fullmatch(r"[A-Za-z_]\w*(?:\[[^\]\r\n]{1,160}\])?", part)
                for part in node.split("::")
            )
        ):
            raise ValueError("Expected a test file followed by valid pytest node names")
        suffix = "::" + node if separator else ""
        targets.append(str(path) + suffix)
        labels.append(path.relative_to(ROOT).as_posix() + suffix)
    return targets, labels


def run() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--pg-bin", type=Path, default=None)
    parser.add_argument(
        "--test-path",
        action="append",
        help="Repeat to select affected DB modules; defaults to the complete DB suite",
    )
    parser.add_argument("--timeout-seconds", type=int, default=900)
    parser.add_argument("--run-browser", action="store_true")
    parser.add_argument(
        "--no-periodic-traceback",
        action="store_true",
        help="Omit periodic Python frame snapshots; fatal handler/deadline remain enabled",
    )
    parser.add_argument(
        "--keep-database",
        action="store_true",
        help="Retain this run's database files even after success (failures are always retained)",
    )
    args = parser.parse_args()
    if not 30 <= args.timeout_seconds <= 1800:
        parser.error("Test timeout must be between 30 and 1800 seconds")
    try:
        test_targets, test_labels = resolve_test_targets(args.test_path or ["tests/integration/db"])
    except ValueError as exc:
        parser.error(str(exc))
    configured = args.pg_bin or os.environ.get("FEA_PG_BIN")
    binary_dir = Path(configured) if configured else ROOT / ".tools/postgresql/pgsql/bin"
    suffix = ".exe" if os.name == "nt" else ""

    def program(name: str) -> str:
        candidate = binary_dir / (name + suffix)
        found = str(candidate) if candidate.is_file() else shutil.which(name)
        if found is None:
            parser.error("PostgreSQL runtime missing. Supply --pg-bin or FEA_PG_BIN")
        return found

    initdb, pg_ctl = program("initdb"), program("pg_ctl")
    run_dir = (ROOT / ".pg-test" / ("run-" + uuid4().hex)).resolve()
    if not run_dir.is_relative_to((ROOT / ".pg-test").resolve()):
        raise RuntimeError("Test directory escaped workspace")
    run_dir.mkdir(parents=True)
    data = run_dir / "data"
    password = secrets.token_urlsafe(32)
    password_file = run_dir / "password.tmp"
    password_file.write_text(password, encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    startup_output = run_dir / "startup.log"
    try:
        with startup_output.open("ab") as stream:
            subprocess.run(
                [
                    initdb,
                    "-D",
                    str(data),
                    "--username=fea_test_admin",
                    "--pwfile=" + str(password_file),
                    "--auth-host=scram-sha-256",
                    "--auth-local=scram-sha-256",
                    "--encoding=UTF8",
                    "--locale=C",
                ],
                check=True,
                timeout=60,
                creationflags=flags,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        password_file.unlink()
        with startup_output.open("ab") as stream:
            subprocess.run(
                [
                    pg_ctl,
                    "-D",
                    str(data),
                    "-l",
                    str(run_dir / "server.log"),
                    "-w",
                    "-t",
                    "30",
                    "start",
                    "-o",
                    f"-h 127.0.0.1 -p {port} -c max_connections=30 -c shared_buffers=32MB",
                ],
                check=True,
                timeout=40,
                creationflags=flags,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
        database = "fea_test_" + uuid4().hex
        base_url = URL.create(
            "postgresql",
            username="fea_test_admin",
            password=password,
            host="127.0.0.1",
            port=port,
            database="postgres",
        )
        with psycopg.connect(
            base_url.render_as_string(hide_password=False), autocommit=True
        ) as conn:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
        env = {
            **os.environ,
            "FEA_TEST_ADMIN_URL": base_url.set(database=database).render_as_string(
                hide_password=False
            ),
        }
        print(
            f"Real disposable PostgreSQL test database: {database}; loopback port {port}",
            flush=True,
        )
        report = run_dir / "pytest.xml"
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "pytest",
                "--native-only",
                "--native-report=" + str(run_dir / "native-profile.json"),
                "-v",
                "-o",
                "faulthandler_timeout=0",
                "-p",
                "scripts.pytest_diagnostics",
                "--safe-traceback-seconds=" + ("0" if args.no_periodic_traceback else "30"),
                "--run-postgres",
                *(["--run-browser"] if args.run_browser else []),
                *test_targets,
                "--junitxml=" + str(report),
            ],
            cwd=ROOT,
            env=env,
            creationflags=flags,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        progress = run_dir / "pytest.log"

        def drain_output():
            assert process.stdout is not None
            with progress.open("w", encoding="utf-8") as stream:
                for line in process.stdout:
                    sanitized = re.sub(
                        r"postgresql(?:\+psycopg)?://[^\s\'\"]+",
                        "<database URL redacted>",
                        line,
                    ).replace(password, "<password redacted>")
                    sanitized = re.sub(
                        r"Bearer\s+[A-Za-z0-9._~+-]+", "Bearer <redacted>", sanitized
                    )
                    stream.write(sanitized)
                    stream.flush()

        reader = threading.Thread(target=drain_output, daemon=True)
        reader.start()
        timed_out = False
        try:
            exit_code = process.wait(timeout=args.timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            process.kill()
            process.wait(timeout=30)
            exit_code = 124
        finally:
            reader.join(timeout=30)
        if reader.is_alive():
            raise RuntimeError("Test output reader did not stop")
        output = progress.read_text(encoding="utf-8")
        print("\n".join(output.splitlines()[-60:]), flush=True)
        if timed_out:
            print(f"Test deadline exceeded; sanitized progress retained in {progress}", flush=True)
        totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
        if report.exists():
            for suite in ElementTree.parse(report).iter("testsuite"):
                for key in totals:
                    totals[key] += int(suite.attrib.get(key, 0))
        if totals["tests"] == 0 and exit_code == 0:
            raise RuntimeError("No PostgreSQL integration cases were executed")
        (run_dir / "result.json").write_text(
            json.dumps(
                {
                    "exit_code": exit_code,
                    "timed_out": timed_out,
                    "test_timeout_seconds": args.timeout_seconds,
                    "periodic_traceback_seconds": 0 if args.no_periodic_traceback else 30,
                    "periodic_traceback_mode": "disabled"
                    if args.no_periodic_traceback
                    else "python-gil-frames",
                    "database": database,
                    "runtime": subprocess.check_output(
                        [program("postgres"), "--version"], text=True
                    ).strip(),
                    "stopped_after_tests": False,
                    "test_totals": totals,
                    "selected_test_paths": test_labels,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return exit_code
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, psycopg.Error):
        # Captured process output can contain connection details; do not echo it.
        print(f"Test runtime failed; diagnostic logs are in {run_dir}", file=sys.stderr)
        return 2
    finally:
        if (data / "postmaster.pid").exists():
            with startup_output.open("ab") as stream:
                subprocess.run(
                    [pg_ctl, "-D", str(data), "-w", "-t", "30", "stop", "-m", "fast"],
                    check=True,
                    timeout=40,
                    creationflags=flags,
                    stdout=stream,
                    stderr=subprocess.STDOUT,
                )
            print("Disposable PostgreSQL stopped.", flush=True)
            evidence_file = run_dir / "result.json"
            if evidence_file.exists():
                evidence = json.loads(evidence_file.read_text(encoding="utf-8"))
                evidence["stopped_after_tests"] = True
                evidence_file.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        if password_file.exists():
            password_file.unlink()
        evidence_file = run_dir / "result.json"
        if evidence_file.exists():
            evidence = json.loads(evidence_file.read_text(encoding="utf-8"))
            outcome = discard_successful_database(run_dir, data, evidence, keep=args.keep_database)
            evidence["database_data_cleanup"] = outcome
            evidence["database_data_retained"] = data.exists()
            evidence_file.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            print(f"Test database data: {outcome}; receipts and logs retained.", flush=True)


def main() -> int:
    if os.name != "nt":
        return run()
    # Keep only this test runner awake while wall/DB-clock deadlines are measured.
    # This thread-scoped request is released on exit; it changes no power policy
    # and does not prevent an explicit user/lid sleep.
    import ctypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    state = kernel.SetThreadExecutionState
    state.argtypes, state.restype = [ctypes.c_uint], ctypes.c_uint
    if not state(0x80000001):  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        print("Unable to request an awake test environment", file=sys.stderr)
        return 2
    try:
        return run()
    finally:
        state(0x80000000)  # ES_CONTINUOUS: release this thread's idle-sleep request.


if __name__ == "__main__":
    raise SystemExit(main())
