#pragma once

#include "../all.h"

template<typename T>
static PyObject* decompose_values(PyObject* matrix, PyObject* scale, PyObject* orientation,
	PyObject* translation, PyObject* skew, PyObject* perspective) {
	const auto model = PyGLM_snapshot(reinterpret_cast<mat<4, 4, T>*>(matrix));
	glm::vec<3, T> scale_value, translation_value, skew_value;
	glm::qua<T> orientation_value;
	glm::vec<4, T> perspective_value;

	// GLM accepts the same vector for several outputs and can use those
	// aliasing writes during the calculation. Preserve that relationship.
	auto& translation_out = translation == scale ? scale_value : translation_value;
	auto& skew_out = skew == scale ? scale_value : skew == translation ? translation_out : skew_value;
	if (!glm::decompose(model, scale_value, orientation_value, translation_out, skew_out, perspective_value)) {
		Py_RETURN_FALSE;
	}

	PyGLM_store_value(reinterpret_cast<vec<3, T>*>(scale), scale_value);
	if (translation != scale) PyGLM_store_value(reinterpret_cast<vec<3, T>*>(translation), translation_value);
	if (skew != scale && skew != translation) PyGLM_store_value(reinterpret_cast<vec<3, T>*>(skew), skew_value);
	PyGLM_store_value(reinterpret_cast<qua<T>*>(orientation), orientation_value);
	PyGLM_store_value(reinterpret_cast<vec<4, T>*>(perspective), perspective_value);
	Py_RETURN_TRUE;
}

static PyObject*
decompose_(PyObject*, PyObject* args) {
	PyObject *arg1, *arg2, *arg3, *arg4, *arg5, *arg6;
	PyGLM_Arg_Unpack_6O(args, "decompose", arg1, arg2, arg3, arg4, arg5, arg6);
	if (Py_TYPE(arg1) == &hfmat4x4Type && Py_TYPE(arg2) == &hfvec3Type && Py_TYPE(arg3) == &hfquaType && Py_TYPE(arg4) == &hfvec3Type && Py_TYPE(arg5) == &hfvec3Type && Py_TYPE(arg6) == &hfvec4Type) {
		return decompose_values<float>(arg1, arg2, arg3, arg4, arg5, arg6);
	}
	if (Py_TYPE(arg1) == &hdmat4x4Type && Py_TYPE(arg2) == &hdvec3Type && Py_TYPE(arg3) == &hdquaType && Py_TYPE(arg4) == &hdvec3Type && Py_TYPE(arg5) == &hdvec3Type && Py_TYPE(arg6) == &hdvec4Type) {
		return decompose_values<double>(arg1, arg2, arg3, arg4, arg5, arg6);
	}
	PyErr_SetString(PyExc_TypeError, "Invalid argument types for decompose()");
	return NULL;
}

PyDoc_STRVAR(decompose_docstr,
	"decompose(modelMatrix: mat4, scale: vec3, orientation: quat, translation: vec3, skew: vec3,\n"
	"	perspective: vec4) -> bool\n"
	"	Decomposes a model matrix to translations, rotation and scale components.\n"
	"	Returns `True` on success."
);

#define DECOMPOSE_METHODS \
{ "decompose", (PyCFunction)decompose_, METH_VARARGS, decompose_docstr }
