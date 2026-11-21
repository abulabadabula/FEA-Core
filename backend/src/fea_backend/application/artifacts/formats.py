"""Portable bounded array format rules: no pickle, extraction, or full-array decoding."""

import math
import re
import tempfile
import zipfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import IO, Any

import numpy as np

from fea_backend.errors import BackendError

CHUNK = 1024 * 1024

NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")


def _npy(source: IO[bytes], length: int, limit: int) -> None:
    start = source.tell()
    version = np.lib.format.read_magic(source)
    if version == (1, 0):
        shape, _, dtype = np.lib.format.read_array_header_1_0(source, max_header_size=10_000)
    elif version == (2, 0):
        shape, _, dtype = np.lib.format.read_array_header_2_0(source, max_header_size=10_000)
    else:
        raise BackendError("ARTIFACT_ARRAY_INVALID", "Only NPY 1/2 floating arrays are supported")
    if (
        dtype.hasobject
        or dtype.fields is not None
        or dtype.kind != "f"
        or dtype.itemsize not in (4, 8)
        or len(shape) > 4
        or any(type(n) is not int or n < 0 for n in shape)
    ):
        raise BackendError("ARTIFACT_ARRAY_INVALID", "Unsupported dtype or array shape")
    size = math.prod(shape) * dtype.itemsize
    if size > limit or source.tell() - start + size != length:
        raise BackendError(
            "ARTIFACT_ARRAY_INVALID", "Array header/length exceeds actual bounded payload"
        )
    remaining = size
    while remaining:
        chunk = source.read(min(CHUNK, remaining))
        if (
            not chunk
            or len(chunk) % dtype.itemsize
            or not np.isfinite(np.frombuffer(chunk, dtype=dtype)).all()
        ):
            raise BackendError("ARTIFACT_ARRAY_INVALID", "Truncated or non-finite floating array")
        remaining -= len(chunk)


def validate_arrays(
    source: IO[bytes], format: str, length: int, *, max_bytes: int = 268_435_456
) -> None:
    try:
        source.seek(0, 2)
        if type(length) is not int or length < 0 or length > max_bytes or source.tell() != length:
            raise BackendError("ARTIFACT_ARRAY_INVALID", "Array container length exceeds budget")
        source.seek(0)
        if format == "npy":
            _npy(source, length, max_bytes)
        elif format == "npz":
            with zipfile.ZipFile(source) as archive:
                infos = archive.infolist()
                if (
                    not infos
                    or len(infos) > 32
                    or len({i.filename for i in infos}) != len(infos)
                    or sum(i.file_size for i in infos) > max_bytes
                ):
                    raise BackendError(
                        "ARTIFACT_ARRAY_INVALID", "Archive member/decoded-byte limit exceeded"
                    )
                for info in infos:
                    stem = info.filename[:-4] if info.filename.endswith(".npy") else ""
                    if (
                        NAME.fullmatch(stem) is None
                        or info.is_dir()
                        or info.flag_bits & 1
                        or info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
                        or info.file_size > max(1, info.compress_size) * 1000
                    ):
                        raise BackendError(
                            "ARTIFACT_ARRAY_INVALID", "Unsafe archive member or compression ratio"
                        )
                    with archive.open(info) as member:
                        _npy(member, info.file_size, max_bytes)
        else:
            raise BackendError("ARTIFACT_ARRAY_INVALID", "Unknown array format")
    except BackendError:
        raise
    except (ValueError, EOFError, OSError, zipfile.BadZipFile, OverflowError) as exc:
        raise BackendError("ARTIFACT_ARRAY_INVALID", "Invalid bounded numerical artifact") from exc


@contextmanager
def numpy_payload(
    values: Mapping[str, Any], *, compressed: bool = False, max_bytes: int = 268_435_456
) -> Iterator[IO[bytes]]:
    if not values or len(values) > 32 or any(NAME.fullmatch(k) is None for k in values):
        raise BackendError("ARTIFACT_ARRAY_INVALID", "Invalid numerical field names/count")
    size = 0
    for value in values.values():
        if (
            not isinstance(value, np.ndarray)
            or value.dtype.kind != "f"
            or value.dtype.itemsize not in (4, 8)
            or value.dtype.hasobject
            or value.ndim > 4
            or not np.isfinite(value).all()
        ):
            raise BackendError(
                "ARTIFACT_ARRAY_INVALID", "Only finite floating arrays can be encoded"
            )
        size += value.nbytes
    if size > max_bytes:
        raise BackendError("ARTIFACT_TOO_LARGE", "Numerical payload exceeds byte budget")
    # Spill after 1MiB; do not assemble a complete artifact in API memory.
    with tempfile.SpooledTemporaryFile(max_size=CHUNK, mode="w+b") as stream:
        if compressed:
            np.savez_compressed(stream, **values)
        else:
            np.savez(stream, **values)
        length = stream.tell()
        if length > max_bytes:
            raise BackendError(
                "ARTIFACT_TOO_LARGE", "Encoded numerical payload exceeds byte budget"
            )
        validate_arrays(stream, "npz", length, max_bytes=max_bytes)
        stream.seek(0)
        yield stream
