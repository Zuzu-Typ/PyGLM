"""Value and error contracts for PyGLM's typed arrays."""

import operator
import struct
from itertools import product
from functools import reduce

import pytest

from pyglm import glm


@pytest.mark.parametrize(
    "sequence",
    [list, tuple, lambda values: dict(enumerate(values)).values()],
    ids=["list", "tuple", "dict-values"],
)
@pytest.mark.parametrize(
    "make_value, components",
    [
        (glm.ivec3, (1, -2, 3)),
        (glm.dmat2x3, (1, 2, 3, 4, 5, 6)),
        (glm.quat, (1, -2, 3, -4)),
    ],
)
def test_array_constructs_homogeneous_elements_from_python_collections(sequence, make_value, components):
    first = make_value(*components)
    second = make_value(*reversed(components))
    result = glm.array(sequence([first, second]))

    assert result.element_type is make_value
    assert result.to_list() == [first, second]
    assert len(result) == 2

    snapshot = result.to_tuple()
    first[0] = second[0]
    assert first != snapshot[0]
    assert result.to_tuple() == snapshot


@pytest.mark.parametrize(
    "element_type, values",
    [
        (glm.int8, (-128, 0, 127)),
        (glm.uint16, (0, 32768, 65535)),
        (glm.int64, (-(2**63), 2**53 + 1, 2**63 - 1)),
        (glm.uint64, (0, 2**63 + 1, 2**64 - 1)),
        (glm.float64, (1.0000000001, -2.25, 3.5)),
    ],
)
def test_array_numeric_factories_and_typed_empty_arrays(element_type, values):
    for result in (glm.array.from_numbers(element_type, *values), glm.array(element_type, *values)):
        assert result.element_type is element_type
        assert result.to_tuple() == values

    empty = glm.array.zeros(0, element_type)
    assert empty.element_type is element_type
    assert empty.to_tuple() == ()
    assert glm.array.zeros(2, element_type).to_tuple() == (0, 0)


@pytest.mark.parametrize(
    "values",
    [
        [glm.vec3(1), glm.dvec3(2)],
        [glm.vec2(1), glm.vec3(2)],
        [glm.int8(1), glm.int16(2)],
        [[1, 2, 3], [4, 5, 6]],
    ],
    ids=["mixed-precision", "mixed-dimension", "mixed-ctype", "untyped-sequences"],
)
def test_array_rejects_mixed_types_and_untyped_nested_sequences(values):
    with pytest.raises(TypeError):
        glm.array(values)


def test_array_callbacks_preserve_order_and_explicit_result_type():
    source = glm.array(glm.int16, 3, 0, -2, 5)
    offsets = glm.array(glm.int16, 10, 20, 30, 40)

    def expand(value, offset):
        if value == 0:
            return None
        return value + offset, value - offset

    mapped = source.map(expand, offsets, ctype=glm.float64)
    assert mapped.element_type is glm.float64
    assert mapped.to_tuple() == (13.0, -7.0, 28.0, -32.0, 45.0, -35.0)

    filtered = source.filter(lambda value: value > 0)
    assert filtered.element_type is source.element_type
    assert filtered.to_tuple() == (3, 5)
    empty = source.filter(lambda value: value > 10)
    assert empty.element_type is source.element_type
    assert empty.to_tuple() == ()
    assert source.to_tuple() == (3, 0, -2, 5)
    assert offsets.to_tuple() == (10, 20, 30, 40)


def test_array_reduction_matches_python_fold_order():
    values = (8, 3, 2)
    source = glm.array(glm.int32, *values)
    empty = glm.array.zeros(0, glm.int32)

    assert source.reduce(operator.sub) == reduce(operator.sub, values)
    assert source.reduce(operator.sub, 20) == reduce(operator.sub, values, 20)
    assert empty.reduce(operator.sub, 17) == 17
    with pytest.raises(AssertionError):
        empty.reduce(operator.sub)


@pytest.mark.parametrize("method", ["map", "filter", "reduce", "sort"])
def test_array_methods_propagate_callback_exceptions(method):
    class CallbackError(Exception):
        pass

    original = CallbackError("callback failed")

    def fail(*args):
        raise original

    source = glm.array(glm.int32, 3, 1, 2)
    with pytest.raises(CallbackError) as caught:
        getattr(source, method)(fail)
    assert caught.value is original


def test_array_map_and_concat_validate_compatibility():
    source = glm.array(glm.int32, 1, 2)
    with pytest.raises(ValueError):
        source.map(operator.add, glm.array(glm.int32, 3))
    with pytest.raises(ValueError):
        source.concat(glm.array(glm.int16, 3, 4))

    combined = source.concat(glm.array(glm.int32, 3, 4))
    assert combined.to_tuple() == (1, 2, 3, 4)
    combined[0] = 9
    assert source.to_tuple() == (1, 2)


@pytest.mark.parametrize("prefix", ["", "d", "i", "u"], ids=["f32", "f64", "i32", "u32"])
@pytest.mark.parametrize(
    "column_count, row_count", [(c, r) for c, r in product(range(2, 5), repeat=2) if c != r],
)
def test_split_components_returns_typed_columns(prefix, column_count, row_count):
    matrix = getattr(glm, f"{prefix}mat{column_count}x{row_count}")
    vector = getattr(glm, f"{prefix}vec{row_count}")
    size = column_count * row_count
    first = tuple(range(1, size + 1))
    second = tuple(range(size + 1, 2 * size + 1))

    components = glm.array(matrix(*first), matrix(*second)).split_components()

    assert len(components) == column_count
    for index, column in enumerate(components):
        start = index * row_count
        stop = start + row_count
        assert column.element_type is vector
        assert tuple(map(tuple, column)) == (first[start:stop], second[start:stop])


def test_array_from_bytes_checks_element_boundaries_and_preserves_values():
    packed = struct.pack("=6h", 1, -2, 3, 32767, 0, -32768)
    decoded = glm.array.from_bytes(packed, glm.i16vec3)

    assert decoded.element_type is glm.i16vec3
    assert tuple(map(tuple, decoded)) == ((1, -2, 3), (32767, 0, -32768))
    assert decoded.to_bytes() == packed
    with pytest.raises(AssertionError):
        glm.array.from_bytes(packed[:-1], glm.i16vec3)


@pytest.mark.parametrize("target", [glm.float32, glm.vec2], ids=["scalar", "vector"])
def test_array_reinterpret_cast_preserves_readonly_aliases(target):
    source = glm.array(glm.vec2(1, 2), glm.vec2(3, 4))
    with memoryview(source) as original:
        with original.toreadonly() as readonly:
            shared = glm.array.as_reference(readonly)
            reinterpreted = shared.reinterpret_cast(target)
            assert reinterpreted.element_type is target
            assert reinterpreted.address == shared.address
            assert reinterpreted.readonly
            with memoryview(reinterpreted) as exported:
                assert exported.readonly
                assert exported.tobytes() == original.tobytes()
