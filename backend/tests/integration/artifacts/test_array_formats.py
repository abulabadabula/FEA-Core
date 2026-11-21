import io
import zipfile

import numpy as np
import pytest

from fea_backend.application.artifacts.formats import numpy_payload, validate_arrays
from fea_backend.errors import BackendError


@pytest.mark.parametrize("dtype", ["float32", "float64", ">f8"])
def test_real_float_npy_validation(dtype):
    stream = io.BytesIO()
    np.save(stream, np.array([[1, 2], [3, 4]], dtype=dtype), allow_pickle=False)
    validate_arrays(stream, "npy", len(stream.getvalue()))


@pytest.mark.parametrize("compressed", [False, True])
def test_real_npz_roundtrip_server_generated_without_pickle(compressed):
    values = np.array([[1.0, -2.0], [0.0, 4.0]])
    with numpy_payload({"values": values}, compressed=compressed) as stream:
        with np.load(stream, allow_pickle=False) as archive:
            np.testing.assert_array_equal(archive["values"], values)


@pytest.mark.parametrize(
    "value",
    [
        np.array([object()], dtype=object),
        np.array([1 + 2j]),
        np.array([np.nan]),
        np.array([np.inf]),
        np.zeros((1, 1, 1, 1, 1)),
        np.array([1], dtype="int64"),
    ],
)
def test_unsafe_or_unverified_array_types_are_rejected(value):
    stream = io.BytesIO()
    np.save(stream, value, allow_pickle=True)
    with pytest.raises(BackendError) as error:
        validate_arrays(stream, "npy", len(stream.getvalue()))
    assert error.value.code == "ARTIFACT_ARRAY_INVALID"


def test_huge_header_is_rejected_before_allocating_or_decoding_data():
    stream = io.BytesIO()
    np.lib.format.write_array_header_1_0(
        stream, dict(descr="<f8", fortran_order=False, shape=(10**12,))
    )
    with pytest.raises(BackendError) as error:
        validate_arrays(stream, "npy", len(stream.getvalue()), max_bytes=1024)
    assert error.value.code == "ARTIFACT_ARRAY_INVALID"


@pytest.mark.parametrize("name", ["../escape.npy", "folder/array.npy", "file.pkl", "/absolute.npy"])
def test_archive_names_never_extract_paths(name):
    array = io.BytesIO()
    np.save(array, np.array([1.0]), allow_pickle=False)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(name, array.getvalue())
    with pytest.raises(BackendError) as error:
        validate_arrays(stream, "npz", len(stream.getvalue()))
    assert error.value.code == "ARTIFACT_ARRAY_INVALID"


def test_truncation_extra_data_and_decode_byte_limits_are_checked():
    stream = io.BytesIO()
    np.save(stream, np.array([1.0, 2.0]), allow_pickle=False)
    for data in (stream.getvalue()[:-1], stream.getvalue() + b"extra"):
        with pytest.raises(BackendError):
            validate_arrays(io.BytesIO(data), "npy", len(data))
    with pytest.raises(BackendError):
        validate_arrays(stream, "npy", len(stream.getvalue()), max_bytes=8)


def test_high_ratio_archive_and_too_many_members_are_rejected():
    stream = io.BytesIO()
    np.savez_compressed(stream, values=np.zeros(1_000_000))
    with pytest.raises(BackendError):
        validate_arrays(stream, "npz", len(stream.getvalue()))


def test_actual_container_length_is_not_trusted_from_caller():
    stream = io.BytesIO()
    np.save(stream, np.array([1.0]), allow_pickle=False)
    actual = len(stream.getvalue())
    for declared, limit in ((actual - 1, actual), (actual, actual - 1)):
        with pytest.raises(BackendError):
            validate_arrays(stream, "npy", declared, max_bytes=limit)
    stream = io.BytesIO()
    np.savez(stream, **{f"a{i}": np.array([1.0]) for i in range(33)})
    with pytest.raises(BackendError):
        validate_arrays(stream, "npz", len(stream.getvalue()))
