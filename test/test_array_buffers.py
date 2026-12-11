"""Exercise the buffer flags that memoryview and NumPy do not request directly."""

import ctypes
import struct
import sys
import tracemalloc
from contextlib import contextmanager

import pytest

from pyglm import glm


# Public PyBUF_* flags from CPython's buffer API.
WRITABLE = 0x0001
FORMAT = 0x0004
ND = 0x0008
STRIDES = 0x0010 | ND
C_CONTIGUOUS = 0x0020 | STRIDES
F_CONTIGUOUS = 0x0040 | STRIDES
ANY_CONTIGUOUS = 0x0080 | STRIDES


class PyBuffer(ctypes.Structure):
    _fields_ = [
        ("buf", ctypes.c_void_p),
        ("obj", ctypes.c_void_p),
        ("len", ctypes.c_ssize_t),
        ("itemsize", ctypes.c_ssize_t),
        ("readonly", ctypes.c_int),
        ("ndim", ctypes.c_int),
        ("format", ctypes.c_char_p),
        ("shape", ctypes.POINTER(ctypes.c_ssize_t)),
        ("strides", ctypes.POINTER(ctypes.c_ssize_t)),
        ("suboffsets", ctypes.POINTER(ctypes.c_ssize_t)),
        ("internal", ctypes.c_void_p),
    ]


@pytest.fixture(scope="module")
def request_buffer():
    buffer_pointer = ctypes.POINTER(PyBuffer)
    try:
        get_buffer = ctypes.PYFUNCTYPE(ctypes.c_int, ctypes.py_object, buffer_pointer, ctypes.c_int)(
            ("PyObject_GetBuffer", ctypes.pythonapi)
        )
        release_buffer = ctypes.PYFUNCTYPE(None, buffer_pointer)(
            ("PyBuffer_Release", ctypes.pythonapi)
        )
    except (AttributeError, OSError):
        if sys.platform == "emscripten":
            pytest.skip("This Pyodide build does not expose the buffer C API to ctypes")
        raise

    @contextmanager
    def request(exporter, flags):
        view = PyBuffer()
        assert get_buffer(exporter, ctypes.byref(view), flags) == 0
        try:
            yield view
        finally:
            release_buffer(ctypes.byref(view))

    return request


@pytest.fixture
def matrices():
    # Distinct extents expose swapped axes and incorrect stride multipliers.
    return glm.array(*(glm.mat2x3(*range(start, start + 6)) for start in range(1, 25, 6)))


def test_matrix_contiguous_copies_have_independent_layout_and_lifetime(request_buffer, matrices):
    c_order = (
        1, 4, 2, 5, 3, 6, 7, 10, 8, 11, 9, 12,
        13, 16, 14, 17, 15, 18, 19, 22, 20, 23, 21, 24,
    )
    f_order = (
        1, 7, 13, 19, 2, 8, 14, 20, 3, 9, 15, 21,
        4, 10, 16, 22, 5, 11, 17, 23, 6, 12, 18, 24,
    )
    expected_c = struct.pack("=24f", *c_order)
    expected_f = struct.pack("=24f", *f_order)
    with request_buffer(matrices, F_CONTIGUOUS | FORMAT) as fortran:
        assert fortran.shape[:3] == [4, 3, 2]
        assert fortran.strides[:3] == [4, 16, 48]
        assert fortran.format == b"f"
        assert fortran.len == len(expected_f)
        assert fortran.readonly
        assert fortran.buf != matrices.address
        assert ctypes.string_at(fortran.buf, fortran.len) == expected_f

        with request_buffer(matrices, C_CONTIGUOUS | FORMAT) as row_major:
            assert row_major.shape[:3] == [4, 3, 2]
            assert row_major.strides[:3] == [24, 8, 4]
            assert row_major.format == b"f"
            assert row_major.len == len(expected_c)
            assert row_major.readonly
            assert row_major.buf not in (matrices.address, fortran.buf)
            matrices[0] = glm.mat2x3(99)
            assert ctypes.string_at(row_major.buf, row_major.len) == expected_c

        assert ctypes.string_at(fortran.buf, fortran.len) == expected_f

    assert matrices[0] == glm.mat2x3(99)
    with request_buffer(matrices, C_CONTIGUOUS) as reacquired:
        assert ctypes.string_at(reacquired.buf, 4) == struct.pack("=f", 99)


@pytest.mark.parametrize("flags", [ND, ANY_CONTIGUOUS], ids=["implicit-c-order", "any-contiguous"])
def test_matrix_accepts_contiguous_requests_without_an_explicit_order(request_buffer, matrices, flags):
    with request_buffer(matrices, flags) as view:
        assert view.readonly
        assert view.buf != matrices.address
        assert view.shape[:3] == [4, 3, 2]
        if flags == ND:
            assert not view.strides
        else:
            assert view.strides[:3] == [24, 8, 4]
        assert ctypes.string_at(view.buf, 24) == struct.pack("=6f", 1, 4, 2, 5, 3, 6)


def test_simple_matrix_export_exposes_flat_native_bytes(request_buffer, matrices):
    with request_buffer(matrices, WRITABLE) as view:
        assert view.buf == matrices.address
        assert not view.readonly
        assert view.ndim == 1
        assert not view.shape
        assert not view.strides
        assert not view.format
        assert ctypes.string_at(view.buf, view.len) == matrices.to_bytes()


@pytest.mark.parametrize("readonly", [False, True])
def test_strided_matrix_buffer_borrows_storage_after_contiguous_view_release(request_buffer, matrices, readonly):
    source = glm.array.as_reference(memoryview(matrices).toreadonly()) if readonly else matrices
    flags = STRIDES | FORMAT
    if readonly:
        with pytest.raises(BufferError):
            with request_buffer(source, flags | WRITABLE):
                pytest.fail("A read-only array cannot export a writable view")
    else:
        flags |= WRITABLE

    with request_buffer(source, flags) as borrowed:
        assert borrowed.buf == matrices.address
        assert bool(borrowed.readonly) is readonly
        assert borrowed.shape[:3] == [4, 3, 2]
        assert borrowed.strides[:3] == [24, 4, 12]
        with request_buffer(source, C_CONTIGUOUS) as copied:
            assert copied.buf != borrowed.buf
            assert copied.readonly

        matrices[0] = glm.mat2x3(17)
        assert ctypes.string_at(borrowed.buf, 24) == struct.pack("=6f", 17, 0, 0, 0, 17, 0)
    assert source[0] == glm.mat2x3(17)


@pytest.mark.parametrize("flags", [C_CONTIGUOUS, F_CONTIGUOUS, ANY_CONTIGUOUS, ND])
def test_multi_matrix_buffer_rejects_writable_contiguous_copies(request_buffer, matrices, flags):
    with pytest.raises(BufferError):
        with request_buffer(matrices, flags | WRITABLE):
            pytest.fail("A writable buffer must share the original storage")


@pytest.mark.parametrize("make_value, width", [(glm.vec2, 2), (glm.quat, 4)])
def test_vector_and_quaternion_arrays_export_correct_fortran_copies(request_buffer, make_value, width):
    values = tuple(tuple(range(i, i + width)) for i in range(1, 3 * width + 1, width))
    source = glm.array(*(make_value(*row) for row in values))
    expected = struct.pack(f"={3 * width}f", *(x for col in zip(*values) for x in col))

    with pytest.raises(BufferError):
        with request_buffer(source, F_CONTIGUOUS | WRITABLE):
            pytest.fail("A writable buffer must share the original storage")

    with request_buffer(source, F_CONTIGUOUS | FORMAT) as view:
        assert view.buf != source.address
        assert view.readonly
        assert view.format == b"f"
        assert view.shape[:2] == [3, width]
        assert view.strides[:2] == [4, 12]
        assert view.len == len(expected)
        assert ctypes.string_at(view.buf, view.len) == expected

        with request_buffer(source, C_CONTIGUOUS | WRITABLE) as borrowed:
            assert borrowed.buf == source.address
            assert not borrowed.readonly
            assert borrowed.shape[:2] == [3, width]
            assert borrowed.strides[:2] == [4 * width, 4]

        source[0] = make_value(*([99] * width))
        assert ctypes.string_at(view.buf, view.len) == expected
    assert source[0] == make_value(*([99] * width))


@pytest.mark.parametrize(
    "values, expected_shape",
    [
        pytest.param((glm.vec1(1), glm.vec1(2), glm.vec1(3)), [3, 1], id="vec1"),
        pytest.param((glm.vec3(1, 2, 3),), [1, 3], id="single-vector"),
        pytest.param((glm.quat(1, 2, 3, 4),), [1, 4], id="single-quaternion"),
        pytest.param((glm.mat2x3(1, 2, 3, 4, 5, 6),), [1, 3, 2], id="single-matrix"),
    ],
)
def test_native_fortran_contiguous_arrays_can_export_writable_views(request_buffer, values, expected_shape):
    source = glm.array(*values)
    expected = source.to_bytes()
    with request_buffer(source, F_CONTIGUOUS | WRITABLE) as borrowed:
        assert borrowed.buf == source.address
        assert not borrowed.readonly
        assert borrowed.ndim == len(expected_shape)
        assert borrowed.shape[:borrowed.ndim] == expected_shape
        assert ctypes.string_at(borrowed.buf, borrowed.len) == expected
    assert source.to_bytes() == expected


@pytest.mark.parametrize("flags", [C_CONTIGUOUS, F_CONTIGUOUS])
def test_empty_matrix_arrays_are_contiguous_in_both_orders(request_buffer, flags):
    source = glm.array.zeros(0, glm.mat2x3)
    with request_buffer(source, flags | WRITABLE) as view:
        assert view.len == 0
        assert view.buf == source.address
        assert view.shape[:3] == [0, 3, 2]
        assert not view.readonly


def test_repeated_contiguous_exports_release_temporary_storage(request_buffer):
    matrix = glm.mat2x3(1, 2, 3, 4, 5, 6)
    source = glm.array(matrix).repeat(256)
    if tracemalloc.is_tracing():
        pytest.skip("This test measures allocations with a fresh tracemalloc session")
    tracemalloc.start()
    try:
        before = tracemalloc.get_traced_memory()[0]
        for _ in range(32):
            for flag in (C_CONTIGUOUS, F_CONTIGUOUS):
                with request_buffer(source, flag) as view:
                    assert view.buf != source.address
        after = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()

    # Each leaked copy would retain the full array. Allow small ctypes/pytest allocations.
    assert after - before < source.nbytes
