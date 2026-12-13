#pragma once

#include "vec.h"

#include "mvec.h"

#include "mat.h"

#include "qua.h"

#include "glmArray.h"

static PyObject*
generic_to_bytes(PyObject* self, PyObject*) {
	PyGLMTypeObject* pto = (PyGLMTypeObject*)self->ob_type;
	PyGLMOwnedRef bytes(PyBytes_FromStringAndSize(NULL, pto->itemSize));
	if (!bytes) return NULL;
	if (!pto->copyDataOf(self, PyBytes_AS_STRING(bytes.get()))) {
		PyErr_SetString(PyExc_ValueError, "Vector view is not initialized.");
		return NULL;
	}
	return bytes.release();
}

static PyObject*
generic_copy(PyObject* self, PyObject*) {
	return PyObject_CallOneArg((PyObject*)Py_TYPE(self), self);
}

static PyObject*
generic_deepcopy(PyObject* self, PyObject* memo) {
	return memoize_copy(self, memo, generic_copy(self, NULL));
}

static PyObject*
generic_id(PyObject* self) {
	return PyGLM_INCREF(self);
}
