"""Graphics workflows using transforms, projections, and quaternion rotations."""

import math

import pytest

from pyglm import glm


PRECISIONS = pytest.mark.parametrize("prefix", ["", "d"], ids=["f32", "f64"])


@pytest.mark.parametrize(
    "suffix, direction, near_depth",
    [
        ("", -1, -1), ("LH", 1, -1), ("RH", -1, -1), ("NO", -1, -1), ("ZO", -1, 0),
        ("LH_NO", 1, -1), ("LH_ZO", 1, 0), ("RH_NO", -1, -1), ("RH_ZO", -1, 0),
    ],
)
@pytest.mark.parametrize("family", ["ortho", "frustum", "perspective", "perspectiveFov"])
def test_projection_maps_frustum_corners_to_clip_boundaries(family, suffix, direction, near_depth):
    near, far = 2, 14
    if family in ("ortho", "frustum"):
        left, right, bottom, top = -2, 5, -1, 3
        args = (left, right, bottom, top, near, far)
    else:
        # A 90 degree vertical field of view means y spans [-near, near].
        left, right, bottom, top = -2 * near, 2 * near, -near, near
        if family == "perspective":
            args = (math.pi / 2, 2, near, far)
        else:
            args = (math.pi / 2, 800, 400, near, far)

    projection = getattr(glm, family + suffix)(*args)
    assert type(projection) is glm.mat4
    for distance, depth in ((near, near_depth), (far, 1)):
        ratio = 1 if family == "ortho" else distance / near
        for x, y, ndc_x, ndc_y in ((left, bottom, -1, -1), (right, top, 1, 1)):
            clip = projection @ glm.vec4(x * ratio, y * ratio, direction * distance, 1)
            assert clip.w == pytest.approx(1 if family == "ortho" else distance)
            assert (clip.x / clip.w, clip.y / clip.w, clip.z / clip.w) == pytest.approx(
                (ndc_x, ndc_y, depth), abs=2e-6
            )


@pytest.mark.parametrize(
    "perspective, direction",
    [(glm.infinitePerspective, -1), (glm.infinitePerspectiveRH, -1), (glm.infinitePerspectiveLH, 1)],
    ids=["default", "right-handed", "left-handed"],
)
def test_infinite_perspective_depth_approaches_far_boundary(perspective, direction):
    near = 2
    projection = perspective(math.pi / 2, 2, near)
    for distance in (near, 4 * near, 1000 * near):
        clip = projection @ glm.vec4(distance, -distance, direction * distance, 1)
        assert clip.w == pytest.approx(distance)
        assert (clip.x / clip.w, clip.y / clip.w, clip.z / clip.w) == pytest.approx(
            (0.5, -1, 1 - 2 * near / distance)
        )


@pytest.mark.parametrize(
    "project, unproject, perspective",
    [
        (glm.project, glm.unProject, glm.perspective),
        (glm.projectNO, glm.unProjectNO, glm.perspectiveRH_NO),
        (glm.projectZO, glm.unProjectZO, glm.perspectiveRH_ZO),
    ],
    ids=["default", "negative-one-to-one", "zero-to-one"],
)
@PRECISIONS
def test_project_and_unproject_with_offset_viewport(prefix, project, unproject, perspective):
    vec3, vec4 = getattr(glm, f"{prefix}vec3"), getattr(glm, f"{prefix}vec4")
    mat4 = getattr(glm, f"{prefix}mat4")
    model_view = glm.scale(glm.translate(vec3(1, -2, -4)), vec3(2, 3, 1))
    projection = mat4(perspective(math.pi / 2, 2, 1, 9))
    viewport = vec4(20, 30, 800, 400)

    for position, window in (
        ((0.5, 1, 0), (520, 280, 0.84375)),
        ((-1.5, 0, 2), (220, 30, 0.5625)),
    ):
        screen = project(vec3(*position), model_view, projection, viewport)
        assert type(screen) is vec3
        assert tuple(screen) == pytest.approx(window, abs=1e-5)

        point = unproject(vec3(*window), model_view, projection, viewport)
        assert type(point) is vec3
        assert tuple(point) == pytest.approx(position, abs=2e-6)


@PRECISIONS
@pytest.mark.parametrize(
    "look_at, direction", [(glm.lookAt, -1), (glm.lookAtRH, -1), (glm.lookAtLH, 1)],
    ids=["default", "right-handed", "left-handed"],
)
def test_look_at_places_eye_and_orients_camera_basis(prefix, look_at, direction):
    vec3, vec4 = getattr(glm, f"{prefix}vec3"), getattr(glm, f"{prefix}vec4")
    eye, target, up = vec3(3, -2, 7), vec3(7, -2, 7), vec3(0, 1, 0)
    view = look_at(eye, target, up)
    assert type(view) is getattr(glm, f"{prefix}mat4")

    assert tuple(view @ vec4(eye, 1)) == pytest.approx((0, 0, 0, 1))
    assert tuple(view @ vec4(target, 1)) == pytest.approx((0, 0, direction * 4, 1))
    assert tuple(view @ vec4(up, 0)) == pytest.approx((0, 1, 0, 0))
    assert tuple(view @ vec4(0, 0, -direction, 0)) == pytest.approx((1, 0, 0, 0))


@PRECISIONS
def test_model_transform_distinguishes_points_and_directions(prefix):
    vec3, vec4 = getattr(glm, f"{prefix}vec3"), getattr(glm, f"{prefix}vec4")
    moved = glm.translate(vec3(4, -2, 5))
    turned = glm.rotate(moved, math.pi / 2, vec3(0, 0, 1))
    model = glm.scale(turned, vec3(2, 3, 4))
    point, direction = vec4(1, -2, 3, 1), vec4(1, -2, 3, 0)

    assert tuple(model @ point) == pytest.approx((10, 0, 17, 1), abs=2e-6)
    assert tuple(model @ direction) == pytest.approx((6, 2, 12, 0), abs=2e-6)

    inverse = glm.affineInverse(model)
    # The inverse operates on independently calculated world coordinates.
    assert tuple(inverse @ vec4(10, 0, 17, 1)) == pytest.approx(tuple(point), abs=2e-6)
    normal_matrix = glm.inverseTranspose(getattr(glm, f"{prefix}mat3")(model))
    assert tuple(normal_matrix @ vec3(1, 1, 1)) == pytest.approx((-1 / 3, 1 / 2, 1 / 4))


@PRECISIONS
@pytest.mark.parametrize("count", [0, 1, 3], ids=["empty", "single", "multiple"])
def test_batched_affine_transform_handles_points_and_directions(prefix, count):
    vec4 = getattr(glm, f"{prefix}vec4")
    mat4 = getattr(glm, f"{prefix}mat4")
    model = mat4(2, 0, 0, 0, 0, 3, 0, 0, 0, 0, 4, 0, 5, 6, 7, 1)
    coordinates = ((1, -2, 3, 1), (1, -2, 3, 0), (-3, 4, 0, 1))[:count]
    expected = ((7, 0, 19, 1), (2, -6, 12, 0), (-1, 18, 7, 1))[:count]
    batch = glm.array.zeros(count, vec4)
    for i, point in enumerate(coordinates):
        batch[i] = vec4(*point)

    for result in (model * batch, model @ batch):
        assert type(result) is glm.array
        assert result.element_type is vec4
        assert tuple(tuple(value) for value in result) == expected
    assert tuple(tuple(value) for value in batch) == coordinates


@PRECISIONS
def test_2d_transform_composition(prefix):
    vec2, vec3 = getattr(glm, f"{prefix}vec2"), getattr(glm, f"{prefix}vec3")
    moved = glm.translate(vec2(5, -2))
    turned = glm.rotate(moved, math.pi / 2)
    model = glm.scale(turned, vec2(2, 3))
    assert tuple(model @ vec3(2, -1, 1)) == pytest.approx((8, 2, 1), abs=2e-6)
    assert tuple(model @ vec3(2, -1, 0)) == pytest.approx((3, 4, 0), abs=2e-6)


@PRECISIONS
def test_decompose_recovers_translation_rotation_and_scale(prefix):
    vec3, vec4 = getattr(glm, f"{prefix}vec3"), getattr(glm, f"{prefix}vec4")
    quat = getattr(glm, f"{prefix}quat")
    transform = glm.translate(vec3(4, -2, 5))
    transform = glm.rotate(transform, math.pi / 2, vec3(0, 0, 1))
    transform = glm.scale(transform, vec3(2, 3, 4))
    scale, orientation, translation, skew, perspective = vec3(), quat(), vec3(), vec3(), vec4()

    assert glm.decompose(transform, scale, orientation, translation, skew, perspective) is True
    assert tuple(scale) == pytest.approx((2, 3, 4))
    assert tuple(translation) == pytest.approx((4, -2, 5))
    assert tuple(skew) == pytest.approx((0, 0, 0), abs=2e-6)
    assert tuple(perspective) == pytest.approx((0, 0, 0, 1))
    assert tuple(orientation * vec3(1, 0, 0)) == pytest.approx((0, 1, 0), abs=2e-6)

    singular = glm.scale(vec3(1, 0, 1))
    assert glm.decompose(singular, scale, orientation, translation, skew, perspective) is False


@PRECISIONS
@pytest.mark.parametrize(
    "linear_columns, expected_skew, reflected",
    [
        pytest.param(((2, 0, 0), (1.5, 3, 0), (-1, 2, 4)), (0.5, -0.25, 0.5), False, id="shear"),
        pytest.param(((-2, 0, 0), (0, 3, 0), (0, 0, 4)), (0, 0, 0), True, id="reflection"),
    ],
)
def test_decompose_reconstructs_affine_shear_and_reflection(prefix, linear_columns, expected_skew, reflected):
    vec3, vec4 = getattr(glm, f"{prefix}vec3"), getattr(glm, f"{prefix}vec4")
    quat = getattr(glm, f"{prefix}quat")
    mat4 = getattr(glm, f"{prefix}mat4")
    columns = tuple((*col, 0) for col in linear_columns) + ((4, -2, 5, 1),)
    original = mat4(*(value for col in columns for value in col))
    scale, orientation, translation, skew, perspective = vec3(), quat(), vec3(), vec3(), vec4()

    assert glm.decompose(original, scale, orientation, translation, skew, perspective) is True
    assert math.prod(scale) == pytest.approx(-24 if reflected else 24)
    assert tuple(skew) == pytest.approx(expected_skew, abs=2e-6)
    assert tuple(perspective) == pytest.approx((0, 0, 0, 1))

    # Undo the decomposition in scale, shear, and rotation order for each basis vector.
    basis = (
        vec3(scale.x, 0, 0),
        vec3(skew.z * scale.y, scale.y, 0),
        vec3(skew.y * scale.z, skew.x * scale.z, scale.z),
    )
    for axis, expected in zip(basis, linear_columns):
        assert tuple(orientation * axis) == pytest.approx(expected, abs=2e-6)
    assert tuple(translation) == pytest.approx(columns[-1][:3])


@PRECISIONS
def test_quaternion_composition_casts_and_inverse(prefix):
    vec3, vec4 = getattr(glm, f"{prefix}vec3"), getattr(glm, f"{prefix}vec4")
    quat = getattr(glm, f"{prefix}quat")
    x = glm.angleAxis(math.pi / 2, vec3(1, 0, 0))
    z = glm.angleAxis(math.pi / 2, vec3(0, 0, 1))
    point = vec3(1, 2, 3)
    rotation = z * x
    assert type(rotation) is quat
    assert tuple(rotation * point) == pytest.approx((3, 1, 2), abs=2e-6)
    assert tuple((x * z) * point) == pytest.approx((-2, -3, 1), abs=2e-6)
    assert tuple(glm.inverse(rotation) * vec3(3, 1, 2)) == pytest.approx(tuple(point))

    matrix3, matrix4 = glm.mat3_cast(rotation), glm.mat4_cast(rotation)
    assert tuple(matrix3 @ point) == pytest.approx((3, 1, 2), abs=2e-6)
    assert tuple(matrix4 @ vec4(point, 1)) == pytest.approx((3, 1, 2, 1), abs=2e-6)
    for matrix in (matrix3, matrix4):
        restored = glm.quat_cast(matrix)
        assert type(restored) is quat
        # Both quaternion signs represent the same rotation.
        assert tuple(restored * point) == pytest.approx((3, 1, 2), abs=2e-6)


@PRECISIONS
@pytest.mark.parametrize(
    "start, end, fraction, expected",
    [
        (0, math.pi / 2, 0, 0),
        (0, math.pi / 2, 1, math.pi / 2),
        (0, math.pi / 2, 0.25, math.pi / 8),
        (math.pi / 2, 0, 0.5, math.pi / 4),
        (0, -3 * math.pi / 2, 0.5, math.pi / 4),
        (math.pi / 3, math.pi / 3, 0.5, math.pi / 3),
        (math.pi / 3, math.pi / 3 + 1e-5, 0.5, math.pi / 3 + 0.5e-5),
    ],
    ids=["start", "end", "quarter", "reverse", "shortest-arc", "identical", "nearly-identical"],
)
def test_quaternion_slerp_interpolates_rotation(prefix, start, end, fraction, expected):
    vec3 = getattr(glm, f"{prefix}vec3")
    axis = vec3(0, 0, 1)
    result = glm.slerp(glm.angleAxis(start, axis), glm.angleAxis(end, axis), fraction)

    assert type(result) is getattr(glm, f"{prefix}quat")
    assert glm.length(result) == pytest.approx(1)
    assert tuple(result * vec3(1, 0, 0)) == pytest.approx(
        (math.cos(expected), math.sin(expected), 0), abs=2e-6
    )


@PRECISIONS
@pytest.mark.parametrize(
    "orientation, forward", [(glm.quatLookAtRH, -1), (glm.quatLookAtLH, 1)],
    ids=["right-handed", "left-handed"],
)
def test_quaternion_look_at_rotates_local_forward(prefix, orientation, forward):
    vec3 = getattr(glm, f"{prefix}vec3")
    direction, up = vec3(1, 0, 0), vec3(0, 1, 0)
    result = orientation(direction, up)

    assert tuple(result * vec3(0, 0, forward)) == pytest.approx(tuple(direction), abs=2e-6)
    assert tuple(result * vec3(0, 1, 0)) == pytest.approx(tuple(up), abs=2e-6)
