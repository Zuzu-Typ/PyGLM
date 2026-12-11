#pragma once

#include <Python.h>
#include <memory>

struct PyGLMReleaseRef {
	void operator()(PyObject* object) const { Py_DECREF(object); }
};

using PyGLMOwnedRef = std::unique_ptr<PyObject, PyGLMReleaseRef>;
