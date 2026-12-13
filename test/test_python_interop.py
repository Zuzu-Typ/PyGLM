"""Python construction, mutation, and serialization of PyGLM values."""

from array import array
from base64 import b64decode
import ctypes
import math
import operator
import pickle
from io import BytesIO
from itertools import product
from types import GetSetDescriptorType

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


@pytest.mark.parametrize(
    "value, scalar_type",
    [
        (glm.vec3(1), ctypes.c_float),
        (glm.i16vec2(1), ctypes.c_int16),
        (glm.bvec2(True), ctypes.c_bool),
        (glm.dmat2(1), ctypes.c_double),
        (glm.mat2(1)[0], ctypes.c_float),
        (glm.dquat(1, 1, 1, 1), ctypes.c_double),
    ],
    ids=["float-vector", "int-vector", "bool-vector", "matrix", "column", "quaternion"],
)
def test_value_ptr_returns_a_pointer_to_the_underlying_scalar_type(value, scalar_type):
    pointer = glm.value_ptr(value)
    assert type(pointer) is ctypes.POINTER(scalar_type)
    assert pointer[0] == 1


@pytest.mark.parametrize("quaternion", [glm.quat, glm.dquat])
def test_quaternion_component_descriptors_preserve_numeric_conversion(quaternion):
    value = quaternion(1, 2, 3, 4)

    class ReentrantNumber:
        def __float__(self):
            return value.w + 6

    assert type(quaternion.x) is GetSetDescriptorType
    quaternion.x.__set__(value, ReentrantNumber())
    assert quaternion.x.__get__(value) == value.x == 7
    assert value.to_tuple() == (1, 7, 3, 4)
    with pytest.raises(TypeError):
        del value.x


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


def test_array_assignment_reads_the_stored_value_of_ctypes_scalar_subclasses():
    class Integer(ctypes.c_int32):
        pass

    class OverriddenValue(Integer):
        @property
        def value(self):
            raise AssertionError("array assignment should read the stored integer")

    values = glm.array(glm.int32, 1, 2)
    values[0] = Integer(7)
    values[1] = OverriddenValue(8)
    assert values.to_tuple() == (7, 8)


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


@pytest.mark.parametrize("operation", [operator.add, operator.sub, operator.mul, operator.truediv,
                                       operator.mod, operator.pow], ids=lambda op: op.__name__)
def test_array_elementwise_arithmetic_preserves_layout_and_operand_order(operation):
    a = (2.0, 4.0, 8.0)
    b = (4.0, 2.0, 8.0)
    source = glm.array(glm.float64, *a)
    other = glm.array(glm.float64, *b)
    scalar = 2.0
    for result, expected in (
        (operation(source, other), tuple(operation(x, y) for x, y in zip(a, b))),
        (operation(source, scalar), tuple(operation(x, scalar) for x in a)),
        (operation(scalar, source), tuple(operation(scalar, x) for x in a)),
    ):
        assert result.element_type is glm.float64
        assert result.to_tuple() == expected

    vector = glm.dvec3(*b)
    vectors = glm.array(glm.dvec3(*a)).repeat(len(a))
    for result, expected in (
        (operation(vectors, vector), (tuple(operation(x, y) for x, y in zip(a, b)),) * len(a)),
        (operation(source, vector), tuple(tuple(operation(x, y) for y in b) for x in a)),
        (operation(source, vectors), tuple(tuple(operation(x, y) for y in a) for x in a)),
    ):
        assert result.element_type is glm.dvec3
        assert tuple(value.to_tuple() for value in result) == expected


@pytest.mark.parametrize("operation", [operator.lshift, operator.rshift, operator.and_,
                                       operator.xor, operator.or_], ids=lambda op: op.__name__)
def test_array_elementwise_integer_operations(operation):
    a = (1, 2, 4, 8, 2)
    b = (3, 2, 1, 2, 4)
    source = glm.array(glm.uint32, *a)
    other = glm.array(glm.uint32, *b)
    for result, expected in (
        (operation(source, other), tuple(operation(x, y) for x, y in zip(a, b))),
        (operation(source, 2), tuple(operation(x, 2) for x in a)),
        (operation(2, source), tuple(operation(2, x) for x in a)),
    ):
        assert result.element_type is glm.uint32
        assert result.to_tuple() == expected


@pytest.mark.parametrize(
    "element_type, values",
    [
        (glm.float32, (0.25, -15.0)),
        (glm.float64, (0.25, -15.0)),
        (glm.int8, (-128, 127)),
        (glm.uint8, (0, 255)),
        (glm.int16, (-(2**15), 2**15 - 1)),
        (glm.uint16, (0, 2**16 - 1)),
        (glm.int32, (-(2**31), 2**31 - 1)),
        (glm.uint32, (0, 2**32 - 1)),
        (glm.int64, (-(2**63), 2**63 - 1)),
        (glm.uint64, (0, 2**64 - 1)),
        (ctypes.c_bool, (False, True)),
    ],
    ids=lambda value: value.__name__ if isinstance(value, type) else None,
)
def test_array_scalar_boxing_matches_iteration_and_indexing(element_type, values):
    source = glm.array(element_type, *values).repeat(513)
    expected = values * 513
    assert tuple(source) == source.to_tuple() == expected
    assert source.to_list() == list(expected)
    assert source[-1] == expected[-1]
    assert type(source[-1]) is type(expected[-1])
    assert type(source.to_list()[-1]) is type(expected[-1])
    assert source[:0].to_list() == []
    assert source[:0].to_tuple() == ()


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


@pytest.mark.filterwarnings("ignore:Importing PyGLM via.*:PendingDeprecationWarning")
def test_unpickles_values_from_pyglm_2_8_5():
    # Generated with protocol 4 at c82cca9, before the free-threading changes.
    payload = b64decode(
        "gASVVgEAAAAAAAAojANnbG2UjAVkdmVjM5STlCmBlEc/8AAAAAbfOEfAAAAAAAAAAEdACAAAAA"
        "AAAIeUYmgAjAZtYXQyeDOUk5QpgZRHP/AAAAAAAABHQAAAAAAAAABHQAgAAAAAAACHlEdAEAAA"
        "AAAAAEdAFAAAAAAAAEdAGAAAAAAAAIeUhpRiaACMBWRxdWF0lJOUKYGUKEc/4AAAAAAAAEe/0A"
        "AAAAAAAEc/wAAAAAAAAEc/8AAAAAAAAHSUYmgAjAVhcnJheZSTlCmBlChLAUr+////SwOHlEsC"
        "S2hLCEsDSwJLBksASwCMBmN0eXBlc5SMB2Nfc2hvcnSUk5R0lGJoECmBlChoAIwEdmVjMpSTlC"
        "mBlEc/8AAAAAAAAEdAAAAAAAAAAIaUYmgZKYGUR8AIAAAAAAAAR0AQAAAAAAAAhpRihpRLBEtm"
        "SwFLAksISxBLAksAaBl0lGJ0lC4="
    )
    expected = (
        glm.dvec3(1.0000000001, -2, 3),
        glm.mat2x3(1, 2, 3, 4, 5, 6),
        glm.dquat(0.5, -0.25, 0.125, 1),
        glm.array(glm.int16, 1, -2, 3),
        glm.array(glm.vec2(1, 2), glm.vec2(-3, 4)),
    )
    restored = pickle.loads(payload)
    assert len(restored) == len(expected)
    for value, reference in zip(restored, expected):
        assert type(value) is type(reference)
        assert value.to_tuple() == reference.to_tuple()
        if isinstance(reference, glm.array):
            assert value.element_type is reference.element_type


@pytest.mark.parametrize("sequence", [list, tuple])
@pytest.mark.parametrize("vector", [glm.vec4, glm.dvec4, glm.ivec4])
def test_vector_constructors_combine_scalars_and_sequences(sequence, vector):
    middle = sequence((2, 3))
    assert tuple(vector(1, middle, 4)) == (1, 2, 3, 4)
    assert tuple(vector(sequence((1, 2)), sequence((3, 4)))) == (1, 2, 3, 4)


@pytest.mark.parametrize("sequence", [list, tuple])
def test_matrix_constructor_accepts_numeric_columns_and_preserves_double_precision(sequence):
    first = sequence((2**24 + 1, -2, 3))
    second = sequence((4, 5, -6))
    expected = ((2**24 + 1, -2, 3), (4, 5, -6))

    assert glm.dmat2x3(sequence((first, second))).to_tuple() == expected
    assert glm.dmat2x3(first, second).to_tuple() == expected
    assert glm.dmat2x3(2, -3).to_tuple() == ((2, 0, 0), (0, -3, 0))

    with pytest.raises(TypeError):
        glm.dmat2x3(sequence((first, sequence((4, 5)))))


@pytest.mark.parametrize("sequence", [list, tuple])
@pytest.mark.parametrize("quat, vector", [(glm.quat, glm.vec3), (glm.dquat, glm.dvec3)])
def test_quaternion_constructor_distinguishes_components_and_euler_angles(sequence, quat, vector):
    assert quat(sequence((1, -2, 3, -4))).to_tuple() == (1, -2, 3, -4)
    assert quat(1, sequence((-2, 3, -4))).to_tuple() == (1, -2, 3, -4)

    rotation = quat(sequence((0, 0, math.pi / 2)))
    assert tuple(rotation * vector(1, 0, 0)) == pytest.approx((0, 1, 0), abs=2e-6)


@pytest.mark.parametrize("sequence", [list, tuple])
def test_numeric_operators_and_functions_accept_sequences_in_both_operand_orders(sequence):
    v = glm.vec3(2, 4, 1)
    raw = sequence((8, 3, 5))
    assert tuple(v - raw) == (-6, 1, -4)
    assert tuple(raw - v) == (6, -1, 4)

    m = glm.mat2x3(1, 2, 3, 4, 5, 6)
    result = m * sequence((2, -1))
    assert type(result) is glm.vec3
    assert tuple(result) == (-2, -1, 0)

    columns = sequence((sequence((1, 2, 3)), sequence((4, 5, 6))))
    transposed = glm.transpose(columns)
    assert type(transposed) is glm.mat3x2
    assert transposed.to_tuple() == ((1, 4), (2, 5), (3, 6))


@pytest.mark.parametrize(
    "function, rhs, expected",
    [
        (glm.add, 2, (10, 7)),
        (glm.sub, 2, (6, 3)),
        (glm.mul, 2, (16, 10)),
        (glm.floordiv, 2, (4, 2)),
        (glm.lshift, 2, (32, 20)),
        (glm.rshift, 2, (2, 1)),
        (glm.and_, 3, (0, 1)),
        (glm.or_, 3, (11, 7)),
        (glm.xor, 3, (11, 6)),
    ],
    ids=lambda value: value.__name__ if callable(value) else None,
)
@pytest.mark.filterwarnings("ignore:glm.*is deprecated:DeprecationWarning")
def test_custom_binary_operators_dispatch_to_vector_methods(function, rhs, expected):
    result = function(glm.ivec2(8, 5), rhs)
    assert type(result) is glm.ivec2
    assert tuple(result) == expected


@pytest.mark.filterwarnings("ignore:glm.*is deprecated:DeprecationWarning")
def test_custom_division_dispatches_to_reflected_vector_method():
    result = glm.div(12.0, glm.vec3(2, 3, 4))
    assert type(result) is glm.vec3
    assert tuple(result) == (6, 4, 3)
    with pytest.raises(ZeroDivisionError):
        glm.div(12, 0)


@pytest.mark.parametrize(
    "function, expected",
    [(glm.pos, (8, 5)), (glm.neg, (-8, -5)), (glm.inv, (-9, -6))],
    ids=lambda value: value.__name__ if callable(value) else None,
)
@pytest.mark.filterwarnings("ignore:glm.*is deprecated:DeprecationWarning")
def test_custom_unary_operators_dispatch_to_vector_methods(function, expected):
    result = function(glm.ivec2(8, 5))
    assert type(result) is glm.ivec2
    assert tuple(result) == expected


@pytest.mark.parametrize("a, b, expected", [([1], [1, 2], -1), ([1, 2], [1, 2], 0), ([2], [1, 2], 1)])
def test_custom_cmp_supports_python_ordering(a, b, expected):
    assert glm.cmp(a, b) == expected


def test_if_else_uses_truthiness_and_returns_the_selected_object():
    first, second = object(), object()
    assert glm.if_else([0], first, second) is first
    assert glm.if_else([], first, second) is second


def test_if_else_propagates_truthiness_exceptions():
    class TruthError(Exception):
        pass

    class Condition:
        def __bool__(self):
            raise TruthError("cannot determine truthiness")

    with pytest.raises(TruthError, match="cannot determine truthiness"):
        glm.if_else(Condition(), object(), object())


@pytest.mark.parametrize("quat, vector", [(glm.quat, glm.vec4), (glm.dquat, glm.dvec4)])
def test_quaternion_vector_helpers_preserve_precision_and_component_order(quat, vector):
    value = 1.0000000001 if quat is glm.dquat else 1.25
    q = quat(-4, value, -2, 3)
    converted = glm.quat_to_vec4(q)
    assert type(converted) is vector
    assert tuple(converted) == (value, -2, 3, -4)

    restored = glm.vec4_to_quat(vector(2, -3, 4, 5))
    assert type(restored) is quat
    assert restored.to_tuple() == (5, 2, -3, 4)


@pytest.mark.parametrize(
    "function, invalid",
    [(glm.quat_to_vec4, glm.vec4()), (glm.vec4_to_quat, glm.vec3()), (glm.vec4_to_quat, glm.ivec4())],
    ids=["vector-to-vector", "too-few-components", "integer-vector"],
)
def test_quaternion_vector_helpers_reject_unsupported_types(function, invalid):
    with pytest.raises(TypeError):
        function(invalid)
