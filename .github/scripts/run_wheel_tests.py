"""Run the installed-wheel suite in the interpreter selected by cibuildwheel."""

import subprocess
import sys
import sysconfig


if __name__ == "__main__":
    flags = ["-X", "gil=0"] if sysconfig.get_config_var("Py_GIL_DISABLED") else []
    raise SystemExit(subprocess.call([sys.executable, *flags, "-m", "pytest", *sys.argv[1:]]))
