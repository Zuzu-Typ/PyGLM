#pragma once

#include <atomic>

#include "error_functions.h"

#define PyGLM_FREXP_WARNING					1 // This warning is deprecated
#define PyGLM_FLOAT_ZERO_DIVISION_WARNING	2
#define PyGLM_NO_REFERENCE_POSSIBLE_WARNING	3
#define PyGLM_OPERATOR_DEPRECATION_WARNING	4
#define PyGLM_OVERFLOW_WARNING				5
#define PyGLM_ARGUMENT_DEPRECATION_WARNING	6

static std::atomic<unsigned int> PyGLM_SHOW_WARNINGS{~0u};

PyDoc_STRVAR(silence_docstr,
	"silence(ID: int) -> None\n"
	"	Silence a PyGLM warning (or all using 0)."
);

static PyObject*
silence(PyObject*, PyObject* arg) {
	if (PyLong_Check(arg)) {
		int overflow;
		const long warning_id = PyLong_AsLongAndOverflow(arg, &overflow);
		if (overflow || warning_id < 0 || warning_id > PyGLM_ARGUMENT_DEPRECATION_WARNING) {
			PyErr_SetString(PyExc_ValueError, "the specified warning does not exist.");
			return NULL;
		}
		if (warning_id == 0) {
			PyGLM_SHOW_WARNINGS.store(0, std::memory_order_relaxed);
		}
		else {
			PyGLM_SHOW_WARNINGS.fetch_and(~(1u << warning_id), std::memory_order_relaxed);
		}
		Py_RETURN_NONE;
	}
	PyGLM_TYPEERROR_O("silence() requires an integer as it's argument, not ", arg);
	return NULL;
}