"""Python construction, mutation, and serialization of PyGLM values."""

from array import array
import pickle
from io import BytesIO
from itertools import product

import pytest

from pyglm import glm


@pytest.mark.parametrize(
    "vector",
    [getattr(glm, f"{prefix}vec{size}")
     for prefix, size in product(("", "d", "i", "u8", "b"), range(1, 5))],
    ids=lambda vector: vector.__name__,
)
@pytest.mark.parametrize(
    "invalid_args",
    [(None,), (object(),), ([],), ((1,) * 5,), (1,) * 5],
    ids=["none", "non-number", "empty-sequence", "overlong-sequence", "extra-arguments"],
)
def test_vector_constructors_reject_invalid_arity_and_types(vector, invalid_args):
    with pytest.raises(TypeError):
        vector(*invalid_args)


@pytest.mark.parametrize("sequence", [tuple, list])
def test_vector_functions_accept_list_and_tuple_operands(sequence):
    a, b = glm.vec3(2, 1, -0.5), sequence((0.25, -2.5, 6))

    assert glm.dot(a, b) == glm.dot(b, a) == -5
    cross = glm.cross(a, b)
    assert type(cross) is glm.vec3
    assert tuple(cross) == (4.75, -12.125, -5.25)
    assert tuple(glm.cross(b, a)) == (-4.75, 12.125, 5.25)


@pytest.mark.parametrize(
    "matrix, vector",
    [(glm.mat2x3, glm.vec3), (glm.dmat2x3, glm.dvec3), (glm.imat2x3, glm.ivec3), (glm.umat2x3, glm.uvec3)],
)
def test_matrix_column_view_shares_storage_and_keeps_matrix_alive(matrix, vector):
    m = matrix(1, 2, 3, 4, 5, 6)
    column = m[1]
    snapshot = vector(column)
    column.y = 20
    assert m[1, 1] == 20
    assert tuple(snapshot) == (4, 5, 6)

    m[1] = vector(7, 8, 9)
    assert tuple(column) == (7, 8, 9)
    del m
    column.z = 10
    assert tuple(column) == (7, 8, 10)


@pytest.mark.parametrize("matrix, vector", [(glm.mat2x3, glm.vec2), (glm.dmat2x3, glm.dvec2)])
def test_matrix_row_accessor_returns_values_and_replaces_only_the_requested_row(matrix, vector):
    m = matrix(1, 2, 3, 4, 5, 6)

    row = glm.row(m, 1)
    assert type(row) is vector
    assert tuple(row) == (2, 5)
    replacement = glm.row(m, 1, vector(-7, -8))
    assert type(replacement) is matrix
    assert replacement.to_tuple() == ((1, -7, 3), (4, -8, 6))
    assert m.to_tuple() == ((1, 2, 3), (4, 5, 6))


@pytest.mark.parametrize("vector", [glm.vec4, glm.dvec4, glm.ivec4, glm.u8vec4])
@pytest.mark.parametrize("target, source", [("yx", "xy"), ("gr", "rg"), ("ts", "st")])
def test_swizzle_assignment_can_swap_overlapping_components(vector, target, source):
    v = vector(1, 2, 3, 4)
    assert tuple(v.wzyx) == (4, 3, 2, 1)
    assert tuple(v.xxy) == (1, 1, 2)
    setattr(v, target, getattr(v, source))
    assert tuple(v) == (2, 1, 3, 4)


@pytest.mark.parametrize("typecode, element_type", [("f", glm.float32), ("d", glm.float64), ("i", glm.int32)])
def test_array_copy_and_reference_from_python_buffer(typecode, element_type):
    source = array(typecode, [1, 2, 3])
    copied = glm.array(source)
    shared = glm.array.as_reference(source)
    assert copied.element_type is shared.element_type is element_type
    assert shared.reference is source

    source[0] = 5
    shared[1] = 7
    view = memoryview(shared)
    view[2] = 9
    assert source.tolist() == [5, 7, 9]
    assert shared.to_tuple() == (5, 7, 9)
    assert copied.to_tuple() == (1, 2, 3)


@pytest.mark.parametrize("matrix, dtype", [(glm.mat2x3, "float32"), (glm.dmat2x3, "float64")])
def test_numpy_matrix_buffer_uses_rows_with_column_major_strides(matrix, dtype):
    np = pytest.importorskip("numpy")
    m = matrix(1, 2, 3, 4, 5, 6)
    shared = np.asarray(m)
    copied = np.array(m)
    assert shared.shape == (3, 2)
    assert shared.dtype == np.dtype(dtype)
    assert shared.strides == (shared.itemsize, 3 * shared.itemsize)
    np.testing.assert_array_equal(shared, [[1, 4], [2, 5], [3, 6]])

    shared[2, 0] = 30
    m[1, 0] = 40
    assert m[0, 2] == 30
    assert shared[0, 1] == 40
    np.testing.assert_array_equal(copied, [[1, 4], [2, 5], [3, 6]])
    assert matrix(copied).to_tuple() == ((1, 2, 3), (4, 5, 6))


@pytest.mark.parametrize("matrix, dtype", [(glm.mat2x3, "float32"), (glm.dmat2x3, "float64")])
@pytest.mark.parametrize("layout", ["C", "F", "strided"])
def test_matrix_constructor_copies_numpy_values_in_each_layout(matrix, dtype, layout):
    np = pytest.importorskip("numpy")
    rows = [[1, 4], [2, 5], [3, 6]]
    if layout == "strided":
        source = np.full((3, 4), -99, dtype=dtype)[:, ::2]
        source[:] = rows
    else:
        source = np.array(rows, dtype=dtype, order=layout)

    result = matrix(source)
    assert result.to_tuple() == ((1, 2, 3), (4, 5, 6))
    source[2, 0] = 30
    result[1, 0] = 40
    assert result[0, 2] == 3
    assert source[0, 1] == 4


@pytest.mark.parametrize(
    "make_source",
    [
        pytest.param(lambda: glm.array(glm.float32, 1, 2), id="scalar"),
        pytest.param(lambda: glm.array(glm.vec2(1, 2), glm.vec2(3, 4)), id="vector"),
        pytest.param(lambda: glm.array(glm.mat2x3(1, 2, 3, 4, 5, 6)), id="matrix"),
    ],
)
def test_array_reference_preserves_readonly_buffer_on_export(make_source):
    source = make_source()
    with memoryview(source) as original:
        with original.toreadonly() as readonly:
            shared = glm.array.as_reference(readonly)
            assert shared.readonly
            assert shared.reference is readonly
            with memoryview(shared) as exported:
                assert exported.readonly
                assert exported.tolist() == original.tolist()
            with pytest.raises(TypeError):
                BytesIO().readinto(shared)

            # Releasing the exported view must leave the underlying array usable.
            assert shared.to_tuple() == source.to_tuple()
            with memoryview(shared) as exported_again:
                assert exported_again.readonly
                assert exported_again.tolist() == original.tolist()


@pytest.mark.parametrize(
    "selection", [slice(None), slice(1, 5, 2), slice(-4, -1), slice(2, 2)],
    ids=["whole", "strided", "negative-bounds", "empty"],
)
def test_array_slicing_agrees_with_python_sequence(selection):
    values = (2, 4, 6, 8, 10, 12)
    a = glm.array(glm.int32, *values)

    assert tuple(a[selection]) == values[selection]
    assert a[selection].element_type is glm.int32
    assert a[-1] == values[-1]


def test_array_slice_assignment_and_deletion():
    a = glm.array(glm.int32, 2, 4, 6, 8, 10, 12)
    a[1:5:2] = glm.array(glm.int32, -4, -8)
    assert tuple(a) == (2, -4, 6, -8, 10, 12)

    with pytest.raises(ValueError):
        a[1:5:2] = glm.array(glm.int32, 99)
    with pytest.raises(ValueError):
        a[1:5:2] = glm.array(glm.float32, 7, 8)
    assert tuple(a) == (2, -4, 6, -8, 10, 12)

    del a[1:4]
    assert tuple(a) == (2, 10, 12)
    with pytest.raises(IndexError):
        a[len(a)]


@pytest.mark.parametrize("protocol", [4, pickle.HIGHEST_PROTOCOL], ids=["protocol-4", "highest"])
@pytest.mark.parametrize(
    "make_value, change_item",
    [
        pytest.param(lambda: glm.dvec3(1.0000000001, -2, 3), 9, id="vector"),
        pytest.param(lambda: glm.mat2x3(1, 2, 3, 4, 5, 6), glm.vec3(7, 8, 9), id="matrix"),
        pytest.param(lambda: glm.dquat(0.5, -0.25, 0.125, 1), 2, id="quaternion"),
        pytest.param(lambda: glm.array(glm.int16, 1, -2, 3), 5, id="scalar-array"),
        pytest.param(lambda: glm.array(glm.vec2(1, 2), glm.vec2(-3, 4)), glm.vec2(5, 6), id="vector-array"),
    ],
)
def test_pickle_round_trip_preserves_type_values_and_independent_storage(protocol, make_value, change_item):
    original = make_value()
    expected = original.to_tuple()
    restored = pickle.loads(pickle.dumps(original, protocol))

    assert type(restored) is type(original)
    assert restored.to_tuple() == expected
    if isinstance(original, glm.array):
        assert restored.element_type is original.element_type

    restored[0] = change_item
    assert restored.to_tuple() != expected
    assert original.to_tuple() == expected
