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

        def draw(_):
            return tuple(glm.linearRand(glm.vec3(0), glm.vec3(1)))

        with ThreadPoolExecutor(max_workers=4) as pool:
            for source in sources:
                expected = sorted(contents(source))
                for _ in range(20):
                    iterator = iter(source)
                    parts = [pool.submit(contents, iterator) for _ in range(4)]
                    assert sorted(item for part in parts for item in part.result()) == expected
                    assert next(iterator, None) is None

            if sys.platform == "win32":
                # The Windows C runtime has one random state per thread.
                seeds = range(312, 316)
                ready = Barrier(len(seeds))

                def draw_seeded(seed):
                    glm.setSeed(seed)
                    return [draw(i) for i in range(128)]

                def draw_on_worker(seed):
                    ready.wait(timeout=10)
                    return draw_seeded(seed)

                expected = [draw_seeded(seed) for seed in seeds]
                assert list(pool.map(draw_on_worker, seeds)) == expected
            else:
                glm.setSeed(312)
                expected = sorted(draw(i) for i in range(512))
                glm.setSeed(312)
                assert sorted(pool.map(draw, range(512))) == expected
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
