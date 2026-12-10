"""Check the same PyGLM calls with mypy and with the installed extension."""

from __future__ import annotations

import ast
import ctypes
import os
import sys
import warnings
from importlib.metadata import distribution
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Literal, Union, get_args, get_origin

import pytest

import glm as legacy_glm
import pyglm
from pyglm import glm, glm_typing
from pyglm import typing as typing_alias

if TYPE_CHECKING:
    from typing_extensions import assert_type
else:

    def assert_type(value: object, expected: object) -> None:
        """Check exact runtime types, including the contents of lists and tuples."""
        origin = get_origin(expected)
        args = get_args(expected)
        if origin is Literal:
            assert type(value) is type(args[0]) and value == args[0]
            return

        assert type(value) is (origin or expected), (value, type(value), expected)
        if isinstance(value, list) or (isinstance(value, tuple) and args[-1:] == (Ellipsis,)):
            for item in value:
                assert_type(item, args[0])
        elif isinstance(value, tuple) and args:
            assert len(value) == len(args)
            for item, item_type in zip(value, args):
                assert_type(item, item_type)


def test_mypy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Running mypy in-process also works on Pyodide, where subprocess is unavailable.
    from mypy import api

    # Resolve imports from the test environment's installed wheel.
    source = Path(__file__).resolve()
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MYPYPATH", raising=False)
    stdout, stderr, status = api.run([
        "--strict",
        "--python-executable", sys.executable,
        "--config-file=",
        "--cache-dir", os.devnull,
        str(source),
    ])
    assert status == 0, stdout + stderr


def stub_exports(stub: Path) -> set[str]:
    tree = ast.parse(stub.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__all__" for target in node.targets
        ):
            return set(ast.literal_eval(node.value))
    pytest.fail(f"{stub} has no __all__")


def test_installed_exports() -> None:
    installed = Path(str(distribution("pyglm").locate_file("")))
    exports = stub_exports(installed / "pyglm-stubs/glm.pyi")
    for module in (glm, legacy_glm):
        missing = exports.difference(dir(module))
        assert not missing, (module.__name__, sorted(missing))
    unstubbed = {name for name in dir(glm) if not name.startswith("_")} - exports
    assert not unstubbed, sorted(unstubbed)
    for name in sorted(exports):
        assert getattr(legacy_glm, name) is getattr(glm, name), name

    typing_exports = stub_exports(installed / "pyglm-stubs/glm_typing.pyi")
    assert typing_exports == set(glm_typing.__all__)
    missing = typing_exports.difference(dir(glm_typing))
    assert not missing, sorted(missing)
    assert (installed / "glm/py.typed").is_file()


def test_imports_and_aliases() -> None:
    assert_type(pyglm.__version__, str)
    assert_type(glm.__version__, str)
    assert_type(legacy_glm.__version__, str)
    assert pyglm.__version__ == glm.__version__ == legacy_glm.__version__

    assert pyglm.typing is typing_alias is glm_typing
    assert legacy_glm.glm_typing is legacy_glm.typing is glm_typing
    assert legacy_glm.vec3 is glm.vec3 is glm.f32vec3
    assert glm.mat4 is glm.mat4x4
    assert glm_typing.F32Vec1 is glm.vec1
    assert glm.float32 is ctypes.c_float

    assert_type(legacy_glm.vec3(1, 2, 3), glm.vec3)
    assert_type(legacy_glm.dot((1, 2), (3, 4)), float)
    assert_type(glm.f32vec3(1, 2, 3), glm.vec3)
    assert_type(glm.mat4(), glm.mat4x4)
    assert_type(glm.f64mat3(), glm.dmat3x3)
    assert_type(glm.f64quat(), glm.dquat)
    assert_type(glm.float32(0.5).value, float)

    assert_type(glm.license, str)
    assert_type(legacy_glm.version, str)
    assert glm.__version__ in glm.version
    assert_type(glm.c_bool(True), ctypes.c_bool)
    assert_type(glm.c_float(0.5), ctypes.c_float)
    assert_type(legacy_glm.c_double(0.5), ctypes.c_double)


def test_vector_construction_and_components() -> None:
    assert_type(glm.vec1(2), glm.vec1)
    assert_type(glm.vec2((1, 2)), glm.vec2)
    assert_type(glm.vec3(glm.ivec3(1, 2, 3)), glm.vec3)
    assert_type(glm.vec4(glm.vec3(1, 2, 3), 4), glm.vec4)
    assert_type(glm.vec4(1, (2, 3, 4)), glm.vec4)
    assert_type(glm.vec4(glm.vec2(1, 2), glm.vec2(3, 4)), glm.vec4)
    assert_type(glm.vec4(1, glm.vec2(2, 3), 4), glm.vec4)
    assert_type(glm.dvec4(1, 2, glm.dvec2(3, 4)), glm.dvec4)
    assert_type(glm.dvec4(glm.dvec2(1, 2), 3, 4), glm.dvec4)
    assert_type(glm.dvec4((1, 2, 3, 4)), glm.dvec4)
    assert_type(glm.i64vec2(1).x, int)
    assert_type(glm.i16vec3(1)[0], int)
    assert_type(glm.u8vec4(1)[0], int)
    assert_type(glm.u16vec1(1).x, int)
    assert_type(glm.bvec2(True, False).y, bool)

    vec = glm.vec3(1, 2, 3)
    assert_type(vec.__len__(), Literal[3])
    assert_type(vec.x, float)
    assert_type(vec[0], float)
    assert_type(next(iter(vec)), float)
    assert_type(vec.to_tuple(), tuple[float, float, float])
    assert_type(vec.to_list(), list[float])
    assert_type(vec.to_bytes(), bytes)
    assert_type(glm.vec3.from_bytes(vec.to_bytes()), glm.vec3)
    vec[0] = 4
    assert vec.x == 4


def test_vector_swizzles_and_operators() -> None:
    vec = glm.vec3(1, 2, 3)
    assert_type(vec.yx, glm.vec2)
    assert_type(vec.zyx, glm.vec3)
    assert_type(glm.dvec4(1).wzyx, glm.dvec4)
    assert_type(glm.ivec3(1).xz, glm.ivec2)
    assert_type(glm.bvec3(True).zy, glm.bvec2)

    vec.xy = (4, 5)
    assert vec.to_tuple() == (4.0, 5.0, 3.0)
    assert_type(vec + (1, 2, 3), glm.vec3)
    assert_type(2 * vec, glm.vec3)
    assert_type(-vec, glm.vec3)
    assert_type(vec / 2, glm.vec3)
    assert_type(glm.dvec2(2) + glm.dvec2(3), glm.dvec2)
    assert_type(glm.ivec2(6) & glm.ivec2(3), glm.ivec2)
    assert_type(glm.ivec3(1) << 1, glm.ivec3)
    assert_type(glm.bvec2(True) == glm.bvec2(False), bool)
    vec += 1
    assert_type(vec, glm.vec3)


def test_vector_component_aliases() -> None:
    color = glm.vec4(1, 2, 3, 4)
    assert_type(color.r, float)
    assert_type(color.g, float)
    assert_type(color.b, float)
    assert_type(color.a, float)
    assert_type(color.s, float)
    assert_type(color.t, float)
    assert_type(color.q, float)
    assert_type(color.p, float)
    assert (color.r, color.g, color.b, color.a) == color.to_tuple()
    assert (color.s, color.t, color.q, color.p) == color.to_tuple()

    color.a = 5
    color.q = 6
    assert color.to_tuple() == (1, 2, 6, 5)
    assert_type(glm.i64vec1(1).r, int)
    assert_type(glm.bvec2(True, False).t, bool)
    with pytest.raises(AttributeError):
        glm.vec2().b  # type: ignore[attr-defined]


def test_vector_swizzle_aliases() -> None:
    color = glm.vec4(1, 2, 3, 4)
    assert_type(color.rgb, glm.vec3)
    assert_type(color.bgra, glm.vec4)
    assert_type(color.rtpq, glm.vec4)
    assert color.rgb.to_tuple() == (1, 2, 3)
    assert color.bgra.to_tuple() == (3, 2, 1, 4)
    assert color.rtpq.to_tuple() == (1, 2, 4, 3)

    color.bgr = (7, 8, 9)
    color.rr = glm.vec2(10, 11)
    assert color.to_tuple() == (11, 8, 7, 4)
    pair = glm.dvec2(1, 2)
    assert_type(pair.xxyy, glm.dvec4)
    pair.gr = 3
    assert pair.to_tuple() == (3, 3)

    assert_type(glm.u8vec1(5).rxss, glm.u8vec4)
    assert glm.u8vec1(5).rxss.to_tuple() == (5, 5, 5, 5)
    assert_type(glm.bvec3(True, False, True).bgr, glm.bvec3)
    with pytest.raises(AttributeError):
        pair.rgb  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        color.rgbaa  # type: ignore[attr-defined]


def test_matrix_column_swizzle_aliases() -> None:
    matrix = glm.imat2x3(1, 2, 3, 4, 5, 6)
    column = matrix[0]
    assert_type(column.q, int)
    assert_type(column.qrgt, glm.ivec4)
    assert column.qrgt.to_tuple() == (3, 1, 2, 2)
    column.gb = (7, 8)
    column.r = 9
    assert matrix[0].to_tuple() == (9, 7, 8)


def test_matrix_indexing_and_views() -> None:
    matrix = glm.mat3x2(1, 2, 3, 4, 5, 6)
    assert_type(matrix.length(), Literal[3])
    assert_type(matrix[0, 1], float)
    assert_type(matrix[1], glm.mvec2)
    assert_type(next(iter(matrix)), glm.mvec2)
    assert_type(matrix.to_list(), list[list[float]])
    assert_type(matrix.to_tuple(), tuple[tuple[float, float], tuple[float, float], tuple[float, float]])
    assert_type(glm.mat3x2.from_bytes(matrix.to_bytes()), glm.mat3x2)

    column = matrix[1]
    assert_type(column.x, float)
    assert_type(column.to_tuple(), tuple[float, float])
    column.x = 7.0
    assert matrix[1, 0] == 7.0
    matrix[1] = glm.vec2(8, 9)
    assert column.to_tuple() == (8.0, 9.0)

    assert_type(glm.dmat2x3()[0], glm.dmvec3)
    assert_type(glm.imat2x3()[0], glm.imvec3)
    assert_type(glm.umat4()[0], glm.umvec4)
    assert_type(glm.imat2()[0, 0], int)


def test_matrix_functions_and_operators() -> None:
    matrix = glm.mat3x2(1, 2, 3, 4, 5, 6)
    assert_type(matrix + matrix, glm.mat3x2)
    assert_type(matrix * glm.vec3(1), glm.vec2)
    assert_type(matrix @ glm.mat3(1), glm.mat3x2)
    assert_type(matrix * glm.mat2x3(1), glm.mat2x2)
    assert_type(matrix @ glm.mat4x3(1), glm.mat4x2)
    assert_type(2 * matrix, glm.mat3x2)
    assert_type(glm.vec2(1) * matrix, glm.vec3)
    assert_type((1, 1) @ matrix, glm.vec3)
    assert_type(glm.transpose(matrix), glm.mat2x3)
    assert_type(glm.transpose(glm.dmat4x2()), glm.dmat2x4)
    assert_type(glm.transpose(glm.imat2x4()), glm.imat4x2)
    assert_type(glm.transpose(glm.umat3x4()), glm.umat4x3)
    assert_type(glm.row(matrix, 0), glm.vec3)
    assert_type(glm.row(matrix, 0, (1, 2, 3)), glm.mat3x2)
    assert_type(glm.column(matrix, 0), glm.vec2)
    assert_type(glm.column(matrix, 0, (1, 2)), glm.mat3x2)
    assert_type(glm.identity(glm.mat4), glm.mat4x4)
    assert_type(glm.inverse(glm.dmat3(1)), glm.dmat3x3)
    assert_type(glm.determinant(glm.mat2(1)), float)
    matrix *= 2
    matrix @= glm.mat3(1)
    assert_type(matrix, glm.mat3x2)


def test_geometry_and_scalar_overloads() -> None:
    assert_type(glm.normalize((3, 4)), glm.vec2)
    assert_type(glm.normalize(glm.vec3(1, 2, 3)), glm.vec3)
    assert_type(glm.normalize(glm.dvec4(1)), glm.dvec4)
    assert_type(glm.normalize(glm.mat3(1)[0]), glm.vec3)
    assert_type(glm.normalize(glm.dmat3(1)[0]), glm.dvec3)
    assert_type(glm.cross((1, 0, 0), (0, 1, 0)), glm.vec3)
    untyped_cross = glm.cross((0.1, 0, 0), (0, 1, 0))
    if TYPE_CHECKING:
        assert_type(untyped_cross, Union[glm.vec3, glm.dvec3])
    else:
        assert_type(untyped_cross, glm.vec3)
    assert_type(glm.cross(glm.dvec3(1, 0, 0), glm.dvec3(0, 1, 0)), glm.dvec3)
    assert_type(glm.cross((0.1, 0, 0), glm.dvec3(0, 1, 0)), glm.dvec3)
    assert_type(glm.cross(glm.vec3(0, 1, 0), (0.1, 0, 0)), glm.vec3)
    assert_type(glm.dot(glm.dvec2(1, 2), glm.dvec2(3, 4)), float)
    assert_type(glm.length(glm.vec2(3, 4)), float)
    assert_type(glm.distance((1, 2, 3), (3, 4, 5)), float)
    assert_type(glm.radians(90), float)
    assert_type(glm.radians(glm.dvec2(90, 180)), glm.dvec2)
    assert_type(glm.mix(1, 3, 0.5), float)
    assert_type(glm.mix(glm.dvec2(1), glm.dvec2(3), 0.5), glm.dvec2)
    assert_type(glm.clamp(glm.ivec3(-1, 0, 1), 0, 1), glm.ivec3)
    assert_type(glm.isnan(float("nan")), bool)
    assert_type(glm.isinf(float("inf")), bool)
    assert glm.isnan(0.0) is False
    assert glm.isinf(0.0) is False
    assert_type(glm.isnan(glm.dvec2(float("nan"), 0)), glm.bvec2)
    assert_type(glm.all(glm.bvec2(True, False)), bool)
    assert_type(glm.epsilonEqual(1, 1, 0.01), bool)
    assert_type(glm.epsilonEqual(glm.vec3(1), glm.vec3(1), 0.01), glm.bvec3)


def test_packing_integer_and_output_parameter_overloads() -> None:
    assert_type(glm.bitCount(7), int)
    assert_type(glm.bitCount(glm.uvec2(1, 7)), glm.ivec2)
    assert_type(glm.bitfieldExtract(glm.u8vec3(15), 1, 2), glm.u8vec3)
    assert_type(glm.frexp(8), tuple[float, int])
    exponents = glm.ivec2()
    assert_type(glm.frexp(glm.dvec2(2, 8), exponents), glm.dvec2)
    assert exponents.to_tuple() == (2, 4)
    assert_type(glm.modf(1.25), tuple[float, float])
    whole = glm.vec2()
    assert_type(glm.modf((1.25, 2.5), whole), glm.vec2)
    assert whole.to_tuple() == (1.0, 2.0)
    assert_type(glm.modf(glm.dvec3(2.5), glm.dvec3()), glm.dvec3)

    packed = glm.packHalf2x16((0.5, 1.0))
    assert_type(packed, int)
    assert_type(glm.unpackHalf2x16(packed), glm.vec2)
    assert_type(glm.packUnorm4x8(glm.vec4(0.5)), int)
    assert_type(glm.unpackUnorm4x8(0), glm.vec4)


def test_compatibility_functions() -> None:
    assert_type(glm.atan2(1), float)
    assert_type(legacy_glm.atan2(1, 2), float)
    assert_type(glm.atan2((1, 2), glm.vec2(2)), glm.vec2)
    double_column = glm.dmat2(1)[0]
    assert_type(glm.atan(double_column), glm.dvec2)
    assert_type(glm.atan2(double_column), glm.dvec2)
    assert_type(glm.atan2(double_column, glm.dvec2(1)), glm.dvec2)
    assert_type(glm.atan2(glm.dvec2(1), (1, 2)), glm.dvec2)
    assert_type(glm.atan2((1, 2), glm.dvec2(1)), glm.dvec2)
    assert_type(glm.atan2(glm.dvec4(1), glm.dvec4(2)), glm.dvec4)

    assert_type(glm.isfinite(float("inf")), bool)
    assert_type(glm.isfinite((0,)), glm.bvec1)
    assert_type(glm.isfinite(double_column), glm.bvec2)
    assert_type(glm.isfinite(glm.dvec3(1)), glm.bvec3)
    assert_type(glm.isfinite(glm.vec4(1)), glm.bvec4)
    assert glm.isfinite((float("nan"), 1)).to_tuple() == (False, True)

    assert_type(glm.saturate(2), float)
    assert_type(glm.saturate((-1, 2)), glm.vec2)
    assert_type(glm.saturate(glm.mat3(1)[0]), glm.vec3)
    assert_type(glm.saturate(glm.vec4(2)), glm.vec4)
    assert_type(glm.saturate(double_column), glm.dvec2)
    assert_type(glm.saturate(glm.dvec3(2)), glm.dvec3)
    assert_type(glm.saturate(glm.dvec4(2)), glm.dvec4)
    assert glm.saturate((-1, 2)).to_tuple() == (0.0, 1.0)


def test_packing_and_component_conversions() -> None:
    assert_type(glm.packUnorm1x8(0.5), int)
    assert_type(glm.packUnorm2x3_1x2((0.25, 0.5, 1)), int)
    assert_type(glm.packUnorm3x5_1x1(glm.vec4(0.5)), int)
    assert_type(glm.unpackHalf4x16(0), glm.vec4)
    assert_type(glm.unpackHalf4x16(0.0), glm.vec4)

    rotation = glm.quat(1, 2, 3, 4)
    components = glm.quat_to_vec4(rotation)
    assert_type(components, glm.vec4)
    assert components.to_tuple() == (2.0, 3.0, 4.0, 1.0)
    assert_type(glm.vec4_to_quat(components), glm.quat)
    assert glm.vec4_to_quat(components) == rotation

    double_rotation = glm.dquat(1, 2, 3, 4)
    double_components = glm.quat_to_vec4(double_rotation)
    assert_type(double_components, glm.dvec4)
    assert_type(glm.vec4_to_quat(double_components), glm.dquat)
    assert glm.vec4_to_quat(double_components) == double_rotation


def test_remainder_and_warning_control() -> None:
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=r"glm\.mod is deprecated", category=DeprecationWarning)
        assert glm.mod(5, 2) == 1
        assert glm.mod(5, glm.ivec2(2)) == glm.ivec2(1)
        assert legacy_glm.mod("%s", "value") == "value"

    silence: Callable[[int], None] = glm.silence
    with pytest.raises(ValueError):
        silence(7)
    with pytest.raises(TypeError):
        glm.silence("0")  # type: ignore[arg-type]


def test_rejected_compatibility_and_conversion_arguments() -> None:
    with pytest.raises(TypeError):
        glm.atan2(glm.dvec2(1), glm.vec2(1, 2))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.isfinite(glm.quat())  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.saturate(glm.vec1(1))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.packUnorm1x8(1j)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        glm.packUnorm2x3_1x2(glm.dvec3(1))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        glm.packUnorm3x5_1x1(glm.vec3(1))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        glm.unpackHalf4x16("0")  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        glm.quat_to_vec4((1, 0, 0, 0))  # type: ignore[call-overload]
    matrix = glm.mat4(1)
    with pytest.raises(TypeError):
        glm.vec4_to_quat(matrix[0])  # type: ignore[call-overload]


def test_quaternions_and_transforms() -> None:
    rotation = glm.angleAxis(1, (0, 0, 1))
    double_rotation = glm.angleAxis(1, glm.dvec3(0, 0, 1))
    assert_type(rotation, glm.quat)
    assert_type(double_rotation, glm.dquat)
    assert_type(rotation.w, float)
    assert_type(rotation[0], float)
    assert_type(rotation.to_tuple(), tuple[float, float, float, float])
    assert_type(glm.quat.from_bytes(rotation.to_bytes()), glm.quat)
    assert_type(rotation * glm.vec3(1, 0, 0), glm.vec3)
    assert_type(double_rotation * glm.dquat(), glm.dquat)
    assert_type(glm.normalize(double_rotation), glm.dquat)
    assert_type(glm.slerp(glm.quat(), rotation, 0.5), glm.quat)
    assert_type(glm.slerp(glm.dquat(), double_rotation, 0.5), glm.dquat)
    assert_type(glm.mat3_cast(rotation), glm.mat3x3)
    double_matrix = glm.mat3_cast(double_rotation)
    assert_type(double_matrix, glm.dmat3x3)
    assert_type(glm.quat_cast(glm.mat3(1)), glm.quat)
    assert_type(glm.quat_cast(double_matrix), glm.dquat)

    assert_type(glm.translate((1, 2)), glm.mat3x3)
    assert_type(glm.translate(glm.dvec3(1)), glm.dmat4x4)
    assert_type(glm.translate(glm.mat4(1), (1, 2, 3)), glm.mat4x4)
    assert_type(glm.scale(glm.dvec2(2)), glm.dmat3x3)
    assert_type(glm.rotate(glm.mat4(1), 1, (0, 0, 1)), glm.mat4x4)
    assert_type(glm.lookAt((0, 0, 2), (0, 0, 0), (0, 1, 0)), glm.mat4x4)
    assert_type(glm.perspective(1, 2, 0.1, 10), glm.mat4x4)


def test_arrays_and_ctypes() -> None:
    vectors = glm.array(glm.vec3(1), glm.vec3(2))
    if TYPE_CHECKING:
        assert_type(vectors, glm.array[glm.vec3])
        assert_type(vectors[:1], glm.array[glm.vec3])
    assert vectors.element_type is glm.vec3
    assert vectors[:1].element_type is glm.vec3
    assert_type(vectors[0], glm.vec3)
    assert_type(next(iter(vectors)), glm.vec3)
    assert_type(vectors.to_list(), list[glm.vec3])
    assert_type(vectors.to_tuple(), tuple[glm.vec3, ...])
    assert_type(vectors.ptr, ctypes.c_void_p)

    floats = glm.array.from_numbers(ctypes.c_float, 1, 2)
    ints = glm.array.from_numbers(ctypes.c_int, 1, 2)
    bools = glm.array.from_numbers(ctypes.c_bool, 0, 1)
    assert_type(floats[0], float)
    assert_type(next(iter(floats)), float)
    assert_type(floats.to_tuple(), tuple[float, ...])
    assert_type(ints[0], int)
    assert_type(ints.to_list(), list[int])
    assert_type(bools[0], bool)
    assert_type(next(iter(bools)), bool)
    assert_type(bools.to_tuple(), tuple[bool, ...])
    assert_type(bools.to_list(), list[bool])

    restored = glm.array.from_bytes(vectors.to_bytes(), glm.vec3)
    zeros = glm.array.zeros(2, glm.dmat2)
    if TYPE_CHECKING:
        assert_type(restored, glm.array[glm.vec3])
        assert_type(zeros, glm.array[glm.dmat2x2])
    assert_type(restored[0], glm.vec3)
    assert restored[0] == vectors[0]
    assert_type(zeros[0], glm.dmat2x2)


def test_array_reinterpret_cast() -> None:
    vectors = glm.array(glm.vec3(1, 2, 3), glm.vec3(4, 5, 6))
    scalars = vectors.reinterpret_cast(ctypes.c_float)
    restored = scalars.reinterpret_cast(glm.vec3)
    if TYPE_CHECKING:
        assert_type(scalars, glm.array[ctypes.c_float])
        assert_type(restored, glm.array[glm.vec3])
    assert_type(scalars[0], float)
    assert_type(restored[0], glm.vec3)
    assert scalars.element_type is ctypes.c_float
    assert scalars.to_tuple() == (1, 2, 3, 4, 5, 6)
    assert restored.to_list() == vectors.to_list()
    assert scalars.address == restored.address == vectors.address

    with pytest.raises(TypeError):
        scalars.reinterpret_cast(str)  # type: ignore[type-var]


def test_pointer_factories_preserve_element_types() -> None:
    # Keep the source objects alive while reading pointers to their storage.
    float_vector = glm.vec3(1, 2, 3)
    double_vector = glm.dvec3(1, 2, 3)
    signed_vector = glm.ivec3(1, 2, 3)
    narrow_vector = glm.u16vec2(1, 2)
    boolean_vector = glm.bvec4(True, False, True, False)

    double_pointer = glm.value_ptr(double_vector)
    signed_pointer = glm.value_ptr(signed_vector)
    assert_type(double_pointer.contents, ctypes.c_double)
    assert double_pointer[1] == 2.0
    round_tripped = glm.make_vec3(double_pointer)
    assert_type(round_tripped, glm.dvec3)
    assert round_tripped == double_vector
    assert_type(glm.make_vec3(glm.value_ptr(float_vector)), glm.vec3)
    assert_type(glm.make_vec3(signed_pointer), glm.ivec3)
    assert_type(glm.make_vec2(glm.value_ptr(narrow_vector)), glm.u16vec2)
    assert_type(glm.make_vec4(glm.value_ptr(boolean_vector)), glm.bvec4)

    matrix = glm.mat2x3(1)
    double_matrix = glm.dmat3(1)
    integer_matrix = glm.imat2(1)
    unsigned_matrix = glm.umat3x2(1)
    assert_type(glm.make_mat2x3(glm.value_ptr(matrix)), glm.mat2x3)
    assert_type(glm.make_mat3(glm.value_ptr(double_matrix)), glm.dmat3x3)
    assert_type(glm.make_mat2(glm.value_ptr(integer_matrix)), glm.imat2x2)
    assert_type(glm.make_mat3x2(glm.value_ptr(unsigned_matrix)), glm.umat3x2)

    quaternion = glm.quat(1, 2, 3, 4)
    double_quaternion = glm.dquat(1, 2, 3, 4)
    assert_type(glm.make_quat(glm.value_ptr(quaternion)), glm.quat)
    assert_type(glm.make_quat(glm.value_ptr(double_quaternion)), glm.dquat)
    assert glm.make_quat(glm.value_ptr(double_quaternion)) == double_quaternion

    with pytest.raises(TypeError):
        glm.make_vec3(ctypes.c_void_p())  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.make_quat(signed_pointer)  # type: ignore[arg-type]


def test_from_bytes_is_available_on_owning_vectors() -> None:
    matrix = glm.mat3(1)
    column_bytes = matrix[0].to_bytes()
    assert_type(glm.vec3.from_bytes(column_bytes), glm.vec3)

    with pytest.raises(AttributeError):
        glm.mvec3.from_bytes(column_bytes)  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        glm.dmvec4.from_bytes(column_bytes)  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        glm.imvec2.from_bytes(column_bytes)  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        glm.umvec3.from_bytes(column_bytes)  # type: ignore[attr-defined]


def test_typing_aliases_as_parameters() -> None:
    def unit(value: glm_typing.F32Vector3) -> glm.vec3:
        return glm.normalize(value)

    def convert(value: typing_alias.Number) -> glm.vec1:
        return glm.vec1(value)

    def magnitude(value: legacy_glm.typing.D64Vec3) -> float:
        return glm.length(value)

    assert_type(unit((1, 2, 3)), glm.vec3)
    assert_type(unit(glm.vec3(1)), glm.vec3)
    assert_type(convert(1), glm.vec1)
    assert_type(magnitude(glm.dvec3(1)), float)


def test_rejected_vectors_and_matrices() -> None:
    # Each ignore must match an error under mypy --strict (warn_unused_ignores).
    with pytest.raises(TypeError):
        glm.vec3(1, 2)  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.vec2("xy")  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.vec2(1) + glm.dvec2(1)  # type: ignore[operator]
    with pytest.raises(TypeError):
        glm.mat3x2(1) @ glm.ivec3(1)  # type: ignore[operator]
    with pytest.raises(TypeError):
        ((1, 0), (0, 1)) * glm.mat3x2(1)  # type: ignore[operator]
    with pytest.raises(TypeError):
        glm.inverse(glm.mat3x2(1))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.cross(glm.vec2(1), glm.vec2(1))  # type: ignore[call-overload]


def test_rejected_function_arguments() -> None:
    with pytest.raises(TypeError):
        glm.dot(glm.vec2(1), glm.vec3(1))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.normalize(glm.ivec3(1))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.normalize(x=glm.vec3(1))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.slerp(glm.quat(), glm.dquat(), 0.5)  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.packHalf2x16(glm.vec3(1))  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        glm.array.from_numbers(str, 1)  # type: ignore[type-var]

    with pytest.raises(TypeError):
        glm.modf((1.25, 2.5))  # type: ignore[call-overload]
    with pytest.raises(TypeError):
        glm.modf(glm.vec2(1.25), glm.dvec2())  # type: ignore[call-overload]
