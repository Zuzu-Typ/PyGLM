"""Check buffer layouts, storage ownership, and lifetime for PyGLM values."""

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


@pytest.mark.parametrize(
    "make_value, code, values, component, replacement",
    [
        pytest.param(glm.vec3, "f", (1.25, -2, 3.5), 1, 7.5, id="vec3"),
        pytest.param(glm.dvec3, "d", (1.0000000001, -2, 3.5), 1, 7.5, id="dvec3"),
        pytest.param(glm.i16vec3, "h", (-32768, 0, 32767), 1, 17, id="i16vec3"),
        pytest.param(glm.u64vec3, "Q", (0, 2**53 + 1, 2**64 - 1), 1, 7, id="u64vec3"),
        pytest.param(glm.bvec3, "?", (True, False, True), 1, True, id="bvec3"),
        pytest.param(glm.quat, "f", (1.25, -2, 3.5, 4), 0, 7.5, id="quat"),
        pytest.param(glm.dquat, "d", (1.0000000001, -2, 3.5, 4), 0, 7.5, id="dquat"),
    ],
)
def test_regular_vector_and_quaternion_buffers_share_writable_storage(
    request_buffer, make_value, code, values, component, replacement
):
    value = make_value(*values)
    expected = struct.pack(f"={len(values)}{code}", *values)
    itemsize = struct.calcsize(f"={code}")
    with request_buffer(value, C_CONTIGUOUS | FORMAT | WRITABLE) as c_view:
        assert c_view.ndim == 1
        assert c_view.shape[:1] == [len(values)]
        assert c_view.strides[:1] == [itemsize]
        assert c_view.itemsize == itemsize
        assert c_view.format == code.encode()
        assert not c_view.readonly
        assert c_view.len == len(expected)
        assert ctypes.string_at(c_view.buf, c_view.len) == expected

        with request_buffer(value, F_CONTIGUOUS | WRITABLE) as f_view:
            assert f_view.buf == c_view.buf
            assert not f_view.readonly
            assert not f_view.format

        with memoryview(value) as view:
            view[component] = replacement
            assert value[component] == replacement
            value[component] = values[component]
        assert ctypes.string_at(c_view.buf, c_view.len) == expected

    with request_buffer(value, 0) as raw:
        assert raw.ndim == 1
        assert not raw.shape
        assert not raw.strides
        assert not raw.format
        assert ctypes.string_at(raw.buf, raw.len) == expected


@pytest.mark.parametrize(
    "matrix, code",
    [(glm.mat2x3, "f"), (glm.dmat2x3, "d"), (glm.imat2x3, "i"), (glm.umat2x3, "I")],
)
def test_mvec_buffer_shares_its_matrix_column_and_keeps_parent_alive(matrix, code):
    parent = matrix(1, 2, 3, 4, 5, 6)
    column = parent[1]
    with memoryview(column) as view:
        assert view.obj is column
        assert view.format == code
        assert view.shape == (3,)
        assert view.strides == (struct.calcsize(f"={code}"),)
        assert view.tolist() == [4, 5, 6]
        assert not view.readonly

        view[1] = 17
        assert parent[1, 1] == 17
        with memoryview(parent) as matrix_view:
            matrix_view[2, 1] = 23
        assert view.tolist() == [4, 17, 23]

        del parent, column
        view[0] = 31
        assert view.tolist() == [31, 17, 23]


@pytest.mark.parametrize("prefix, code", [("", "f"), ("d", "d"), ("i", "i"), ("u", "I")])
@pytest.mark.parametrize("size", [2, 3, 4])
@pytest.mark.parametrize("from_vector", [False, True], ids=["default", "referenced-vector"])
def test_directly_constructed_mvec_exports_writable_storage(prefix, code, size, from_vector):
    mvec = getattr(glm, f"{prefix}mvec{size}")
    if from_vector:
        vector = getattr(glm, f"{prefix}vec{size}")
        expected = list(range(1, size + 1))
        backing = vector(*expected)
        value = mvec(backing)
    else:
        expected = [0] * size
        value = mvec()
        other = mvec()

    with memoryview(value) as view:
        assert view.obj is value
        assert view.format == code
        assert view.shape == (size,)
        itemsize = struct.calcsize(f"={code}")
        assert view.strides == (itemsize,)
        assert view.nbytes == size * itemsize
        assert not view.readonly
        assert view.tolist() == expected

        view[0] = 17
        assert value[0] == 17
        if from_vector:
            assert backing[0] == 17
            backing[-1] = 23
            del backing
        else:
            assert tuple(other) == (0,) * size
            value[-1] = 23
        assert view[-1] == 23

        with memoryview(value) as second_view:
            assert second_view.tolist() == view.tolist()

        del value
        view[0] = 31
        assert view[0] == 31
        assert view[-1] == 23


@pytest.mark.parametrize(
    "backing", [glm.vec2(1), glm.dvec3(1), [1, 2, 3]],
    ids=["different-width", "different-dtype", "list"],
)
def test_direct_mvec_constructor_requires_a_matching_vector(backing):
    with pytest.raises(TypeError):
        glm.mvec3(backing)


def test_mvec_contiguous_buffer_points_into_parent_storage(request_buffer):
    matrix = glm.mat2x3(1, 2, 3, 4, 5, 6)
    with request_buffer(matrix, F_CONTIGUOUS) as parent:
        with request_buffer(matrix[1], C_CONTIGUOUS | FORMAT | WRITABLE) as column:
            assert column.buf == parent.buf + parent.strides[1]
            assert column.len == 12
            assert column.format == b"f"
            assert column.shape[:1] == [3]
            assert column.strides[:1] == [4]
            assert not column.readonly
            assert ctypes.string_at(column.buf, column.len) == struct.pack("=3f", 4, 5, 6)
        assert ctypes.string_at(parent.buf, parent.len) == struct.pack("=6f", 1, 2, 3, 4, 5, 6)


def test_matrix_exports_native_fortran_order_and_keeps_metadata_after_release(request_buffer):
    matrix = glm.mat2x3(1, 2, 3, 4, 5, 6)
    with request_buffer(matrix, F_CONTIGUOUS | FORMAT | WRITABLE) as fortran:
        assert fortran.ndim == 2
        assert fortran.shape[:2] == [3, 2]
        assert fortran.strides[:2] == [4, 12]
        assert fortran.itemsize == 4
        assert fortran.format == b"f"
        assert not fortran.readonly
        assert fortran.len == 24
        assert ctypes.string_at(fortran.buf, fortran.len) == struct.pack("=6f", 1, 2, 3, 4, 5, 6)

        with request_buffer(matrix, ANY_CONTIGUOUS | WRITABLE) as any_order:
            assert any_order.buf == fortran.buf

        with memoryview(matrix) as view:
            assert view.f_contiguous
            assert view.tolist() == [[1, 4], [2, 5], [3, 6]]
            view[2, 1] = 9
        assert matrix[1, 2] == 9
        assert fortran.strides[:2] == [4, 12]

    with request_buffer(matrix, WRITABLE) as raw:
        assert raw.ndim == 1
        assert not raw.shape
        assert not raw.strides
        assert ctypes.string_at(raw.buf, raw.len) == struct.pack("=6f", 1, 2, 3, 4, 5, 9)


@pytest.mark.parametrize("flags", [C_CONTIGUOUS, ND], ids=["explicit-c-order", "implicit-c-order"])
def test_matrix_rejects_c_order_requests(request_buffer, flags):
    with pytest.raises(BufferError):
        with request_buffer(glm.mat2x3(1), flags):
            pytest.fail("A regular matrix only exports its native column-major layout")
