#pragma once

#include "../internal_functions/all.h"

template<typename Object>
struct PyGLMInplaceAccess {
	static PyGLMMutex* binding(Object*) { return NULL; }
	static PyObject* owner(Object* object) { return reinterpret_cast<PyObject*>(object); }
	static auto value(Object* object) -> decltype((object->super_type)) { return object->super_type; }
};

template<int L, typename T>
struct PyGLMInplaceAccess<mvec<L, T>> {
	static PyGLMMutex* binding(mvec<L, T>* view) { return &view->lock; }
	static PyObject* owner(mvec<L, T>* view) { return view->master; }
	static glm::vec<L, T>& value(mvec<L, T>* view) { return *view->super_type; }
};

// Keep view bindings stable while taking the value locks on their owners.
// The update reads and writes native values in one critical section.
template<typename Object, typename Operand, typename Update>
static bool PyGLM_update_native(Object* self, Operand* other, Update update) {
	using Left = PyGLMInplaceAccess<Object>;
	using Right = PyGLMInplaceAccess<Operand>;
	const PyGLMLockPair bindings(Left::binding(self), Right::binding(other));
	PyObject* left_owner = Left::owner(self);
	PyObject* right_owner = Right::owner(other);
	if (left_owner == NULL || right_owner == NULL) {
		PyErr_SetString(PyExc_ValueError, "Vector view is not initialized.");
		return true;
	}
	const PyGLMObjectLockPair values(left_owner, right_owner);
	return update(Left::value(self), Right::value(other));
}

template<typename T, typename Object, typename Update>
static bool PyGLM_update_scalar(Object* self, PyObject* other, Update update) {
	if (!PyGLM_Number_CanConvertWithoutCallbacks<T>(other)) return false;
	const T scalar = PyGLM_Number_FromPyObject<T>(other);
	if (PyErr_Occurred()) return true;
	using Access = PyGLMInplaceAccess<Object>;
	const PyGLMLockPair binding(Access::binding(self), NULL);
	PyObject* owner = Access::owner(self);
	if (owner == NULL) {
		PyErr_SetString(PyExc_ValueError, "Vector view is not initialized.");
		return true;
	}
	const PyGLMObjectLock values(owner);
	return update(Access::value(self), scalar);
}

template<typename Object>
static PyObject* PyGLM_inplace_result(Object* self) {
	return PyErr_Occurred() ? NULL : PyGLM_INCREF(reinterpret_cast<PyObject*>(self));
}

template<typename ValueObject, typename Object>
static PyObject* PyGLM_store_inplace_result(Object* self, PyGLMOwnedRef result) {
	if (Py_IS_NOTIMPLEMENTED(result.get())) return result.release();
	PyGLM_store_value(self, reinterpret_cast<ValueObject*>(result.get())->super_type);
	return PyGLM_INCREF(reinterpret_cast<PyObject*>(self));
}

#define PyGLM_DEFINE_INPLACE_OPERATOR(name, operation) \
struct name { \
	template<typename Value, typename Operand> \
	bool operator()(Value& value, const Operand& operand) const { \
		value = value operation operand; \
		return true; \
	} \
}

PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceAdd, +);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceSubtract, -);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceMultiply, *);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceDivide, /);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceLeftShift, <<);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceRightShift, >>);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceAnd, &);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceXor, ^);
PyGLM_DEFINE_INPLACE_OPERATOR(PyGLMInplaceOr, |);

#undef PyGLM_DEFINE_INPLACE_OPERATOR

template<typename T>
static bool PyGLM_zero_divisor(T value) {
	return value == 0;
}

template<glm::length_t L, typename T>
static bool PyGLM_zero_divisor(const glm::vec<L, T>& value) {
	return !glm::all(glm::vec<L, bool>(value));
}

template<glm::length_t C, glm::length_t R, typename T>
static bool PyGLM_zero_divisor(const glm::mat<C, R, T>& value) {
	for (glm::length_t i = 0; i < C; ++i) {
		if (PyGLM_zero_divisor(value[i])) return true;
	}
	return false;
}

template<typename T, typename Update>
struct PyGLMInplaceCheckedDivision {
	Update update;

	template<typename Value, typename Operand>
	bool operator()(Value& value, const Operand& operand) const {
		if (PyGLM_zero_divisor(operand)) {
			if (!std::numeric_limits<T>::is_iec559) {
				PyGLM_ZERO_DIVISION_ERROR;
				return true;
			}
			// A Python warning handler may reenter PyGLM. Let the
			// original implementation handle it after the locks drop.
			if (PyGLM_SHOW_WARNINGS.load(std::memory_order_relaxed) & (1u << PyGLM_FLOAT_ZERO_DIVISION_WARNING)) {
				return false;
			}
		}
		return update(value, operand);
	}
};

template<typename T, typename Update>
static PyGLMInplaceCheckedDivision<T, Update> PyGLM_check_inplace_divisor(Update update) {
	return {update};
}
