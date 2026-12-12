from setuptools import Extension, setup

from os import path
import sys
import sysconfig

here = path.abspath(path.dirname(__file__))

with open(path.join(here, "VERSION"), encoding="utf-8") as file_:
    VERSION = file_.read().strip()

# The Windows headers need this macro supplied by the extension build.
define_macros = []
if sys.platform == "win32" and sysconfig.get_config_var("Py_GIL_DISABLED"):
    define_macros.append(("Py_GIL_DISABLED", "1"))

setup(
    ext_modules=[
        Extension(
            name="pyglm.glm",
            sources=["PyGLM_lib/PyGLM.cpp"],
            include_dirs=["PyGLM_lib/glm/"], 
            define_macros=define_macros,
            extra_compile_args=['-std=c++11', f'-DVERSION={VERSION}']
        ),
    ]
)
