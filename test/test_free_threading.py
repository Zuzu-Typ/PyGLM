"""Regressions for argument conversion and warning state shared across calls."""

from array import array
import sys
import sysconfig
from textwrap import dedent

import pytest

from pyglm import glm


def test_numeric_callback_can_reenter_argument_conversion():
    class ReentrantNumber:
        def __float__(self):
            return glm.dot((10, 20, 30), (1, 1, 1)) / 60

    assert glm.dot((2, 3, 5), (ReentrantNumber(), 1, 1)) == 10


@pytest.mark.skipif(sys.version_info < (3, 12), reason="requires Python buffer hooks")
def test_buffer_is_read_before_release():
    class Exporter:
        def __init__(self):
            self.values = array("f", [2, 3, 5])

        def __buffer__(self, flags):
            return memoryview(self.values)

        def __release_buffer__(self, view):
            view[0] = 100

    source = Exporter()
    assert glm.dot(source, (1, 1, 1)) == 10
    assert source.values[0] == 100


def test_vector_power_uses_the_current_modulus_operand():
    assert tuple(pow(glm.vec2(2, 3), 2, [3, 5])) == (1, 4)


def test_array_snapshots_a_list_of_column_views_and_vectors():
    column = glm.mat2(1, 2, 3, 4)[0]
    vector = glm.vec2(5, 6)
    assert glm.array([column, vector]).to_tuple() == (glm.vec2(1, 2), vector)
    with pytest.raises(TypeError):
        glm.array([vector, object()])


def test_array_reference_keeps_underlying_export_after_memoryview_release():
    source = array("f", [1, 2, 3])
    with memoryview(source).toreadonly() as original:
        alias = glm.array.as_reference(original)
        assert alias.reference is original

    with pytest.raises(BufferError):
        source.append(4)
    assert alias.to_tuple() == (1, 2, 3)
    source[1] = 5
    assert alias.to_tuple() == (1, 5, 3)
    del alias
    source.append(4)


def test_array_reference_copies_incompatible_strides():
    source = array("f", [1, 0, 2, 0, 3])
    with memoryview(source)[::2] as strided:
        result = glm.array.as_reference(strided)
    assert result.to_tuple() == (1, 2, 3)
    source[2] = 8
    assert result.to_tuple() == (1, 2, 3)


@pytest.mark.parametrize("make_export", [
    memoryview,
    glm.array.as_reference,
    lambda owner: owner[:],
    lambda owner: owner.reinterpret_cast(glm.int16),
    lambda owner: owner.ptr,
], ids=["buffer", "reference", "slice", "reinterpret", "ctypes-pointer"])
def test_array_exports_block_storage_replacement(make_export):
    source = glm.array(glm.int32, 1, 2, 3)
    initial = source.__getstate__()
    export = make_export(source)

    with pytest.raises(BufferError):
        source.irepeat(2)
    with pytest.raises(BufferError):
        source.iconcat(source)
    with pytest.raises(BufferError):
        source.__init__(glm.int32, 10)
    with pytest.raises(BufferError):
        source.__setstate__(initial)
    with pytest.raises(BufferError):
        del source[0]
    with pytest.raises(BufferError):
        del source[::-1]
    assert source.to_tuple() == (1, 2, 3)

    del export
    source.__init__(glm.int32, 4, 5)
    assert source.to_tuple() == (4, 5)
    source.__setstate__(initial)
    del source[::-2]
    assert source.to_tuple() == (2,)


def test_value_ptr_keeps_matrix_column_alive_and_prevents_rebinding():
    import gc

    matrix = glm.mat2(1, 2, 3, 4)
    column = matrix[1]
    pointer = glm.value_ptr(column)
    with pytest.raises(BufferError):
        column.__init__(glm.vec2(-1))

    del matrix
    assert (pointer[0], pointer[1]) == (3, 4)
    pointer[0] = 5
    assert tuple(column) == (5, 4)
    del pointer
    gc.collect()
    column.__init__(glm.vec2(-1))
    assert tuple(column) == (-1, -1)


def test_array_from_bytes_owns_a_writable_copy():
    source = bytes([1, 2, 3])
    value = glm.array.from_bytes(source)
    value[0] = 4
    assert value.to_tuple() == (4, 2, 3)
    assert source == bytes([1, 2, 3])


def run_in_fresh_interpreter(source, *options):
    import subprocess

    result = subprocess.run(
        [sys.executable, *options, "-c", dedent(source)],
        capture_output=True,
        text=True,
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
@pytest.mark.parametrize("import_statement", ["from pyglm import glm", "import glm"])
def test_import_leaves_the_gil_disabled_by_default(import_statement):
    run_in_fresh_interpreter(
        f"""
        import sys

        assert not sys._is_gil_enabled()
        {import_statement}
        assert not sys._is_gil_enabled(), "Importing PyGLM enabled the GIL"
        assert glm.dot(glm.vec2(1, 2), glm.vec2(3, 4)) == 11
        """,
        "-E",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_pyglm_respects_the_interpreters_gil_setting():
    if "gil" not in sys._xoptions:
        pytest.skip("requires a GIL setting on the Python command line")
    assert sys._is_gil_enabled() == (sys._xoptions["gil"] == "1")


@pytest.mark.skipif(sys.platform in ("emscripten", "wasi"), reason="requires subprocesses")
def test_import_and_numeric_formatting_preserve_the_callers_locale():
    run_in_fresh_interpreter(
        """
        import locale

        for candidate in ('de_DE.UTF-8', 'fr_FR.UTF-8', 'German_Germany', 'C'):
            try:
                original = locale.setlocale(locale.LC_NUMERIC, candidate)
                break
            except locale.Error:
                pass

        from pyglm import glm

        values = [glm.vec2(1.25), glm.mat2(1.25), glm.quat(1.25, 0, 0, 0),
                  glm.mat2(1.25)[0], glm.array(glm.float32, 1.25)]
        assert all('1.25' in repr(value) and '1.25' in str(value) for value in values)
        assert locale.setlocale(locale.LC_NUMERIC) == original
        """
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_shared_iterators_and_rng_with_gil_disabled():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier

        from pyglm import glm

        assert not sys._is_gil_enabled()
        sources = [glm.vec1(1), glm.vec4(1, 2, 3, 4), glm.quat(1, 2, 3, 4),
                   glm.mat4(1), glm.mat4(1)[0], glm.array(glm.int32, *range(128))]

        def contents(items):
            return [tuple(item) if isinstance(item, glm.mvec4) else item for item in items]

        draws = {
            "linear scalar": lambda: (glm.linearRand(0, 1),),
            "linear vector": lambda: tuple(glm.linearRand(glm.vec3(0), glm.vec3(1))),
            "Gaussian scalar": lambda: (glm.gaussRand(0, 1),),
            "Gaussian vector": lambda: tuple(glm.gaussRand(glm.vec3(0), glm.vec3(1))),
            "circle": lambda: tuple(glm.circularRand(1)),
            "sphere": lambda: tuple(glm.sphericalRand(1)),
            "disk": lambda: tuple(glm.diskRand(1)),
            "ball": lambda: tuple(glm.ballRand(1)),
        }

        with ThreadPoolExecutor(max_workers=4) as pool:
            for source in sources:
                expected = sorted(contents(source))
                for _ in range(20):
                    iterator = iter(source)
                    parts = [pool.submit(contents, iterator) for _ in range(4)]
                    assert sorted(item for part in parts for item in part.result()) == expected
                    assert next(iterator, None) is None

            for name, draw in draws.items():
                if sys.platform == "win32":
                    # The Windows C runtime has one random state per thread.
                    seeds = range(312, 316)
                    ready = Barrier(len(seeds))

                    def draw_seeded(seed):
                        glm.setSeed(seed)
                        return [draw() for _ in range(128)]

                    def draw_on_worker(seed):
                        ready.wait(timeout=10)
                        return draw_seeded(seed)

                    expected = [draw_seeded(seed) for seed in seeds]
                    assert list(pool.map(draw_on_worker, seeds)) == expected, name
                else:
                    glm.setSeed(312)
                    expected = sorted(draw() for _ in range(512))
                    glm.setSeed(312)
                    assert sorted(pool.map(lambda _: draw(), range(512))) == expected, name
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_indexed_array_access_synchronizes_with_aliases():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier

        from pyglm import glm

        assert not sys._is_gil_enabled()
        zeros = glm.dvec4(0)
        ones = glm.dvec4(1)
        source = glm.array(zeros)
        alias = glm.array.as_reference(source).reinterpret_cast(glm.dvec4)
        start = Barrier(3)

        def mutate():
            start.wait(timeout=5)
            for _ in range(5000):
                source[0] = ones
                alias[0] = zeros

        def read(array):
            start.wait(timeout=5)
            for _ in range(5000):
                assert array[0].to_tuple() in ((0, 0, 0, 0), (1, 1, 1, 1))

        with ThreadPoolExecutor(max_workers=3) as pool:
            tasks = [pool.submit(mutate), pool.submit(read, source), pool.submit(read, alias)]
            for task in tasks:
                task.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_bulk_array_reads_synchronize_with_aliases():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        before, after = glm.dvec4(1), glm.dvec4(3)
        source = glm.array(before)
        alias = glm.array.as_reference(source)
        possible_arrays = [glm.array(value) for value in (before, after)]
        hashes = {hash(array) for array in possible_arrays}
        reprs = {repr(array) for array in possible_arrays}
        strings = {str(array) for array in possible_arrays}
        ready = Barrier(2)
        stop = Event()

        def mutate():
            ready.wait(timeout=5)
            while not stop.is_set():
                source[0] = after
                alias[0] = before

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(mutate)
            try:
                ready.wait(timeout=5)
                for _ in range(500):
                    assert hash(alias) in hashes
                    assert repr(alias) in reprs
                    assert str(alias) in strings
                    assert source == alias
                    joined = source.concat(alias)
                    assert joined[0] == joined[1]
                    components = tuple(part[0] for part in alias.split_components())
                    assert components in ((1, 1, 1, 1), (3, 3, 3, 3))
                    assert tuple((source + alias)[0]) in ((2, 2, 2, 2), (6, 6, 6, 6))
                    assert tuple((-alias)[0]) in ((-1, -1, -1, -1), (-3, -3, -3, -3))
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_scalar_array_batch_conversions_synchronize_with_alias_writes():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        count = 2053
        low = glm.array(glm.float64, 0.125).repeat(count)
        high = glm.array(glm.float64, -1234.5).repeat(count)
        source = glm.array(low)
        alias = glm.array.as_reference(source)
        ready = Barrier(2)
        stop = Event()

        def mutate():
            ready.wait(timeout=10)
            while not stop.is_set():
                alias[:] = high
                alias[:] = low

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(mutate)
            try:
                ready.wait(timeout=10)
                for _ in range(100):
                    for values in (source.to_list(), source.to_tuple(), tuple(source)):
                        assert len(values) == count
                        assert set(values) <= {0.125, -1234.5}
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_binary_array_operators_synchronize_with_alias_writes():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import operator
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        cases = (
            (glm.ivec4(1), glm.ivec4(3), (
                operator.add, operator.sub, operator.mul, operator.mod, operator.truediv,
                operator.lshift, operator.rshift, operator.and_, operator.or_, operator.xor,
            )),
            (glm.dvec4(1), glm.dvec4(3), (operator.pow,)),
            (glm.dmat2(1), glm.dmat2(3), (operator.mul,)),
            (glm.dquat(1, 0, 0, 0), glm.dquat(3, 0, 0, 0), (operator.mul,)),
        )
        source = [glm.array(first) for first, _, _ in cases]
        aliases = [array[:] for array in source]
        expected = []
        for first, second, operations in cases:
            snapshots = [glm.array(first), glm.array(second)]
            expected.append([(op, {op(value, value).to_bytes() for value in snapshots})
                             for op in operations])

        control = glm.array(glm.ivec4(7))
        start = Barrier(3)
        stop = Event()

        def mutate():
            start.wait(timeout=5)
            while not stop.is_set():
                for array, alias, (first, second, _) in zip(source, aliases, cases):
                    alias[0] = second
                    array[0] = first

        def read(left, right, reverse):
            start.wait(timeout=5)
            for _ in range(300):
                for array, alias, operations in zip(left, right, expected):
                    for op, results in operations:
                        assert op(array, alias).to_bytes() in results, op.__name__
                a, b = (control, left[0]) if reverse else (left[0], control)
                assert (a + b)[0].to_tuple() in ((8, 8, 8, 8), (10, 10, 10, 10))

        with ThreadPoolExecutor(max_workers=3) as pool:
            writer = pool.submit(mutate)
            readers = [pool.submit(read, source, aliases, False),
                       pool.submit(read, aliases, source, True)]
            try:
                for reader in readers:
                    reader.result()
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_floating_array_warning_callback_can_reenter_arithmetic():
    run_in_fresh_interpreter(
        """
        import sys
        import warnings

        from pyglm import glm

        assert not sys._is_gil_enabled()
        numerator = glm.array(glm.float64, 4, 9)
        denominator = glm.array(glm.float64, 0, 3)
        emitted = []

        def reenter(message, *_):
            emitted.append(str(message))
            assert (numerator + numerator).to_tuple() == (8, 18)

        warnings.showwarning = reenter
        warnings.simplefilter("always", UserWarning)
        assert (numerator / denominator)[1] == 3
        assert (numerator % denominator)[1] == 0
        assert len(emitted) == 2
        assert all("float division by zero" in message for message in emitted)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(sys.platform in ("emscripten", "wasi"), reason="requires subprocesses")
@pytest.mark.parametrize("operation", ["truediv", "mod"])
@pytest.mark.parametrize("dtype", ["float32", "float64"])
def test_array_zero_division_propagates_warning_exceptions(operation, dtype):
    free_threaded = sysconfig.get_config_var("Py_GIL_DISABLED")
    options = ("-X", f"gil={sys._xoptions.get('gil', '0')}") if free_threaded else ()
    run_in_fresh_interpreter(
        f"""
        import operator
        import warnings

        from pyglm import glm

        operation = getattr(operator, {operation!r})
        ctype = getattr(glm, {dtype!r})
        ones = glm.array(ctype, 1, 1)
        zeroes = glm.array(ctype, 0, 0)
        operands = ((ones, zeroes), (ones, 0.0), (1.0, zeroes))

        for lhs, rhs in operands:
            with warnings.catch_warnings():
                warnings.simplefilter("error", UserWarning)
                try:
                    operation(lhs, rhs)
                except UserWarning as error:
                    assert "float division by zero" in str(error)
                else:
                    raise AssertionError("the promoted warning did not propagate")

        callback_error = RuntimeError("warning handler failed")

        def fail(*args):
            raise callback_error

        with warnings.catch_warnings():
            warnings.simplefilter("always", UserWarning)
            warnings.showwarning = fail
            for lhs, rhs in operands:
                try:
                    operation(lhs, rhs)
                except RuntimeError as error:
                    assert error is callback_error
                else:
                    raise AssertionError("the warning handler exception did not propagate")

        assert (ones + ones).to_tuple() == (2, 2)
        """,
        *options,
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_array_arithmetic_survives_concurrent_layout_replacement():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        values = glm.array(glm.int32, 1, 3)
        replacement = glm.array(glm.float64, 5, 6, 7).__getstate__()
        start = Barrier(2)
        stop = Event()

        def replace():
            start.wait(timeout=5)
            while not stop.is_set():
                values.__setstate__(replacement)
                values.__init__(glm.int32, 1, 3)

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(replace)
            try:
                start.wait(timeout=5)
                for _ in range(3000):
                    result = values + values
                    assert (result.element_type, result.to_tuple()) in (
                        (glm.int32, (2, 6)),
                        (glm.float64, (10, 12, 14)),
                    )
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_array_iteration_and_membership_while_storage_shrinks():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        longer = glm.array(glm.int32, 1).repeat(128)
        shorter = glm.array(glm.int32, 9)
        source = glm.array(longer)
        start = Barrier(2)
        stop = Event()

        def resize():
            start.wait(timeout=5)
            while not stop.is_set():
                source.__init__(shorter)
                source.__init__(longer)

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(resize)
            try:
                start.wait(timeout=5)
                for _ in range(750):
                    items = list(source)
                    assert 1 <= len(items) <= len(longer)
                    assert all(item in (1, 9) for item in items)
                    assert -1 not in source
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_exports_pin_array_and_column_storage_across_threads():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import ctypes
        import sys
        from threading import Barrier

        from pyglm import glm

        assert not sys._is_gil_enabled()
        array = glm.array(glm.int32, 1, 2, 3)
        column = glm.dmat2(1, 2, 3, 4)[1]
        ready = Barrier(2)
        checked = Barrier(2)

        def export():
            address = array.ptr
            data = glm.value_ptr(column)
            with memoryview(array) as view:
                ready.wait(timeout=5)
                checked.wait(timeout=5)
                assert type(address) is ctypes.c_void_p
                assert address.value == array.address
                assert view.tolist() == [1, 2, 3]
                assert type(data) is ctypes.POINTER(ctypes.c_double)
                assert (data[0], data[1]) == (3, 4)

        with ThreadPoolExecutor(max_workers=1) as pool:
            exported = pool.submit(export)
            ready.wait(timeout=5)
            try:
                for replace in (lambda: array.irepeat(2), lambda: array.iconcat(array),
                                lambda: array.__init__(glm.int32, 0),
                                lambda: column.__init__(glm.dvec2(0)),
                                lambda: column.__imatmul__(glm.dmat2(1))):
                    try:
                        replace()
                    except BufferError:
                        pass
                    else:
                        raise AssertionError("replacement succeeded while another thread held an export")
            finally:
                checked.wait(timeout=5)
            exported.result()

        array.__init__(glm.int32, 4, 5)
        column.__init__(glm.dvec2(6, 7))
        assert array.to_tuple() == (4, 5)
        assert column.to_tuple() == (6, 7)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_ctypes_scalar_conversion_while_another_thread_updates_it():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        before, after = 0x0102030405060708, 0x8877665544332211
        scalar = glm.uint64(before)

        class Scalar(glm.uint64):
            @property
            def value(self):
                raise AssertionError("array assignment should read the stored scalar")

        subclass = Scalar(before)
        stored_value = glm.uint64.value
        target = glm.array(glm.uint64, before, before)
        reversed_values = {glm.bitfieldReverse(glm.uint64(value)) for value in (before, after)}
        ready = Barrier(2)
        stop = Event()

        def mutate():
            ready.wait(timeout=5)
            while not stop.is_set():
                for value in (after, before):
                    scalar.value = value
                    stored_value.__set__(subclass, value)

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(mutate)
            try:
                ready.wait(timeout=5)
                for _ in range(2000):
                    target[0] = scalar
                    target[1] = subclass
                    assert all(value in (before, after) for value in target)
                    assert glm.bitfieldExtract(scalar, 8, 8) in (0x07, 0x22)
                    assert glm.bitfieldReverse(scalar) in reversed_values
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_parallel_imports_share_native_types_and_ctypes_state():
    run_in_fresh_interpreter(
        """
        from array import array
        from concurrent.futures import ThreadPoolExecutor
        import ctypes
        from importlib import import_module
        import sys
        from threading import Barrier

        assert not sys._is_gil_enabled()
        ready = Barrier(4)

        def use_module(seed):
            ready.wait(timeout=5)
            glm = import_module("pyglm.glm" if seed % 2 else "glm")
            assert not sys._is_gil_enabled()
            assert glm.uint64 is ctypes.c_uint64
            value = glm.dvec2(seed, seed + 1)
            matrix = ((seed, 2), (3, seed + 4))
            rotation = glm.dquat(seed, 2, 3, 4)
            buffer = array("f", [seed, 0, 2 * seed, 0, 3 * seed])
            with memoryview(buffer)[::2] as vector:
                for _ in range(250):
                    assert glm.dot(vector, (1, 1, 1)) == 6 * seed
                    assert glm.cross((seed, 0, 0), (0, 1, 0)).to_tuple() == (0, 0, seed)
                    assert glm.transpose(matrix).to_tuple() == ((seed, 3), (2, seed + 4))
                    assert glm.determinant(matrix) == seed * (seed + 4) - 6
                    assert glm.conjugate(rotation).to_tuple() == (seed, -2, -3, -4)
                    pointer = glm.value_ptr(value)
                    assert type(pointer) is ctypes.POINTER(ctypes.c_double)
                    assert (pointer[0], pointer[1]) == (seed, seed + 1)
            return (glm.array, glm.dvec2, glm.value_ptr)

        with ThreadPoolExecutor(max_workers=4) as pool:
            factories = list(pool.map(use_module, range(1, 5)))
        assert all(factory == factories[0] for factory in factories)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_quaternion_native_operations_synchronize_shared_values():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        from operator import iadd
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        shared = glm.dquat(0, 0, 0, 0)
        increment = glm.dquat(1, 1, 1, 1)
        ready = Barrier(4)

        def add(_):
            ready.wait(timeout=5)
            for _ in range(1500):
                assert iadd(shared, increment) is shared

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(add, range(4)))
        assert shared.to_tuple() == (6000, 6000, 6000, 6000)
        shared += shared
        assert shared.to_tuple() == (12000, 12000, 12000, 12000)

        # A component conversion can call back into the same quaternion.
        class ReentrantNumber:
            def __float__(self):
                return shared.to_tuple()[0] + 1

        shared.x = ReentrantNumber()
        assert shared.x == 12001

        first, second = (1, 2, 3, 4), (5, 6, 7, 8)
        shared.__init__(*first)
        ready = Barrier(2)
        stop = Event()

        def replace():
            ready.wait(timeout=5)
            while not stop.is_set():
                shared.__init__(*second)
                shared.__init__(*first)

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(replace)
            try:
                ready.wait(timeout=5)
                for _ in range(1000):
                    assert shared.to_tuple() in (first, second)
                    assert glm.dquat.from_bytes(shared.to_bytes()).to_tuple() in (first, second)
                    assert glm.conjugate(shared).to_tuple() in ((1, -2, -3, -4), (5, -6, -7, -8))
                    assert glm.array(shared)[0].to_tuple() in (first, second)
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(sys.platform in ("emscripten", "wasi"), reason="requires subprocesses")
def test_silence_uses_the_warning_id_in_the_message():
    run_in_fresh_interpreter(
        """
        import warnings

        from pyglm import glm

        with warnings.catch_warnings(record=True) as emitted:
            warnings.simplefilter("always", DeprecationWarning)
            glm.pos(1)
            assert "glm.silence(4)" in str(emitted[-1].message)

            glm.silence(4)
            glm.pos(1)
            assert len(emitted) == 1

            glm.bitfieldReverse(1)
            assert len(emitted) == 2
            assert "glm.silence(6)" in str(emitted[-1].message)
        """
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_concurrent_argument_conversion_with_gil_disabled():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier

        from pyglm import glm

        assert not sys._is_gil_enabled()
        start = Barrier(5)
        shared = [1, 1, 1]

        def mutate():
            start.wait(timeout=5)
            for _ in range(8000):
                shared[:] = [2, 2, 2]
                shared.clear()
                shared[:] = [1, 1, 1]

        def convert(value):
            start.wait(timeout=5)
            for _ in range(2000):
                assert glm.dot((value, value, value), (1, 2, 3)) == 6 * value
                try:
                    result = glm.dot(shared, (1, 1, 1))
                except TypeError:
                    # A snapshot of the empty list is an invalid vector.
                    continue
                assert result in (3, 6), result

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(mutate)]
            futures.extend(pool.submit(convert, value) for value in range(1, 5))
            for future in futures:
                future.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_native_values_and_column_aliases_with_concurrent_writes():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        first, second = glm.dvec4(1), glm.dvec4(3)
        source = glm.dvec4(first)
        matrix = glm.dmat4(first, first, first, first)
        column = matrix[0]
        alias = glm.array.as_reference(column)
        replacement = glm.array(glm.float64, 3, 3, 3, 3)
        start = Barrier(3)
        stop = Event()

        unit = glm.dvec4(1)
        possible = {first.to_tuple(), second.to_tuple()}
        full_buffer = memoryview(source)
        column_buffer = memoryview(column)
        pointer = glm.value_ptr(source)
        hashes = {hash(first), hash(second)}
        representations = {repr(first), repr(second)}
        bytes_ = {first.to_bytes(), second.to_bytes()}
        transposes = {
            glm.transpose(glm.dmat4(value, first, first, first)).to_tuple()
            for value in (first, second)
        }

        def write():
            start.wait(timeout=10)
            while not stop.is_set():
                source.__init__(first)
                source.xyzw = second
                matrix[0] = first
                alias[:] = replacement

        def read():
            start.wait(timeout=10)
            for _ in range(1200):
                assert glm.dot(source, unit) in (4, 12)
                assert source.to_tuple() in possible
                assert source.wzyx.to_tuple() in possible
                assert source.x in (1, 3)
                assert repr(source) in representations
                assert source.to_bytes() in bytes_
                assert hash(source) in hashes
                assert glm.dot(full_buffer, unit) in (4, 12)
                assert glm.make_vec4(pointer).to_tuple() in possible

                assert glm.transpose(matrix).to_tuple() in transposes
                assert column.to_tuple() in possible
                assert column.yx.to_tuple() in ((1, 1), (3, 3))
                assert glm.dot(column, unit) in (4, 12)
                assert alias.to_bytes() in bytes_
                assert glm.array(column)[0].to_tuple() in possible
                assert glm.dot(column_buffer, unit) in (4, 12)
                assert glm.array(column_buffer).to_tuple() in possible

        with ThreadPoolExecutor(max_workers=3) as pool:
            writer = pool.submit(write)
            readers = [pool.submit(read) for _ in range(2)]
            try:
                for reader in readers:
                    reader.result()
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_mixed_array_arithmetic_with_concurrent_array_and_vector_writes():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import operator
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        first, second = glm.dvec4(1), glm.dvec4(3)
        source = glm.array(first)
        vector = glm.dvec4(2)
        start = Barrier(3)
        stop = Event()

        operations = (operator.add, operator.sub, operator.mul, operator.truediv, operator.mod, operator.pow)
        cases = []
        for operation in operations:
            for operand, possible in ((2, (2,)), (2.0, (2.0,)), (vector, (glm.dvec4(2), glm.dvec4(4)))):
                expected = {
                    operation(glm.array(item), value).to_bytes()
                    for item in (first, second) for value in possible
                }
                cases.append((operation, operand, expected))

        def write():
            start.wait(timeout=10)
            while not stop.is_set():
                source[0] = second
                vector.__init__(4)
                source[0] = first
                vector.__init__(2)

        def read():
            start.wait(timeout=10)
            for _ in range(300):
                for operation, operand, expected in cases:
                    assert operation(source, operand).to_bytes() in expected, operation.__name__

        with ThreadPoolExecutor(max_workers=3) as pool:
            writer = pool.submit(write)
            readers = [pool.submit(read) for _ in range(2)]
            try:
                for reader in readers:
                    reader.result()
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


def test_array_scalar_conversion_uses_a_snapshot_on_reentry():
    source = glm.array(glm.float64, 2, 3)

    class ReentrantNumber:
        def __float__(self):
            source[0] = 100
            return 2.0

    assert (source * ReentrantNumber()).to_tuple() == (4, 6)
    assert source.to_tuple() == (100, 3)


@pytest.mark.skipif(sys.platform in ("emscripten", "wasi"), reason="requires subprocesses")
def test_array_integer_overflow_warning_can_reenter_arithmetic():
    run_in_fresh_interpreter(
        """
        import warnings

        from pyglm import glm

        source = glm.array(glm.float64, 2, 3)
        messages = []

        def reenter(message, *_):
            messages.append(str(message))
            source.__init__(glm.float64, 1, 4)
            assert (source * 2).to_tuple() == (2, 8)

        with warnings.catch_warnings():
            warnings.simplefilter("always", UserWarning)
            warnings.showwarning = reenter
            result = source * (-2**80 + 2)

        assert result.to_tuple() == (4, 6)
        assert source.to_tuple() == (1, 4)
        assert len(messages) == 1
        assert "Integer overflow" in messages[0]
        """,
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_component_and_state_conversion_can_read_and_write_the_same_buffer():
    run_in_fresh_interpreter(
        """
        import sys

        from pyglm import glm

        assert not sys._is_gil_enabled()
        value = glm.dvec2(1)
        source = memoryview(value)
        alias = glm.array.as_reference(source)
        other = glm.array(glm.float64, 10, 20)

        class Number:
            def __float__(self):
                assert alias[0] == value.x
                assert (alias + other)[0] == value.x + 10
                assert (alias + alias)[0] == value.x * 2
                assert glm.dot(source, glm.dvec2(1)) == value.x + value.y
                alias[1] = 5
                return float(alias[0] + 1)

        type(value).x.__set__(value, Number())
        assert value.to_tuple() == (2, 5)
        value.__setstate__((Number(), 9))
        assert value.to_tuple() == (3, 9)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_rebinding_a_column_view_preserves_readers_and_pinned_buffers():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        first, second = glm.dvec4(1), glm.dvec4(3)
        column = glm.dmvec4(first)
        control = glm.dvec4(1)
        stop = Event()
        start = Barrier(2)

        def write():
            start.wait(timeout=10)
            while not stop.is_set():
                for change in (lambda: column.__init__(first),
                               lambda: column.__setstate__(second.to_tuple())):
                    try:
                        change()
                    except BufferError:
                        pass

        with ThreadPoolExecutor(max_workers=1) as pool:
            writer = pool.submit(write)
            try:
                start.wait(timeout=10)
                for _ in range(1200):
                    assert glm.dot(column, control) in (4, 12)
                    assert column.to_tuple() in (first.to_tuple(), second.to_tuple())
                    with memoryview(column) as buffer:
                        before = buffer.tobytes()
                        assert before in (first.to_bytes(), second.to_bytes())
                        assert before == buffer.tobytes()
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_glm_output_arguments_and_aliases_with_concurrent_reads():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        exponent = glm.ivec4(2)
        whole = glm.dvec4(2)
        high = glm.uvec4(1)
        low = glm.uvec4(2**32 - 2)
        scale = glm.dvec3(1)
        orientation = glm.dquat()
        translation = glm.dvec3()
        skew = glm.dvec3()
        perspective = glm.dvec4()
        model = glm.dmat4(1)
        scaled_model = glm.dmat4(2)
        scaled_model[3, 3] = 1

        small, large = glm.dvec4(2.5), glm.dvec4(8.5)
        a, b = glm.uvec4(2**32 - 1), glm.uvec4(2)
        start = Barrier(3)
        stop = Event()

        def write():
            start.wait(timeout=10)
            while not stop.is_set():
                for number, matrix in ((small, model), (large, scaled_model)):
                    glm.frexp(number, exponent)
                    glm.modf(number, whole)
                    glm.umulExtended(a, b, high, low)
                    assert glm.decompose(matrix, scale, orientation, translation, skew, perspective)

        def read():
            start.wait(timeout=10)
            # Reverse two shared output arguments to exercise lock ordering.
            for i in range(800):
                assert exponent.to_tuple() in ((2,) * 4, (4,) * 4)
                assert whole.to_tuple() in ((2,) * 4, (8,) * 4)
                assert scale.to_tuple() in ((1,) * 3, (2,) * 3)
                assert orientation.to_tuple() == (1, 0, 0, 0)
                assert high.to_tuple() in ((1,) * 4, (2**32 - 2,) * 4)
                pair = (high, low) if i % 2 else (low, high)
                glm.umulExtended(a, b, *pair)

        with ThreadPoolExecutor(max_workers=3) as pool:
            writer = pool.submit(write)
            readers = [pool.submit(read) for _ in range(2)]
            try:
                for reader in readers:
                    reader.result()
            finally:
                stop.set()
            writer.result()

        # The same object is a legal destination for both outputs.
        glm.umulExtended(a, b, high, high)
        assert high.to_tuple() == (2**32 - 2,) * 4
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_array_callbacks_allow_concurrent_storage_replacement():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier

        from pyglm import glm

        assert not sys._is_gil_enabled()
        for method in ("map", "filter", "reduce", "sort"):
            source = glm.array(glm.int32, 3, 1, 2)
            entered = Barrier(2)
            replaced = Barrier(2)
            calls = []

            def callback(*args):
                calls.append(args)
                if len(calls) == 1:
                    entered.wait(timeout=10)
                    replaced.wait(timeout=10)
                if method == "reduce":
                    return args[0] + args[1]
                if method == "sort":
                    return glm.cmp(*args)
                return args[0]

            with ThreadPoolExecutor(max_workers=1) as pool:
                operation = pool.submit(getattr(source, method), callback)
                entered.wait(timeout=10)
                source.__init__(glm.int32, 20)
                replaced.wait(timeout=10)
                if method == "sort":
                    try:
                        operation.result()
                    except ValueError as error:
                        assert "layout changed" in str(error)
                    else:
                        raise AssertionError("sort overwrote an array after it changed layout")
                elif method == "reduce":
                    assert operation.result() == 6
                    assert calls == [(3, 1), (4, 2)]
                else:
                    assert operation.result().to_tuple() == (3,)
                    assert calls == [(3,)]
                assert source.to_tuple() == (20,)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
@pytest.mark.parametrize("kind", ["vector", "matrix"])
def test_conversion_keeps_removed_list_items_alive(kind):
    run_in_fresh_interpreter(
        f"""
        from concurrent.futures import ThreadPoolExecutor
        import gc
        import sys
        from threading import Event
        import weakref

        from pyglm import glm

        assert not sys._is_gil_enabled()
        converting = Event()
        replaced = Event()

        class Number:
            def __init__(self, value, pause=False):
                self.value = float(value)
                self.pause = pause

            def __float__(self):
                if self.pause:
                    converting.set()
                    assert replaced.wait(timeout=10)
                    assert all(ref() is not None for ref in retained)
                return self.value

        if {kind!r} == "vector":
            operand = [Number(2, pause=True), Number(3), Number(5)]
            retained = [weakref.ref(item) for item in operand[1:]]
            convert = lambda: glm.dot(operand, (1, 1, 1))
            expected = 10
        else:
            operand = [[Number(2, pause=True), Number(3)], [Number(5), Number(7)]]
            retained = [weakref.ref(operand[0][1]), weakref.ref(operand[1][0]), weakref.ref(operand[1][1])]
            convert = lambda: glm.transpose(operand).to_tuple()
            expected = ((2, 5), (3, 7))

        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(convert)
            try:
                assert converting.wait(timeout=10)
                if {kind!r} == "matrix":
                    for column in operand:
                        column.clear()
                operand.clear()
                gc.collect()
            finally:
                replaced.set()
            assert result.result() == expected

        gc.collect()
        assert all(ref() is None for ref in retained)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_blocking_component_conversion_allows_writes_through_aliases():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        value = glm.dvec2(1, 2)
        alias = glm.array.as_reference(value)
        other = glm.array(glm.float64, 10, 20)
        converting = Event()
        updated = Event()

        class Number:
            def __float__(self):
                converting.set()
                assert updated.wait(timeout=10)
                assert (other + alias).to_tuple() == (13, 24)
                return float(alias[0] * 2)

        with ThreadPoolExecutor(max_workers=1) as pool:
            setter = pool.submit(type(value).x.__set__, value, Number())
            try:
                assert converting.wait(timeout=10)
                alias[:] = glm.array(glm.float64, 3, 4)
                assert value.to_tuple() == (3, 4)
            finally:
                updated.set()
            setter.result()

        assert value.to_tuple() == (6, 4)
        assert alias.to_tuple() == (6, 4)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
@pytest.mark.parametrize("operation", ["multiply", "divide"])
def test_array_arithmetic_keeps_its_snapshot_across_a_blocking_callback(operation):
    run_in_fresh_interpreter(
        f"""
        from concurrent.futures import ThreadPoolExecutor
        import math
        import sys
        from threading import Event
        import warnings

        from pyglm import glm

        assert not sys._is_gil_enabled()
        source = glm.array(glm.float64, 6, 12)
        denominator = glm.array(glm.float64, 0, 3)
        callback_entered = Event()
        replaced = Event()

        def wait_for_replacement():
            callback_entered.set()
            assert replaced.wait(timeout=10)
            assert (source + source).to_tuple() == (2, 4, 6)

        class Factor:
            def __float__(self):
                wait_for_replacement()
                return 2.0

        def divide():
            with warnings.catch_warnings():
                warnings.simplefilter("always", UserWarning)
                warnings.showwarning = lambda *_: wait_for_replacement()
                return source / denominator

        calculate = (lambda: source * Factor()) if {operation!r} == "multiply" else divide
        with ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(calculate)
            try:
                assert callback_entered.wait(timeout=10)
                source.__init__(glm.int32, 1, 2, 3)
                denominator.__init__(glm.int32, 4, 5, 6)
            finally:
                replaced.set()
            output = result.result()

        assert output.element_type is glm.float64
        assert output.to_tuple() == ((12, 24) if {operation!r} == "multiply" else (math.inf, 4))
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
@pytest.mark.parametrize("kind", ["array", "column"])
def test_independent_exports_keep_storage_pinned_until_both_views_release(kind):
    run_in_fresh_interpreter(
        f"""
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        if {kind!r} == "array":
            source = glm.array(glm.int32, 1, 2, 3, 4)
            replace = lambda: source.__init__(glm.int32, 5, 6, 7, 8)
        else:
            source = glm.dmat4(glm.dvec4(1, 2, 3, 4), glm.dvec4(0), glm.dvec4(0), glm.dvec4(0))[0]
            replace = lambda: source.__init__(glm.dvec4(5, 6, 7, 8))
        ready = Barrier(3)
        release_first, release_second = Event(), Event()

        def keep_view_until(release):
            with memoryview(source) as original:
                derived = original[::2]
            with derived:
                ready.wait(timeout=10)
                assert release.wait(timeout=10)
                assert derived.tolist() == [1, 3]

        def check_pinned():
            try:
                replace()
            except BufferError:
                return
            raise AssertionError("storage was replaced while a view was live")

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(keep_view_until, release_first)
            second = pool.submit(keep_view_until, release_second)
            try:
                ready.wait(timeout=10)
                check_pinned()
                release_first.set()
                first.result()
                check_pinned()
            finally:
                release_first.set()
                release_second.set()
            second.result()

        replace()
        assert source.to_tuple() == (5, 6, 7, 8)
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_array_buffer_layout_matches_its_storage_during_replacement():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier, Event

        from pyglm import glm

        assert not sys._is_gil_enabled()
        states = ((glm.int32, 1, 2), (glm.float64, 3, 4, 5))
        source = glm.array(*states[0])
        layouts = {("i", (2,), 8, (1, 2)), ("d", (3,), 24, (3, 4, 5))}
        start = Barrier(3)
        stop = Event()

        def replace():
            start.wait(timeout=10)
            while not stop.is_set():
                for state in states:
                    try:
                        source.__init__(*state)
                    except BufferError:
                        pass

        def export():
            start.wait(timeout=10)
            for _ in range(1200):
                with memoryview(source) as view:
                    assert (view.format, view.shape, view.nbytes, tuple(view.tolist())) in layouts
                    assert source.nbytes == view.nbytes

        with ThreadPoolExecutor(max_workers=3) as pool:
            writer = pool.submit(replace)
            readers = [pool.submit(export) for _ in range(2)]
            try:
                for reader in readers:
                    reader.result()
            finally:
                stop.set()
            writer.result()
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_exhausted_iterator_can_be_reentered_as_its_source_is_collected():
    run_in_fresh_interpreter(
        """
        from concurrent.futures import ThreadPoolExecutor
        import gc
        import sys
        from threading import Barrier, Event
        import weakref

        from pyglm import glm

        assert not sys._is_gil_enabled()

        class Array(glm.array):
            pass

        source = Array(glm.int32, *range(128))
        iterator = iter(source)
        reentered = []
        reference = weakref.ref(source, lambda _: reentered.append(next(iterator, None)))
        started = Barrier(5)
        shrunk = Event()

        def consume():
            first = next(iterator)
            started.wait(timeout=10)
            assert shrunk.wait(timeout=10)
            return [first, *iterator]

        with ThreadPoolExecutor(max_workers=4) as pool:
            readers = [pool.submit(consume) for _ in range(4)]
            try:
                started.wait(timeout=10)
                source.__init__(glm.int32, *range(8))
                del source
            finally:
                shrunk.set()
            assert sorted(value for reader in readers for value in reader.result()) == list(range(8))

        gc.collect()
        assert reference() is None
        assert reentered == [None]
        assert next(iterator, None) is None
        """,
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_concurrent_warning_suppression_preserves_each_update():
    run_in_fresh_interpreter(
        """
        from array import array
        from concurrent.futures import ThreadPoolExecutor
        import sys
        from threading import Barrier
        import warnings

        from pyglm import glm

        assert not sys._is_gil_enabled()

        def emitted():
            with warnings.catch_warnings(record=True) as captured:
                warnings.simplefilter("always")
                glm.vec2(1) / 0.0
                with memoryview(array("f", [1, 0, 2]))[::2] as strided:
                    glm.array.as_reference(strided)
                glm.pos(1)
                glm.ivec1(2**100)
                glm.bitfieldReverse(1)
            return [str(warning.message) for warning in captured]

        initial = emitted()
        assert len(initial) == 5
        for warning_id, message in zip(range(2, 7), initial):
            assert f"glm.silence({warning_id})" in message

        start = Barrier(4)

        def mute(warning_id):
            start.wait(timeout=10)
            glm.silence(warning_id)

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(mute, (2, 3, 4, 6)))

        assert emitted() == [initial[3]]
        """,
        "-X", "gil=0",
    )


def run_concurrent_updates(source):
    run_in_fresh_interpreter(
        dedent("""
            from concurrent.futures import ThreadPoolExecutor
            import operator
            import sys
            from threading import Barrier

            from pyglm import glm

            assert not sys._is_gil_enabled()

            def concurrent_updates(updates, iterations):
                start = Barrier(len(updates))

                def update(apply):
                    start.wait(timeout=10)
                    for _ in range(iterations):
                        apply()

                with ThreadPoolExecutor(max_workers=len(updates)) as pool:
                    list(pool.map(update, updates))
        """) + dedent(source),
        "-X", "gil=0",
    )


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_native_inplace_arithmetic_keeps_every_update():
    run_concurrent_updates("""
        iterations = 10_000
        expected = 4 * iterations
        matrix = glm.imat2x4(glm.ivec4(0), glm.ivec4(1))
        cases = (
            (glm.ivec4(0), glm.ivec4(1), operator.iadd, (expected,) * 4),
            (glm.dvec2(0), 1.0, operator.isub, (-expected,) * 2),
            (glm.imat2(0), glm.imat2(1), operator.iadd, ((expected, 0), (0, expected))),
            (glm.dmat2x3(0), 1.0, operator.iadd, ((expected,) * 3,) * 2),
            (glm.dquat(0, 0, 0, 0), glm.dquat(1, 2, 3, 4), operator.iadd,
             (expected, 2 * expected, 3 * expected, 4 * expected)),
        )
        for value, operand, apply, output in cases:
            concurrent_updates([lambda: apply(value, operand)] * 4, iterations)
            assert value.to_tuple() == output, value

        # Distinct objects can refer to the same column. The addend also
        # belongs to the matrix, so both operands use the same value lock.
        views = [matrix[0] for _ in range(4)]
        column = matrix[1]

        def add_to_view(view):
            return lambda: operator.iadd(view, column)

        concurrent_updates([add_to_view(view) for view in views], iterations)
        assert matrix.to_tuple() == ((expected,) * 4, (1,) * 4)

        parent = glm.imat2(0)

        def add_to_column():
            parent[0] += 1

        concurrent_updates([lambda: operator.iadd(parent, 1), add_to_column, add_to_column], iterations)
        assert parent.to_tuple() == ((3 * iterations,) * 2, (iterations,) * 2)

        # Exercise plain vectors and views of the same backing value together.
        vector = glm.uvec4(0)
        view = glm.umvec4(vector)
        one = glm.uvec4(1)
        concurrent_updates([lambda: operator.iadd(vector, one),
                            lambda: operator.iadd(view, one)] * 2, iterations)
        assert vector.to_tuple() == (expected,) * 4
    """)


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_native_inplace_operators_lock_aliased_and_reversed_operands():
    run_concurrent_updates("""
        matrix = glm.umat2(glm.uvec2(1, 3), glm.uvec2(0))
        left, right = matrix[0], matrix[0]
        concurrent_updates([lambda: operator.iadd(left, right),
                            lambda: operator.iadd(right, left)] * 2, 5)
        assert matrix.to_tuple() == ((2**20, 3 * 2**20), (0, 0))

        # Operands with different owners also need a consistent lock order.
        a = glm.imat2(0)[0]
        b = glm.imat2(0)[0]
        concurrent_updates([lambda: operator.iadd(a, b), lambda: operator.iadd(b, a)], 20_000)
        assert a.to_tuple() == b.to_tuple() == (0, 0)

        value = glm.uvec4(0)
        mask = glm.uvec4(1, 2, 4, 8)
        concurrent_updates([lambda: operator.ixor(value, mask)] * 3, 10_001)
        assert value.to_tuple() == mask.to_tuple()
    """)


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_inplace_matrix_products_keep_every_update():
    run_concurrent_updates("""
        iterations = 10_000
        expected = 4 * iterations
        shear = glm.imat2(1, 0, 1, 1)
        matrix = glm.imat2(1)
        concurrent_updates([lambda: operator.imul(matrix, shear),
                            lambda: operator.imatmul(matrix, shear)] * 2, iterations)
        assert matrix.to_tuple() == ((1, 0), (expected, 1))

        # This divisor has determinant one and a nilpotent difference from
        # the identity, so each division changes the result by an exact step.
        divisor = glm.dmat2(3, -4, 1, -1)
        matrix = glm.dmat2(1)
        concurrent_updates([lambda: operator.itruediv(matrix, divisor)] * 4, iterations)
        assert matrix.to_tuple() == ((1 - 2 * expected, 4 * expected), (-expected, 1 + 2 * expected))

        original = glm.ivec2(1, 0)
        view = glm.imvec2(original)
        concurrent_updates([lambda: operator.imatmul(view, shear)] * 4, iterations)
        assert view.to_tuple() == (1, expected)
        assert original.to_tuple() == (1, 0)

        # Small powers of two give an exact result for all interleavings.
        quaternion = glm.dquat(1, 2, 3, 4)
        concurrent_updates([lambda: operator.imul(quaternion, 2.0),
                            lambda: operator.imatmul(quaternion, 0.5)] * 2, 10)
        assert quaternion.to_tuple() == (1, 2, 3, 4)
    """)


@pytest.mark.skipif(not sysconfig.get_config_var("Py_GIL_DISABLED"), reason="requires free-threaded CPython")
def test_inplace_array_resizes_keep_every_update():
    run_concurrent_updates("""
        prefix = 262_144
        values = glm.array(glm.int32, 0).repeat(prefix)
        increments = [glm.array(glm.int32, i) for i in range(1, 5)]

        def append(increment):
            return lambda: values.iconcat(increment)

        concurrent_updates([append(increment) for increment in increments], 100)
        assert len(values) == prefix + 400
        assert values[0] == values[prefix - 1] == 0
        appended = values[prefix:].to_tuple()
        assert all(appended.count(i) == 100 for i in range(1, 5))

        values = glm.array(glm.int32, 1, 2).repeat(1024)
        concurrent_updates([lambda: values.irepeat(2), lambda: values.iconcat(values)] * 2, 2)
        assert len(values) == 2048 * 2**8
        assert values[-2] == 1
        assert values[-1] == 2
    """)


def test_inplace_numeric_conversion_keeps_the_receiver_snapshot():
    value = glm.dvec2(4, 8)

    class Operand:
        def __float__(self):
            value.y = 100
            return 2.0

    assert value.__iadd__(Operand()) is value
    assert value.to_tuple() == (6, 10)


def test_native_inplace_arithmetic_matches_binary_arithmetic():
    import operator

    integers = "add sub mul truediv floordiv and or xor lshift rshift"
    floats = "add sub mul truediv floordiv mod pow"
    cases = (
        (lambda: glm.ivec3(4, 7, 9), (2, glm.ivec3(1, 2, 3)), integers + " mod"),
        (lambda: glm.imvec3(glm.ivec3(4, 7, 9)), (2, glm.ivec3(1, 2, 3)), integers),
        (lambda: glm.dvec3(4, 7, 9), (2.0, glm.dvec3(1, 2, 3)), floats),
        (lambda: glm.dmvec3(glm.dvec3(4, 7, 9)), (2.0, glm.dvec3(1, 2, 3)), floats),
        (lambda: glm.bvec3(True, False, False), (True, glm.bvec3(False, True, False)), "add mul"),
        (lambda: glm.dmat2(1, 2, 3, 7), (2.0, glm.dmat2(2, 1, 1, 4)), "add sub mul truediv matmul"),
        (lambda: glm.mat3(2), (glm.mat3(5, 1, 2, 1, 7, 1, 2, 1, 8),), "truediv"),
        (lambda: glm.dmat4(1), (glm.dmat4(7, 1, 1, 1, 1, 5, 1, 1, 1, 1, 6, 1, 1, 1, 1, 11),), "truediv"),
        (lambda: glm.dquat(1, 2, 3, 4), (glm.dquat(5, 6, 7, 8),), "add sub mul matmul"),
        (lambda: glm.dquat(1, 2, 3, 4), (2.0,), "mul truediv matmul"),
        (lambda: glm.dmvec3(glm.dvec3(4, 7, 9)), (glm.dmat3(2), glm.dquat(1, 0, 0, 0)), "matmul"),
    )
    for make_value, operands, operations in cases:
        for name in operations.split():
            binary = getattr(operator, f"__{name}__")
            inplace = getattr(operator, f"__i{name}__")
            for operand in operands:
                value = make_value()
                expected = binary(value, operand)
                assert inplace(value, operand) is value
                assert value.to_tuple() == expected.to_tuple(), (type(value), name, operand)


@pytest.mark.skipif(sys.platform in ("emscripten", "wasi"), reason="requires subprocesses")
@pytest.mark.parametrize("operation", ["__itruediv__", "__ifloordiv__", "__imod__"])
def test_failed_inplace_division_leaves_the_value_intact(operation):
    free_threaded = sysconfig.get_config_var("Py_GIL_DISABLED")
    options = ("-X", f"gil={sys._xoptions.get('gil', '0')}") if free_threaded else ()
    run_in_fresh_interpreter(
        f"""
        import warnings
        from pyglm import glm

        vector = glm.dvec2(4, 8)
        divisor = glm.dvec2(2, 0)
        with warnings.catch_warnings():
            warnings.simplefilter("error", UserWarning)
            for value in (vector, glm.dmvec2(vector)):
                try:
                    getattr(value, {operation!r})(divisor)
                except UserWarning as error:
                    assert "float division by zero" in str(error)
                else:
                    raise AssertionError("the promoted warning did not propagate")
                assert vector.to_tuple() == value.to_tuple() == (4, 8)
        """,
        *options,
    )
