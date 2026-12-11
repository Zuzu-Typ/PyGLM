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
