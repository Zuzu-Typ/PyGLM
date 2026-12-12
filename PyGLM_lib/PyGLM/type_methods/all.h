#pragma once

#include "vec.h"

#include "mvec.h"

#include "mat.h"

#include "qua.h"

#include "glmArray.h"

static PyObject*
generic_to_bytes(PyObject* self, PyObject*) {
	PyGLMTypeObject* pto = (PyGLMTypeObject*)self->ob_type;
	const PyGLMObjectLock guard(self);
	return PyBytes_FromStringAndSize(pto->getDataOf(self), pto->itemSize);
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
