"""Real Windows-isolated format conversion and CLI/file lifecycle; no new solve."""

import csv
import hashlib
import json
import subprocess
import sys
import threading

import pytest

from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.workers.runner.spectrum_export import convert_spectrum_csv
from tests.contracts.test_spectrum_csv_writer import FIXTURE

pytestmark = pytest.mark.windows_process


def test_real_isolated_csv_and_exclusive_destination(tmp_path):
    target = tmp_path / "spectrum.csv"
    receipt, measurement = convert_spectrum_csv(FIXTURE, target)
    assert receipt.rows == 54 and receipt.byte_length == target.stat().st_size
    assert receipt.source_exchange_checksum == digest(FIXTURE.read_bytes())
    assert receipt.checksum == "sha256:" + hashlib.sha256(target.read_bytes()).hexdigest()
    assert measurement.isolation == "windows-job-object/1" and measurement.pid > 0
    assert measurement.exit_code == 0 and measurement.error_code is None
    assert measurement.peak_memory_bytes <= 256 * 1048576
    original = target.read_bytes()
    with pytest.raises(BackendError) as error:
        convert_spectrum_csv(FIXTURE, target)
    assert error.value.code == "EXPORT_DESTINATION_EXISTS" and target.read_bytes() == original
    assert not list(tmp_path.glob(".fea-spectrum-csv-*"))


def test_tampered_exchange_cannot_create_csv(tmp_path):
    bad = json.loads(FIXTURE.read_bytes())
    bad["receipt"]["raw"]["result"]["peaks"][0] += 1
    source = tmp_path / "tampered.json"
    source.write_text(json.dumps(bad), encoding="utf-8")
    target = tmp_path / "refused.csv"
    with pytest.raises(BackendError) as error:
        convert_spectrum_csv(source, target)
    assert error.value.code == "EXPORT_INPUT_INVALID"
    assert not target.exists() and not list(tmp_path.glob(".fea-spectrum-csv-*"))


def test_cancelled_conversion_has_no_final_output(tmp_path):
    target = tmp_path / "cancelled.csv"
    with pytest.raises(BackendError) as error:
        convert_spectrum_csv(FIXTURE, target, cancel=lambda: True)
    assert error.value.code == "CANCELLED" and not target.exists()
    signal = threading.Event()
    timer = threading.Timer(0.2, signal.set)
    timer.start()
    try:
        with pytest.raises(BackendError) as error:
            convert_spectrum_csv(FIXTURE, target, cancel=signal.is_set)
        assert error.value.code == "CANCELLED" and not target.exists()
    finally:
        timer.join()
    assert not list(tmp_path.glob(".fea-spectrum-csv-*"))


def test_actual_cli_csv(tmp_path):
    target = tmp_path / "cli.csv"
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "fea_backend.cli",
            "spectrum-csv",
            str(FIXTURE),
            "--output",
            str(target),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    receipt = json.loads(result.stdout)
    assert receipt["status"] == "converted" and receipt["receipt"]["rows"] == 54
    with target.open(newline="", encoding="utf-8") as data:
        rows = list(csv.DictReader(data))
    fy = next(
        row
        for row in rows
        if row["record_type"] == "peak"
        and json.loads(row["field"]) == "support_resultant"
        and json.loads(row["component"]) == "FY"
    )
    assert json.loads(fy["peak"]) == pytest.approx(2000, rel=1e-10)
