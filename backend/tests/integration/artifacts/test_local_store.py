"""Actual local filesystem contracts; no in-memory byte-store implementation."""

import hashlib
import io
import os
import subprocess
import sys
import threading
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.local import CHUNK, LocalArtifactStore


def key():
    return "/".join(uuid4().hex for _ in range(4)) + ".bin"


def test_actual_immutable_file_hash_and_ranges(tmp_path):
    store = LocalArtifactStore(tmp_path / "private")
    name = key()
    payload = b"0123456789" * 100
    stored = store.put_new(name, io.BytesIO(payload))
    assert stored.checksum == "sha256:" + hashlib.sha256(payload).hexdigest()
    assert store.head(name) == stored
    with store.open_range(name, offset=17, length=23, expected=stored) as chunks:
        assert b"".join(chunks) == payload[17:40]
    with pytest.raises(BackendError) as error:
        store.put_new(name, io.BytesIO(b"overwrite"))
    assert error.value.code == "ARTIFACT_ALREADY_EXISTS"
    with store.open_range(name, expected=stored) as chunks:
        assert b"".join(chunks) == payload
    store.delete(name)
    store.delete(name)
    with pytest.raises(BackendError) as error:
        store.head(name)
    assert error.value.code == "RESOURCE_NOT_FOUND"


@pytest.mark.parametrize(
    "invalid",
    [
        "../secret",
        "/absolute",
        "C:\\Windows\\file",
        "a/../../file",
        "0" * 32 + "/../a.bin",
        "https://example.test/object",
        "%2e%2e/file",
        "a\\b.bin",
    ],
)
def test_private_key_rejects_traversal_urls_and_platform_aliases(tmp_path, invalid):
    store = LocalArtifactStore(tmp_path / "private")
    with pytest.raises(BackendError) as error:
        store.put_new(invalid, io.BytesIO(b"bad"))
    assert error.value.code == "ARTIFACT_KEY_INVALID"


@pytest.mark.parametrize("offset,length", [(-1, None), (True, 1), (0, -1), (1001, 1), (1000, 1)])
def test_invalid_ranges_are_rejected(tmp_path, offset, length):
    store = LocalArtifactStore(tmp_path / "private")
    name = key()
    expected = store.put_new(name, io.BytesIO(b"x" * 1000))
    with pytest.raises(BackendError) as error:
        with store.open_range(name, offset=offset, length=length, expected=expected):
            raise AssertionError("invalid range opened")
    assert error.value.code == "ARTIFACT_RANGE_INVALID"


def test_damage_is_detected_before_range_bytes_are_exposed(tmp_path):
    store = LocalArtifactStore(tmp_path / "private")
    name = key()
    expected = store.put_new(name, io.BytesIO(b"correct"))
    (store.root / name).write_bytes(b"corrupt")
    with pytest.raises(BackendError) as error:
        with store.open_range(name, expected=expected):
            raise AssertionError("corrupt bytes exposed")
    assert error.value.code == "ARTIFACT_CORRUPT"


def test_interrupted_and_oversized_uploads_have_no_formal_file(tmp_path):
    store = LocalArtifactStore(tmp_path / "private", max_bytes=1024)
    name = key()
    with pytest.raises(BackendError):
        store.put_new(name, io.BytesIO(b"x" * 1025))
    assert not (store.root / name).exists()
    assert not list(store.root.rglob(".upload-*"))

    class Interrupted(io.BytesIO):
        def read(self, n=-1):
            if self.tell():
                raise OSError("TEST ONLY interrupted upload private path")
            return super().read(10)

    with pytest.raises(BackendError) as error:
        store.put_new(name, Interrupted(b"x" * 100))
    assert error.value.code == "ARTIFACT_STORAGE_FAILURE"
    assert not (store.root / name).exists()


def test_process_death_before_atomic_link_leaves_no_formal_object(tmp_path):
    root = tmp_path / "private"
    name = key()
    code = """
import sys
from pathlib import Path
from fea_backend.infrastructure.artifacts.local import LocalArtifactStore
class Source:
    count=0
    def read(self,n):
        self.count+=1
        if self.count==1: return b'x'*n
        print('ready',flush=True)
        sys.stdin.buffer.read(1)
        return b''
LocalArtifactStore(Path(sys.argv[1])).put_new(sys.argv[2],Source())
"""
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(root), name],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        assert process.stdout.readline().strip() == b"ready"
        process.kill()
        process.wait(timeout=10)
        assert not (root / name).exists()
        assert list(root.rglob(".upload-*"))
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)


def test_same_key_race_has_exactly_one_winner(tmp_path):
    store = LocalArtifactStore(tmp_path / "private")
    name = key()
    barrier = threading.Barrier(2)

    class Simultaneous(io.BytesIO):
        def read(self, n=-1):
            if not self.tell():
                barrier.wait(timeout=10)
            return super().read(n)

    def write(value):
        try:
            store.put_new(name, Simultaneous(value))
            return "created"
        except BackendError as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(write, value) for value in (b"first", b"second")]
    # Collect every exception so a barrier failure cannot hide the peer's actual IO error.
    errors = [repr(f.exception()) for f in futures if f.exception() is not None]
    assert not errors, {
        "exceptions": errors,
        "peer_outcomes": [f.result() if f.exception() is None else None for f in futures],
    }
    states = [f.result() for f in futures]
    assert sorted(states) == ["ARTIFACT_ALREADY_EXISTS", "created"]
    with store.open_range(name) as chunks:
        assert b"".join(chunks) in {b"first", b"second"}


def test_large_stream_uses_bounded_memory_and_bounded_reads(tmp_path):
    class Generated:
        remaining = 32 * CHUNK

        def read(self, n):
            assert n <= CHUNK
            count = min(self.remaining, n)
            self.remaining -= count
            return b"x" * count

    store = LocalArtifactStore(tmp_path / "private")
    name = key()
    tracemalloc.start()
    try:
        expected = store.put_new(name, Generated())
        with store.open_range(
            name, offset=CHUNK + 3, length=CHUNK + 7, expected=expected
        ) as chunks:
            result = b"".join(chunks)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(result) == CHUNK + 7 and expected.byte_length == 32 * CHUNK
    assert peak < 8 * CHUNK


def test_symlink_or_windows_junction_cannot_escape_private_root(tmp_path):
    store = LocalArtifactStore(tmp_path / "private")
    name = key()
    outside = tmp_path / "outside"
    outside.mkdir()
    link = store.root / name.split("/")[0]
    if os.name == "nt":

        def quote(path):
            return "'" + str(path).replace("'", "''") + "'"

        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "New-Item -ItemType Junction -Path "
                + quote(link)
                + " -Target "
                + quote(outside)
                + " | Out-Null",
            ],
            check=True,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        with pytest.raises(BackendError) as error:
            store.put_new(name, io.BytesIO(b"no escape"))
        assert error.value.code == "ARTIFACT_PATH_UNSAFE"
        assert list(outside.iterdir()) == []
    finally:
        link.rmdir() if os.name == "nt" else link.unlink()
