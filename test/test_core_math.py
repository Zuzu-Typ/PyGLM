"""Numerical contracts for core GLM functions exposed by PyGLM."""

import math
import operator
import struct
import sys
from itertools import product

import pytest

from pyglm import glm


VECTOR_TYPES = [
    getattr(glm, f"{prefix}vec{size}")
    for prefix, size in product(("", "d"), range(1, 5))
]
MATRIX_SHAPES = list(product(range(2, 5), repeat=2))


@pytest.mark.parametrize("vector", VECTOR_TYPES, ids=lambda vector: vector.__name__)
@pytest.mark.parametrize(
    "function, reference, values",
    [
        pytest.param(glm.radians, math.radians, (-180, -30, 0, 90), id="radians"),
        pytest.param(glm.degrees, math.degrees, (-2, -0.5, 0, 1), id="degrees"),
        pytest.param(glm.sin, math.sin, (-2, -0.5, 0, 1), id="sin"),
        pytest.param(glm.cos, math.cos, (-2, -0.5, 0, 1), id="cos"),
        pytest.param(glm.tan, math.tan, (-1, -0.5, 0, 1), id="tan"),
        pytest.param(glm.asin, math.asin, (-1, -0.5, 0, 1), id="asin"),
        pytest.param(glm.acos, math.acos, (-1, -0.5, 0, 1), id="acos"),
        pytest.param(glm.atan, math.atan, (-2, -0.5, 0, 1), id="atan"),
        pytest.param(glm.exp, math.exp, (-2, -0.5, 0, 1), id="exp"),
        pytest.param(glm.exp2, lambda x: 2**x, (-3, -0.5, 0, 4), id="exp2"),
        pytest.param(glm.log, math.log, (0.25, 0.5, 1, 8), id="log"),
        pytest.param(glm.log2, math.log2, (0.25, 0.5, 1, 8), id="log2"),
        pytest.param(glm.sqrt, math.sqrt, (0, 0.25, 2, 16), id="sqrt"),
        pytest.param(glm.inversesqrt, lambda x: 1 / math.sqrt(x), (0.25, 2, 4, 16), id="inversesqrt"),
    ],
)
def test_componentwise_math(vector, function, reference, values):
    size = len(vector())
    tolerance = 1e-12 if vector.__name__.startswith("d") else 2e-6

    # Slide the inputs through each width so vec1 also exercises the full domain.
    for start in range(len(values)):
        lanes = (values + values)[start:start + size]
        result = function(vector(*lanes))
        assert type(result) is vector
        assert tuple(result) == pytest.approx(
            tuple(map(reference, lanes)), rel=tolerance, abs=tolerance
        )


@pytest.mark.parametrize("vector", [glm.vec4, glm.dvec4])
def test_atan_two_arguments_preserves_quadrants(vector):
    y = (1, 1, -1, -1)
    x = (1, -1, -1, 1)
    result = glm.atan(vector(*y), vector(*x))
    assert type(result) is vector
    assert tuple(result) == pytest.approx(tuple(map(math.atan2, y, x)))


@pytest.mark.parametrize("vector", [glm.vec4, glm.dvec4])
@pytest.mark.parametrize("per_lane_edges", [False, True], ids=["scalar-edges", "vector-edges"])
def test_smoothstep_clamps_and_interpolates(vector, per_lane_edges):
    if per_lane_edges:
        low, high = vector(-1, 0, 2, -4), vector(3, 8, 6, 0)
        x = vector(-2, 2, 5, 2)
    else:
        low, high = 0, 4
        x = vector(-1, 1, 3, 5)

    result = glm.smoothstep(low, high, x)
    assert type(result) is vector
    assert tuple(result) == pytest.approx((0, 0.15625, 0.84375, 1))


@pytest.mark.parametrize(
    "x, expected",
    [(-1, 0), (0, 0), (0.25, 0.15625), (0.5, 0.5), (0.75, 0.84375), (1, 1), (2, 1)],
)
def test_smoothstep_scalar_boundaries(x, expected):
    assert glm.smoothstep(0, 1, x) == pytest.approx(expected)


@pytest.mark.parametrize("vector", [glm.vec4, glm.dvec4])
def test_floating_point_classification_is_per_lane(vector):
    values = vector(math.nan, -math.inf, math.inf, -0.0)
    nan = glm.isnan(values)
    infinite = glm.isinf(values)

    assert type(nan) is type(infinite) is glm.bvec4
    assert tuple(nan) == (True, False, False, False)
    assert tuple(infinite) == (False, True, True, False)


@pytest.mark.parametrize(
    "value", [0.0, math.ulp(0.0), sys.float_info.min, 1.0, 2.0, -1.0],
    ids=["zero", "subnormal", "smallest-normal", "one", "two", "negative"],
)
def test_double_neighbors_match_nextafter(value):
    expected_next = math.nextafter(value, sys.float_info.max)
    # GLM's prev_float steps toward the smallest positive normal value.
    expected_prev = math.nextafter(value, sys.float_info.min)

    assert glm.next_float(value) == expected_next
    assert glm.prev_float(value) == expected_prev
    assert glm.float_distance(value, expected_next) == 1
    assert glm.float_distance(value, expected_prev) == int(value != expected_prev)


def test_float32_neighbors_match_ieee_bits_and_per_lane_steps():
    smallest_subnormal = 2.0**-149
    smallest_normal = 2.0**-126
    value = glm.vec4(0.0, smallest_subnormal, smallest_normal, 1.0)
    steps = glm.ivec4(1, 2, 0, 3)
    next_values = glm.next_float(value, steps)
    prev_values = glm.prev_float(value, steps)

    assert struct.pack("=4f", *next_values) == struct.pack("=4I", 1, 3, 0x00800000, 0x3F800003)
    assert struct.pack("=4f", *prev_values) == struct.pack("=4I", 1, 3, 0x00800000, 0x3F7FFFFD)
    assert glm.float_distance(value, next_values) == steps
    assert glm.float_distance(value, prev_values) == steps


@pytest.mark.parametrize("vector", VECTOR_TYPES, ids=lambda vector: vector.__name__)
def test_length_dot_distance_and_normalization(vector):
    size = len(vector())
    a = (2, -3, 5, -7)[:size]
    b = (-1, 4, -2, 8)[:size]
    v, w = vector(*a), vector(*b)
    length = math.sqrt(sum(x * x for x in a))

    assert glm.length(v) == pytest.approx(length)
    assert glm.distance(v, w) == pytest.approx(math.dist(a, b))
    assert glm.distance(v, v) == 0
    assert glm.dot(v, w) == sum(x * y for x, y in zip(a, b))
    unit = glm.normalize(v)
    assert type(unit) is vector
    assert tuple(unit) == pytest.approx(tuple(x / length for x in a))


@pytest.mark.parametrize("vector", [glm.vec3, glm.dvec3])
def test_cross_product_orientation(vector):
    a, b = vector(1, -2, 3), vector(4, 5, -6)

    assert tuple(glm.cross(a, b)) == (-3, 18, 13)
    assert tuple(glm.cross(b, a)) == (3, -18, -13)
    assert tuple(glm.cross(a, a)) == (0, 0, 0)


@pytest.mark.parametrize("vector", [glm.vec3, glm.dvec3])
@pytest.mark.parametrize(
    "eta, expected",
    [(0.5, (0.3, -math.sqrt(0.91), 0)), (1, (0.6, -0.8, 0)), (2, (0, 0, 0))],
    ids=["bends-towards-normal", "unchanged", "total-internal-reflection"],
)
def test_refract_at_material_boundary(vector, eta, expected):
    incident, normal = vector(0.6, -0.8, 0), vector(0, 1, 0)
    assert tuple(glm.refract(incident, normal, eta)) == pytest.approx(expected)


@pytest.mark.parametrize("prefix", ["", "d"], ids=["f32", "f64"])
@pytest.mark.parametrize("columns, rows", MATRIX_SHAPES)
def test_matrix_transpose_and_component_product(prefix, columns, rows):
    matrix = getattr(glm, f"{prefix}mat{columns}x{rows}")
    transposed = getattr(glm, f"{prefix}mat{rows}x{columns}")
    values = tuple(range(1, columns * rows + 1))
    other = tuple((-1)**i * (2 * i + 1) for i in range(len(values)))
    m = matrix(*values)

    result = glm.transpose(m)
    assert type(result) is transposed
    assert result.to_tuple() == tuple(values[row::rows] for row in range(rows))

    result = glm.matrixCompMult(m, matrix(*other))
    assert type(result) is matrix
    assert tuple(value for column in result for value in column) == tuple(
        x * y for x, y in zip(values, other)
    )


@pytest.mark.parametrize("prefix", ["", "d"], ids=["f32", "f64"])
@pytest.mark.parametrize("columns, rows", MATRIX_SHAPES)
def test_outer_product_places_each_vector_on_the_correct_axis(prefix, columns, rows):
    left = getattr(glm, f"{prefix}vec{rows}")
    right = getattr(glm, f"{prefix}vec{columns}")
    a, b = (2, -3, 5, -7)[:rows], (-1, 4, -2, 8)[:columns]
    result = glm.outerProduct(left(*a), right(*b))

    assert type(result) is getattr(glm, f"{prefix}mat{columns}x{rows}")
    assert result.to_tuple() == tuple(tuple(x * y for x in a) for y in b)


@pytest.mark.parametrize("prefix", ["", "d"], ids=["f32", "f64"])
@pytest.mark.parametrize("columns, inner, rows", list(product(range(2, 5), repeat=3)))
def test_matrix_multiplication_all_compatible_shapes(prefix, columns, inner, rows):
    # Store the operands as columns, like the constructors.
    a = tuple(tuple(2 * k - i + 1 for i in range(rows)) for k in range(inner))
    b = tuple(tuple(3 * j + k - 1 for k in range(inner)) for j in range(columns))
    left = getattr(glm, f"{prefix}mat{inner}x{rows}")(*(x for col in a for x in col))
    right = getattr(glm, f"{prefix}mat{columns}x{inner}")(*(x for col in b for x in col))
    expected = tuple(tuple(sum(x * y for x, y in zip(row, col)) for row in zip(*a)) for col in b)

    for multiply in (operator.mul, operator.matmul):
        result = multiply(left, right)
        assert type(result) is getattr(glm, f"{prefix}mat{columns}x{rows}")
        assert result.to_tuple() == expected, multiply.__name__


@pytest.mark.parametrize("prefix", ["", "d"], ids=["f32", "f64"])
@pytest.mark.parametrize("columns, rows", MATRIX_SHAPES)
def test_matrix_vector_products_in_both_orders(prefix, columns, rows):
    values = tuple(tuple(2 * j - i + 1 for i in range(rows)) for j in range(columns))
    matrix = getattr(glm, f"{prefix}mat{columns}x{rows}")
    vec_in = getattr(glm, f"{prefix}vec{columns}")
    vec_out = getattr(glm, f"{prefix}vec{rows}")
    right, left = (2, -3, 5, -7)[:columns], (-1, 4, -2, 8)[:rows]
    m = matrix(*(x for col in values for x in col))
    expected_right = tuple(sum(a * b for a, b in zip(row, right)) for row in zip(*values))
    expected_left = tuple(sum(a * b for a, b in zip(left, col)) for col in values)

    for multiply in (operator.mul, operator.matmul):
        column_result = multiply(m, vec_in(*right))
        assert type(column_result) is vec_out
        assert tuple(column_result) == expected_right, multiply.__name__

    row_result = vec_out(*left) * m
    assert type(row_result) is vec_in
    assert tuple(row_result) == expected_left


@pytest.mark.parametrize("matrix", [glm.mat2, glm.mat3, glm.mat4, glm.dmat2, glm.dmat3, glm.dmat4])
def test_determinant_and_inverse_of_nondiagonal_matrix(matrix):
    size = len(matrix())
    diagonal = (2, -4, 0.5, 8)[:size]
    # The upper triangular matrix has one off-diagonal entry. Its inverse
    # has reciprocal diagonal entries and a (0, 1) entry of -3 / (2 * -4).
    values = [diagonal[row] if column == row else 0
              for column, row in product(range(size), repeat=2)]
    values[size] = 3
    m = matrix(*values)
    expected_inverse = [1 / diagonal[row] if column == row else 0
                        for column, row in product(range(size), repeat=2)]
    expected_inverse[size] = 0.375

    assert glm.determinant(m) == math.prod(diagonal)
    inverse = glm.inverse(m)
    assert type(inverse) is matrix
    assert tuple(value for col in inverse for value in col) == pytest.approx(expected_inverse)
    assert (m @ inverse).to_tuple() == matrix().to_tuple()
    assert (inverse @ m).to_tuple() == matrix().to_tuple()

    singular = matrix(*(0 if i == 0 else value for i, value in enumerate(values)))
    assert glm.determinant(singular) == 0


@pytest.mark.parametrize(
    "pack, unpack, values, fields, format_code, scale",
    [
        pytest.param(glm.packUnorm2x16, glm.unpackUnorm2x16, (-0.25, 1.25), (0, 65535), "H", 65535, id="unorm16-clamp"),
        pytest.param(glm.packUnorm2x16, glm.unpackUnorm2x16, (0.25, 0.75), (16384, 49151), "H", 65535, id="unorm16-quantize"),
        pytest.param(glm.packSnorm2x16, glm.unpackSnorm2x16, (-2, 0.5), (-32767, 16384), "h", 32767, id="snorm16"),
        pytest.param(
            glm.packSnorm2x16, glm.unpackSnorm2x16, (0.5, -2), (16384, -32767), "h", 32767,
            id="snorm16-high-bit",
        ),
        pytest.param(glm.packUnorm4x8, glm.unpackUnorm4x8, (-1, 0.25, 0.75, 2), (0, 64, 191, 255), "B", 255, id="unorm8"),
        pytest.param(glm.packSnorm4x8, glm.unpackSnorm4x8, (-2, -0.25, 0.75, 2), (-127, -32, 95, 127), "b", 127, id="snorm8"),
        pytest.param(
            glm.packSnorm4x8, glm.unpackSnorm4x8, (2, -0.25, 0.75, -2), (127, -32, 95, -127), "b", 127,
            id="snorm8-high-bit",
        ),
    ],
)
def test_normalized_packing_clamps_rounds_and_preserves_channel_order(
    pack, unpack, values, fields, format_code, scale
):
    vector = getattr(glm, f"vec{len(values)}")
    expected, = struct.unpack("=I", struct.pack(f"={len(fields)}{format_code}", *fields))
    assert pack(vector(*values)) == expected
    assert tuple(unpack(expected)) == pytest.approx(tuple(field / scale for field in fields))


@pytest.mark.parametrize("values", [(1.5, -2.0), (-0.0, 65504.0), (2**-24, -(2**-14))])
def test_half_float_packing_matches_ieee_binary16(values):
    encoded = struct.pack("=2e", *values)
    expected, = struct.unpack("=I", encoded)

    assert glm.packHalf2x16(glm.vec2(*values)) == expected
    assert struct.pack("=2e", *glm.unpackHalf2x16(expected)) == encoded


@pytest.mark.parametrize("vector", [glm.vec4, glm.dvec4])
def test_srgb_conversion_across_transfer_curve_and_preserves_alpha(vector):
    linear = (0.002, 0.18, 1, 0.37)
    srgb = (0.02584, 0.46135612950044164, 1, 0.37)
    encoded = glm.convertLinearToSRGB(vector(*linear))
    decoded = glm.convertSRGBToLinear(vector(*srgb))

    assert type(encoded) is type(decoded) is vector
    # GLM approximates the sRGB encoding exponent with 0.41666.
    assert tuple(encoded)[:3] == pytest.approx(srgb[:3], abs=1e-5)
    assert tuple(decoded)[:3] == pytest.approx(linear[:3])
    assert encoded.a == vector(*linear).a
    assert decoded.a == vector(*srgb).a


@pytest.mark.parametrize(
    "generate, on_boundary",
    [
        pytest.param(glm.circularRand, True, id="circle"),
        pytest.param(glm.diskRand, False, id="disk"),
        pytest.param(glm.sphericalRand, True, id="sphere"),
        pytest.param(glm.ballRand, False, id="ball"),
    ],
)
def test_random_points_respect_geometric_bounds(generate, on_boundary):
    radius = 3.5
    for _ in range(16):
        distance = math.hypot(*generate(radius))
        assert math.isfinite(distance)
        assert distance <= radius + 2e-6
        if on_boundary:
            assert distance == pytest.approx(radius)
