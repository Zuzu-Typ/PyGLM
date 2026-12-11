#pragma once

#include "../compiler_setup.h"
#include "owned_ref.h"

enum class PyGLMCtype : size_t {
	FLOAT, DOUBLE, INT64, INT32, INT16, INT8, UINT64, UINT32, UINT16, UINT8, BOOL, COUNT
};

struct PyGLMState {
	PyObject* scalars[static_cast<size_t>(PyGLMCtype::COUNT)];
#if !(PyGLM_BUILD & PyGLM_NO_FUNCTIONS)
	PyObject* pointers[static_cast<size_t>(PyGLMCtype::COUNT)];
#endif
	PyObject* ctypes_void_p;
	PyObject* ctypes_cast;
};

extern PyModuleDef glmmodule;

static PyGLMState* PyGLM_module_state() {
	PyObject* module = PyState_FindModule(&glmmodule);
	return module ? static_cast<PyGLMState*>(PyModule_GetState(module)) : NULL;
}

static PyObject* PyGLM_ctypes_scalar(PyGLMCtype type) {
	const auto* state = PyGLM_module_state();
	return state ? state->scalars[static_cast<size_t>(type)] : NULL;
}

#if !(PyGLM_BUILD & PyGLM_NO_FUNCTIONS)
static PyObject* PyGLM_ctypes_pointer(PyGLMCtype type) {
	const auto* state = PyGLM_module_state();
	return state ? state->pointers[static_cast<size_t>(type)] : NULL;
}

static bool PyGLM_check_ctypes_pointer(PyObject* object, PyGLMCtype type) {
	PyObject* pointer_type = PyGLM_ctypes_pointer(type);
	return pointer_type != NULL && PyObject_TypeCheck(object, reinterpret_cast<PyTypeObject*>(pointer_type));
}
#endif

static bool PyGLM_is_ctypes_scalar(PyTypeObject* type) {
	const auto* state = PyGLM_module_state();
	if (state != NULL) {
		for (PyObject* scalar : state->scalars) {
			if (scalar == (PyObject*)type) {
				return true;
			}
		}
	}
	return false;
}

static PyObject* PyGLM_CtypesVoidP_FromVoidP(void* pointer) {
	const auto* state = PyGLM_module_state();
	if (state == NULL || state->ctypes_void_p == NULL) {
		PyErr_SetString(PyExc_RuntimeError, "PyGLM ctypes state is unavailable.");
		return NULL;
	}
	PyGLMOwnedRef address(PyLong_FromVoidPtr(pointer));
	if (!address) {
		return NULL;
	}
	return PyObject_CallFunctionObjArgs(state->ctypes_void_p, address.get(), NULL);
}

static PyObject* PyGLM_PinCtypesPointer(PyGLMOwnedRef pointer, PyObject* backing) {
	if (!pointer || PyObject_SetAttrString(pointer.get(), "_pyglm_buffer", backing) < 0) {
		return NULL;
	}
	return pointer.release();
}

static void* PyGLM_VoidP_FromCtypesP(PyObject* pointer) {
	const auto* state = PyGLM_module_state();
	if (state == NULL || state->ctypes_cast == NULL || state->ctypes_void_p == NULL) {
		PyErr_SetString(PyExc_RuntimeError, "PyGLM ctypes state is unavailable.");
		return NULL;
	}
	PyGLMOwnedRef cast(PyObject_CallFunctionObjArgs(state->ctypes_cast, pointer, state->ctypes_void_p, NULL));
	if (!cast) {
		return NULL;
	}
	PyGLMOwnedRef address(PyObject_GetAttrString(cast.get(), "value"));
	if (!address) {
		return NULL;
	}
	if (address.get() == Py_None) {
		PyErr_SetString(PyExc_ValueError, "NULL ctypes pointer.");
		return NULL;
	}
	return PyLong_AsVoidPtr(address.get());
}

#if !(PyGLM_BUILD & PyGLM_NO_FUNCTIONS)

static PyObject* PyGLM_ToCtypesP(void* pointer, PyObject* type, PyObject* backing) {
	PyGLMOwnedRef address(PyGLM_CtypesVoidP_FromVoidP(pointer));
	if (!address) {
		return NULL;
	}
	const auto* state = PyGLM_module_state();
	if (state == NULL || state->ctypes_cast == NULL || type == NULL) {
		PyErr_SetString(PyExc_RuntimeError, "PyGLM ctypes state is unavailable.");
		return NULL;
	}
	PyGLMOwnedRef cast(PyObject_CallFunctionObjArgs(state->ctypes_cast, address.get(), type, NULL));
	return PyGLM_PinCtypesPointer(std::move(cast), backing);
}
#endif