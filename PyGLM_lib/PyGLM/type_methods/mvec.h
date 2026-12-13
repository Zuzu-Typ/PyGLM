#pragma once

#include "../compiler_setup.h"

#include "../internal_functions/all.h"

#include "../types/mvec/all.h"

#include "vec.h"

static void
mvec_dealloc(PyObject* self)
{
	Py_XDECREF(((mvec_helper*)self)->master);
	self->ob_type->tp_free(self);
}

template<int L, typename T>
static PyObject*
mvec_new(PyTypeObject* type, PyObject*, PyObject*)
{
	mvec<L, T>* self = (mvec<L, T>*)type->tp_alloc(type, 0);
	if (self != NULL) {
		//constexpr uint8_t info_type = get_type_helper_type<T>();
		//constexpr uint8_t info = L | (info_type << PyGLM_TYPE_INFO_VEC_TYPE_OFFSET);
		//self->info = info;
		self->master = NULL;
		self->super_type = NULL;
	}

	return (PyObject*)self;
}

template<int L, typename T>
static bool mvec_bind_locked(mvec<L, T>* self, PyGLMOwnedRef& master, glm::vec<L, T>* value,
	PyGLMOwnedRef& previous) {
	if (self->exports != 0) return false;
	previous.reset(self->master);
	self->master = master.release();
	self->super_type = value;
	return true;
}

template<int L, typename T>
static int mvec_bind(mvec<L, T>* self, PyGLMOwnedRef master, glm::vec<L, T>* value) {
	PyGLMOwnedRef previous;
	{
		const PyGLMLock guard(self->lock);
		if (mvec_bind_locked(self, master, value, previous)) return 0;
	}
	PyErr_SetString(PyExc_BufferError, "Cannot rebind a vector view while its storage is exported.");
	return -1;
}

template<int L, typename T>
static int
mvec_init(mvec<L, T>* self, PyObject* args, PyObject* kwds)
{
	PyGLMOwnedRef master;
	if (PyTuple_GET_SIZE(args) == 1 && Py_TYPE(PyTuple_GET_ITEM(args, 0)) == PyGLM_VEC_TYPE<L, T>()) {
		master.reset(PyGLM_INCREF(PyTuple_GET_ITEM(args, 0)));
	}
	else {
		if (PyTuple_GET_SIZE(args) || kwds) {
			PyErr_SetString(PyExc_TypeError, "Invalid arguments for mvec(). Expected no arguments or a vector to reference.");
			return -1;
		}
		master.reset(vec_new<L, T>(PyGLM_VEC_TYPE<L, T>(), NULL, NULL));
		if (!master) {
			return -1;
		}
	}
	auto* value = &reinterpret_cast<vec<L, T>*>(master.get())->super_type;
	return mvec_bind(self, std::move(master), value);
}

// unaryfunc
template<int L, typename T>
static PyObject *
mvec_neg(mvec<L, T> *obj)
{
	return pack_vec<L, T>(-PyGLM_snapshot(obj));
}

template<int L, typename T>
static PyObject *
mvec_pos(mvec<L, T> *obj)
{
	return pack_vec<L, T>(PyGLM_snapshot(obj));
}

template<int L, typename T>
static PyObject *
mvec_abs(mvec<L, T> *obj)
{
	return pack_vec<L, T>(glm::abs(PyGLM_snapshot(obj)));
}

template<int L, typename T>
static PyObject*
mvec_invert(mvec<L, T>* obj)
{
	return pack_vec<L, T>(~PyGLM_snapshot(obj));
}

// binaryfunc
template<int L, typename T>
static PyObject *
mvec_add(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar + PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for +: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o + PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o + o2);
}

template<int L, typename T>
static PyObject *
mvec_sub(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar - PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for -: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o - PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o - o2);
}

template<int L, typename T>
static PyObject *
mvec_mul(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar * PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for *: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o * PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o * o2);
}

template<int L, typename T>
static PyObject *
mvec_div(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		if (PyErr_Occurred()) return NULL;
		const auto divisor = PyGLM_snapshot((mvec<L, T>*)obj2);
		if (!std::numeric_limits<T>::is_iec559 && !glm::all(glm::vec<L, bool>(divisor))) {
			PyGLM_ZERO_DIVISION_ERROR;
			return NULL;
		}
		return pack_vec<L, T>(scalar / divisor);
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for /: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		T o2 = PyGLM_Number_FromPyObject<T>(obj2);
		if (o2 == (T)0) {
			PyGLM_ZERO_DIVISION_ERROR_T(T);
		}
		return pack_vec<L, T>(o / o2);
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	if (!glm::all((glm::vec<L, bool>)o2)) {
		PyGLM_ZERO_DIVISION_ERROR_T(T);
	}

	// obj1 and obj2 can be interpreted as a mvec
	return  pack_vec<L, T>(o / o2);
}

template<int L, typename T>
static PyObject *
imvec_floordiv(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		PyObject* temp = pack_vec(glm::vec<L, T>(PyGLM_Number_FromPyObject<T>(obj1)));
		PyObject* result = imvec_floordiv<L, T>(temp, obj2);
		Py_DECREF(temp);
		return result;
	}

	if (PyGLM_Number_Check(obj2)) { // obj2 is a scalar, obj1 is self
		PyObject* temp = pack_vec(glm::vec<L, T>(PyGLM_Number_FromPyObject<T>(obj2)));
		PyObject* result = imvec_floordiv<L, T>(obj1, temp);
		Py_DECREF(temp);
		return result;
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for /: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	if (!glm::all((glm::vec<L, bool>)o2)) {
		PyGLM_ZERO_DIVISION_ERROR_T(T);
	}

	// obj1 and obj2 can be interpreted as a mvec
	return  pack_vec<L, T>(ivec_floordivmod(o, o2));
}

template<int L, typename T>
static PyObject *
mvec_mod(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		if (PyErr_Occurred()) return NULL;
		const auto divisor = PyGLM_snapshot((mvec<L, T>*)obj2);
		if (!std::numeric_limits<T>::is_iec559 && !glm::all(glm::vec<L, bool>(divisor))) {
			PyGLM_ZERO_DIVISION_ERROR;
			return NULL;
		}
		return pack_vec<L, T>(glm::mod(glm::vec<L, T>(scalar), divisor));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for %: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		T o2 = PyGLM_Number_FromPyObject<T>(obj2);
		if (o2 == (T)0) {
			PyGLM_ZERO_DIVISION_ERROR_T(T);
		}
		return pack_vec<L, T>(glm::mod(o, glm::vec<L, T>(o2)));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	if (!glm::all((glm::vec<L, bool>)o2)) {
		PyGLM_ZERO_DIVISION_ERROR_T(T);
	}

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(glm::mod(o, o2));
}

template<int L, typename T>
static PyObject *
mvec_floordiv(PyObject *obj1, PyObject *obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		if (PyErr_Occurred()) return NULL;
		const auto divisor = PyGLM_snapshot((mvec<L, T>*)obj2);
		if (!std::numeric_limits<T>::is_iec559 && !glm::all(glm::vec<L, bool>(divisor))) {
			PyGLM_ZERO_DIVISION_ERROR;
			return NULL;
		}
		return pack_vec<L, T>(floor(scalar / divisor));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for //: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		T o2 = PyGLM_Number_FromPyObject<T>(obj2);
		if (o2 == (T)0) {
			PyGLM_ZERO_DIVISION_ERROR_T(T);
		}
		return pack_vec<L, T>(floor(o / o2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	if (!glm::all((glm::vec<L, bool>)o2)) {
		PyGLM_ZERO_DIVISION_ERROR_T(T);
	}

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(floor(o / o2));
}

template<int L, typename T>
static PyObject *
mvec_divmod(PyObject * obj1, PyObject * obj2) {
	PyObject *arg1, *arg2;
	arg1 = mvec_floordiv<L, T>(obj1, obj2);
	arg2 = mvec_mod<L, T>(obj1, obj2);
	if (arg1 == NULL || arg2 == NULL) {
		return NULL;
	}
	PyObject* out = PyTuple_Pack(2, arg1, arg2);
	Py_DECREF(arg1);
	Py_DECREF(arg2);
	return out;
}

template<int L, typename T>
static PyObject*
mvec_lshift(PyObject* obj1, PyObject* obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar << PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for <<: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o << PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o << o2);
}

template<int L, typename T>
static PyObject*
mvec_rshift(PyObject* obj1, PyObject* obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar >> PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for >>: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o >> PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o >> o2);
}

template<int L, typename T>
static PyObject*
mvec_and(PyObject* obj1, PyObject* obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar & PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for &: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o & PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o & o2);
}

template<int L, typename T>
static PyObject*
mvec_or(PyObject* obj1, PyObject* obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar | PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for |: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o | PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o | o2);
}

template<int L, typename T>
static PyObject*
mvec_xor(PyObject* obj1, PyObject* obj2)
{
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		const auto scalar = PyGLM_Number_FromPyObject<T>(obj1);
		return pack_vec<L, T>(scalar ^ PyGLM_snapshot((mvec<L, T>*)obj2));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for ^: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		return pack_vec<L, T>(o ^ PyGLM_Number_FromPyObject<T>(obj2));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	return pack_vec<L, T>(o ^ o2);
}

// ternaryfunc
template<int L, typename T>
static PyObject *
mvec_pow(PyObject * obj1, PyObject * obj2, PyObject * obj3) {
	if (PyGLM_Number_Check(obj1)) { // obj1 is a scalar, obj2 is self
		T f = PyGLM_Number_FromPyObject<T>(obj1);

		if (obj3 == Py_None) {
			return pack_vec<L, T>(glm::pow(glm::vec<L, T>(f), PyGLM_snapshot((mvec<L, T>*)obj2)));
		}

		if (PyGLM_Number_Check(obj3)) {
			T f2 = PyGLM_Number_FromPyObject<T>(obj3);
			return pack_vec<L, T>(glm::mod(glm::pow(glm::vec<L, T>(f), PyGLM_snapshot((mvec<L, T>*)obj2)), glm::vec<L, T>(f2)));
		}

		PyGLM_PTI_Init2(obj3, (get_vec_PTI_info<L, T>()));

		if (PyGLM_PTI_IsNone(2)) {
			PyGLM_TYPEERROR_O("unsupported operand type(s) for **: ", obj3);
			return NULL;
		}

		glm::vec<L, T> o3 = PyGLM_Vec_PTI_Get2(L, T, obj3);

		return pack_vec<L, T>(glm::mod(glm::pow(glm::vec<L, T>(f), PyGLM_snapshot((mvec<L, T>*)obj2)), o3));
	}

	PyGLM_PTI_Init0(obj1, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(0)) { // obj1 is not supported.
		PyGLM_TYPEERROR_O("unsupported operand type(s) for **: 'glm.vec' and ", obj1);
		return NULL;
	}

	glm::vec<L, T> o = PyGLM_Vec_PTI_Get0(L, T, obj1);

	if (PyGLM_Number_Check(obj2)) { // obj1 is self, obj2 is a scalar
		T f = PyGLM_Number_FromPyObject<T>(obj2);

		if (obj3 == Py_None) {
			return pack_vec<L, T>(glm::pow(o, glm::vec<L, T>(f)));
		}

		if (PyGLM_Number_Check(obj3)) {
			T f2 = PyGLM_Number_FromPyObject<T>(obj3);
			return pack_vec<L, T>(glm::mod(glm::pow(o, glm::vec<L, T>(f)), glm::vec<L, T>(f2)));
		}

		PyGLM_PTI_Init2(obj3, (get_vec_PTI_info<L, T>()));

		if (PyGLM_PTI_IsNone(2)) {
			PyGLM_TYPEERROR_O("unsupported operand type(s) for **: ", obj3);
			return NULL;
		}

		glm::vec<L, T> o3 = PyGLM_Vec_PTI_Get2(L, T, obj3);

		return pack_vec<L, T>(glm::mod(glm::pow(o, glm::vec<L, T>(f)), o3));
	}

	PyGLM_PTI_Init1(obj2, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) { // obj1 is self, obj2 is something else (maybe it knows how to do the operation)
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, obj2);

	// obj1 and obj2 can be interpreted as a mvec
	if (obj3 == Py_None) {
		return pack_vec<L, T>(glm::pow(o, o2));
	}

	if (PyGLM_Number_Check(obj3)) {
		T f2 = PyGLM_Number_FromPyObject<T>(obj3);
		return pack_vec<L, T>(glm::mod(glm::pow(o, o2), glm::vec<L, T>(f2)));
	}

	PyGLM_PTI_Init2(obj3, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(2)) {
		PyGLM_TYPEERROR_O("unsupported operand type(s) for **: ", obj3);
		return NULL;
	}

	glm::vec<L, T> o3 = PyGLM_Vec_PTI_Get2(L, T, obj3);

	return pack_vec<L, T>(glm::mod(glm::pow(o, o2), o3));
}

static PyObject*
mvec_matmul(PyObject* obj1, PyObject* obj2)
{
	PyObject* out = PyNumber_Multiply(obj1, obj2);
	if (out == NULL) {
		PyGLM_TYPEERROR_2O("unsupported operand type(s) for @: ", obj1, obj2);
	}
	return out;
}

// inplace
// binaryfunc
template<int L, typename T>
static PyObject *
mvec_iadd(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_add<L, T>,
		PyGLMInplaceAdd{});
}

template<int L, typename T>
static PyObject *
mvec_isub(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_sub<L, T>,
		PyGLMInplaceSubtract{});
}

template<int L, typename T>
static PyObject *
mvec_imul(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_mul<L, T>,
		PyGLMInplaceMultiply{});
}

template<int L, typename T>
static PyObject *
mvec_idiv(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, PyGLM_inplace_vector_division<mvec_div<L, T>>,
		PyGLM_check_inplace_divisor<T>(PyGLMInplaceDivide{}));
}

template<int L, typename T>
static PyObject *
mvec_imod(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, PyGLM_inplace_vector_division<mvec_mod<L, T>>,
		PyGLM_check_inplace_divisor<T>(PyGLMInplaceVectorRemainder<L, T>{}));
}

template<int L, typename T>
static PyObject *
mvec_ifloordiv(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, PyGLM_inplace_vector_division<mvec_floordiv<L, T>>,
		PyGLM_check_inplace_divisor<T>(PyGLMInplaceFloorDivide{}));
}

template<int L, typename T>
static PyObject *
imvec_ifloordiv(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, PyGLM_inplace_vector_division<imvec_floordiv<L, T>>,
		PyGLM_check_inplace_divisor<T>(PyGLMInplaceIntegerFloorDivide<L, T>{}));
}

template<int L, typename T>
struct mvec_rebind_product {
	mvec<L, T>* self;
	PyGLMOwnedRef& previous;

	bool bind(const glm::vec<L, T>& product) const {
		PyGLMOwnedRef master(pack_vec(product));
		if (!master) return true;
		auto* value = &reinterpret_cast<vec<L, T>*>(master.get())->super_type;
		if (!mvec_bind_locked(self, master, value, previous)) {
			PyErr_SetString(PyExc_BufferError, "Cannot rebind a vector view while its storage is exported.");
		}
		return true;
	}

	template<typename Operand>
	bool operator()(const glm::vec<L, T>& left, const Operand& right) const {
		return bind(left * right);
	}

	bool operator()(const glm::vec<L, T>& left, const glm::mat<L, L, T>& right) const {
		return bind(glm::custom::mat_mul(left, right));
	}
};

template<int L, typename T>
static bool mvec_try_rebind_quaternion(mvec<L, T>* self, PyObject* other, mvec_rebind_product<L, T> update,
	std::true_type) {
	return PyGLM_Qua_CheckExact(T, other) && PyGLM_update_native(self, reinterpret_cast<qua<T>*>(other), update);
}

template<int L, typename T>
static bool mvec_try_rebind_quaternion(mvec<L, T>*, PyObject*, mvec_rebind_product<L, T>, std::false_type) {
	return false;
}

template<int L, typename T>
static PyObject*
mvec_imatmul(mvec<L, T>* self, PyObject* obj)
{
	if (Py_TYPE(reinterpret_cast<PyObject*>(self)) == PyGLM_MVEC_TYPE<L, T>()) {
		// Decref the original owner after unlocking both view bindings.
		PyGLMOwnedRef previous;
		const mvec_rebind_product<L, T> update{self, previous};
		using CanRotate = std::integral_constant<bool, std::is_floating_point<T>::value && (L == 3 || L == 4)>;
		if (PyGLM_try_update_vector<L, T>(self, obj, update) ||
			(PyGLM_Mat_CheckExact(L, L, T, obj) &&
				PyGLM_update_native(self, reinterpret_cast<mat<L, L, T>*>(obj), update)) ||
			mvec_try_rebind_quaternion(self, obj, update, CanRotate{})) {
			return PyGLM_inplace_result(self);
		}
	}
	PyGLMOwnedRef result(mvec_matmul((PyObject*)self, obj));
	if (Py_IS_NOTIMPLEMENTED(result.get())) return result.release();
	if (!PyGLM_Vec_Check(L, T, result.get())) Py_RETURN_NOTIMPLEMENTED;
	if (result.get() == (PyObject*)self) return result.release();

	PyGLMOwnedRef master;
	glm::vec<L, T>* value;
	if (Py_TYPE(result.get()) == PyGLM_MVEC_TYPE<L, T>()) {
		auto* view = reinterpret_cast<mvec<L, T>*>(result.get());
		const PyGLMLock guard(view->lock);
		Py_XINCREF(view->master);
		master.reset(view->master);
		value = view->super_type;
	}
	else {
		value = &reinterpret_cast<vec<L, T>*>(result.get())->super_type;
		master = std::move(result);
	}
	if (!master) {
		PyErr_SetString(PyExc_ValueError, "Cannot rebind to an uninitialized vector view.");
		return NULL;
	}
	if (mvec_bind(self, std::move(master), value) < 0) return NULL;
	return PyGLM_INCREF((PyObject*)self);
}

template<int L, typename T>
static PyObject*
mvec_ilshift(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_lshift<L, T>,
		PyGLMInplaceLeftShift{});
}

template<int L, typename T>
static PyObject*
mvec_irshift(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_rshift<L, T>,
		PyGLMInplaceRightShift{});
}

template<int L, typename T>
static PyObject*
mvec_iand(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_and<L, T>,
		PyGLMInplaceAnd{});
}

template<int L, typename T>
static PyObject*
mvec_ixor(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_xor<L, T>,
		PyGLMInplaceXor{});
}

template<int L, typename T>
static PyObject*
mvec_ior(mvec<L, T>* self, PyObject* other)
{
	return PyGLM_vector_inplace<L, T>(self, other, mvec_or<L, T>,
		PyGLMInplaceOr{});
}

// ternaryfunc
template<int L, typename T>
static PyObject *
mvec_ipow(mvec<L, T>* self, PyObject* other, PyObject*)
{
	return PyGLM_vector_inplace<L, T>(self, other,
		[](PyObject* left, PyObject* right) { return mvec_pow<L, T>(left, right, Py_None); },
		PyGLMInplacePower<L, T>{});
}

template<typename T>
static PyObject *
mvec2_str(mvec<2, T>* self)
{
	const auto components = PyGLM_snapshot(self);
	const char* name = PyGLM_GET_NAME(((PyObject*)self)->ob_type->tp_name);
	size_t required_space = 32 + strlen(name);
	char * out = (char*)PyMem_Malloc((required_space) * sizeof(char));
	PyGLM_format_numbers(out, required_space, "%s( %12.6g, %12.6g )", name, (double)components.x, (double)components.y);
	PyObject* po = PyUnicode_FromString(out);
	PyMem_Free(out);
	return po;
}

template<typename T>
static PyObject *
mvec3_str(mvec<3, T>* self)
{
	const auto components = PyGLM_snapshot(self);
	const char* name = PyGLM_GET_NAME(((PyObject*)self)->ob_type->tp_name);
	size_t required_space = 46 + strlen(name);
	char * out = (char*)PyMem_Malloc((required_space) * sizeof(char));
	PyGLM_format_numbers(out, required_space, "%s( %12.6g, %12.6g, %12.6g )", name, (double)components.x, (double)components.y, (double)components.z);
	PyObject* po = PyUnicode_FromString(out);
	PyMem_Free(out);
	return po;
}

template<typename T>
static PyObject *
mvec4_str(mvec<4, T>* self)
{
	const auto components = PyGLM_snapshot(self);
	const char* name = PyGLM_GET_NAME(((PyObject*)self)->ob_type->tp_name);
	size_t required_space = 60 + strlen(name);
	char * out = (char*)PyMem_Malloc((required_space) * sizeof(char));
	PyGLM_format_numbers(out, required_space, "%s( %12.6g, %12.6g, %12.6g, %12.6g )", name, (double)components.x, (double)components.y, (double)components.z, (double)components.w);
	PyObject* po = PyUnicode_FromString(out);
	PyMem_Free(out);
	return po;
}

template<int L>
static Py_ssize_t mvec_len(PyObject *) {
	return (Py_ssize_t)L;
}

template<typename T>
static PyObject* mvec2_sq_item(mvec<2, T> * self, Py_ssize_t index) {
	const auto components = PyGLM_snapshot(self);
	switch (index) {
	case 0:
		return PyGLM_PyObject_FromNumber<T>((T)components.x);
	case 1:
		return PyGLM_PyObject_FromNumber<T>((T)components.y);
	default:
		PyErr_SetString(PyExc_IndexError, "index out of range");
		return NULL;
	}
}

template<typename T>
static PyObject* mvec3_sq_item(mvec<3, T> * self, Py_ssize_t index) {
	const auto components = PyGLM_snapshot(self);
	switch (index) {
	case 0:
		return PyGLM_PyObject_FromNumber<T>((T)components.x);
	case 1:
		return PyGLM_PyObject_FromNumber<T>((T)components.y);
	case 2:
		return PyGLM_PyObject_FromNumber<T>((T)components.z);
	default:
		PyErr_SetString(PyExc_IndexError, "index out of range");
		return NULL;
	}
}

template<typename T>
static PyObject* mvec4_sq_item(mvec<4, T> * self, Py_ssize_t index) {
	const auto components = PyGLM_snapshot(self);
	switch (index) {
	case 0:
		return PyGLM_PyObject_FromNumber<T>((T)components.x);
	case 1:
		return PyGLM_PyObject_FromNumber<T>((T)components.y);
	case 2:
		return PyGLM_PyObject_FromNumber<T>((T)components.z);
	case 3:
		return PyGLM_PyObject_FromNumber<T>((T)components.w);
	default:
		PyErr_SetString(PyExc_IndexError, "index out of range");
		return NULL;
	}
}

template<typename T>
static int mvec2_sq_ass_item(mvec<2, T> * self, Py_ssize_t index, PyObject * value) {
	T f;
	if (PyGLM_Number_Check(value)) {
		f = PyGLM_Number_FromPyObject<T>(value);
	}
	else {
		PyGLM_TYPEERROR_O("must be a real number, not ", value);
		return -1;
	}
	const PyGLMViewLock guard(self);
	switch (index) {
	case 0:
		self->super_type->x = f;
		return 0;
	case 1:
		self->super_type->y = f;
		return 0;
	default:
		PyErr_SetString(PyExc_IndexError, "index out of range");
		return -1;
	}
}

template<typename T>
static int mvec3_sq_ass_item(mvec<3, T> * self, Py_ssize_t index, PyObject * value) {
	T f;
	if (PyGLM_Number_Check(value)) {
		f = PyGLM_Number_FromPyObject<T>(value);
	}
	else {
		PyGLM_TYPEERROR_O("must be a real number, not ", value);
		return -1;
	}
	const PyGLMViewLock guard(self);
	switch (index) {
	case 0:
		self->super_type->x = f;
		return 0;
	case 1:
		self->super_type->y = f;
		return 0;
	case 2:
		self->super_type->z = f;
		return 0;
	default:
		PyErr_SetString(PyExc_IndexError, "index out of range");
		return -1;
	}
}

template<typename T>
static int mvec4_sq_ass_item(mvec<4, T> * self, Py_ssize_t index, PyObject * value) {
	T f;
	if (PyGLM_Number_Check(value)) {
		f = PyGLM_Number_FromPyObject<T>(value);
	}
	else {
		PyGLM_TYPEERROR_O("must be a real number, not ", value);
		return -1;
	}
	const PyGLMViewLock guard(self);
	switch (index) {
	case 0:
		self->super_type->x = f;
		return 0;
	case 1:
		self->super_type->y = f;
		return 0;
	case 2:
		self->super_type->z = f;
		return 0;
	case 3:
		self->super_type->w = f;
		return 0;
	default:
		PyErr_SetString(PyExc_IndexError, "index out of range");
		return -1;
	}
}

template<int L, typename T>
static int mvec_contains(mvec<L, T> * self, PyObject * value) {
	if (PyGLM_Number_Check(value)) {
		T f = PyGLM_Number_FromPyObject<T>(value);
		const auto components = PyGLM_snapshot(self);
		bool contains = false;
		for (int i = 0; i < L; i++) {
			if (f == components[i]) {
				contains = true;
				break;
			}
		}
		return (int)contains;
	}
	return 0;

}

template<int L, typename T>
static PyObject * mvec_richcompare(mvec<L, T> * self, PyObject * other, int comp_type) {
	PyGLM_PTI_Init1(other, (get_vec_PTI_info<L, T>()));

	if (PyGLM_PTI_IsNone(1)) {
		if (comp_type == Py_EQ) {
			Py_RETURN_FALSE;
		}
		if (comp_type == Py_NE) {
			Py_RETURN_TRUE;
		}
		Py_RETURN_NOTIMPLEMENTED;
	}

	glm::vec<L, T> o2 = PyGLM_Vec_PTI_Get1(L, T, other);

	const auto components = PyGLM_snapshot(self);
	switch (comp_type) {
	case Py_EQ:
		if (components == o2) Py_RETURN_TRUE;
		else Py_RETURN_FALSE;
		break;
	case Py_NE:
		if (components != o2) Py_RETURN_TRUE;
		else Py_RETURN_FALSE;
		break;
	case Py_LT:
		return pack_vec<L, T>(glm::lessThan(components, o2));
		break;
	case Py_LE:
		return pack_vec<L, T>(glm::lessThanEqual(components, o2));
		break;
	case Py_GT:
		return pack_vec<L, T>(glm::greaterThan(components, o2));
		break;
	case Py_GE:
		return pack_vec<L, T>(glm::greaterThanEqual(components, o2));
		break;
	default:
		Py_RETURN_NOTIMPLEMENTED;
	}
}

template<typename T>
static bool unswizzle_mvec(const glm::vec<2, T>& components, char c, T& out) {
	if (c == 'x' || c == 'r' || c == 's') {
		out = components.x;
		return true;
	}
	if (c == 'y' || c == 'g' || c == 't') {
		out = components.y;
		return true;
	}
	return false;
}

template<typename T>
static bool unswizzle_mvec(const glm::vec<3, T>& components, char c, T& out) {
	if (c == 'x' || c == 'r' || c == 's') {
		out = components.x;
		return true;
	}
	if (c == 'y' || c == 'g' || c == 't') {
		out = components.y;
		return true;
	}
	if (c == 'z' || c == 'b' || c == 'q') {
		out = components.z;
		return true;
	}
	return false;
}

template<typename T>
static bool unswizzle_mvec(const glm::vec<4, T>& components, char c, T& out) {
	if (c == 'x' || c == 'r' || c == 's') {
		out = components.x;
		return true;
	}
	if (c == 'y' || c == 'g' || c == 't') {
		out = components.y;
		return true;
	}
	if (c == 'z' || c == 'b' || c == 'q') {
		out = components.z;
		return true;
	}
	if (c == 'w' || c == 'a' || c == 'p') {
		out = components.w;
		return true;
	}
	return false;
}

template<typename T>
static T& unswizzle2_mvec(mvec<1, T> * self, char c, bool& success) {
	if (c == 'x' || c == 'r' || c == 's') {
		success = success && true;
		return self->super_type->x;
	}
	success = false;
	return self->super_type->x;
}

template<typename T>
static T& unswizzle2_mvec(mvec<2, T> * self, char c, bool& success) {
	if (c == 'x' || c == 'r' || c == 's') {
		success = success && true;
		return self->super_type->x;
	}
	if (c == 'y' || c == 'g' || c == 't') {
		success = success && true;
		return self->super_type->y;
	}
	success = false;
	return self->super_type->x;
}

template<typename T>
static T& unswizzle2_mvec(mvec<3, T> * self, char c, bool& success) {
	if (c == 'x' || c == 'r' || c == 's') {
		success = success && true;
		return self->super_type->x;
	}
	if (c == 'y' || c == 'g' || c == 't') {
		success = success && true;
		return self->super_type->y;
	}
	if (c == 'z' || c == 'b' || c == 'q') {
		success = success && true;
		return self->super_type->z;
	}
	success = false;
	return self->super_type->x;
}

template<typename T>
static T& unswizzle2_mvec(mvec<4, T> * self, char c, bool& success) {
	if (c == 'x' || c == 'r' || c == 's') {
		success = success && true;
		return self->super_type->x;
	}
	if (c == 'y' || c == 'g' || c == 't') {
		success = success && true;
		return self->super_type->y;
	}
	if (c == 'z' || c == 'b' || c == 'q') {
		success = success && true;
		return self->super_type->z;
	}
	if (c == 'w' || c == 'a' || c == 'p') {
		success = success && true;
		return self->super_type->w;
	}
	success = false;
	return self->super_type->x;
}

//template<int L, typename T>
//static bool unswizzle_mvec(mvec<L, T>* self, char c, T& out) {
//	if (L == 2) {
//		return unswizzle_mvec2<T>(self, c, out);
//	}
//	if (L == 3) {
//		return unswizzle_mvec3<T>(self, c, out);
//	}
//	return unswizzle_mvec4<T>(self, c, out);
//}

template<int L, typename T>
static PyObject * mvec_getattr(PyObject * obj, PyObject * name) {
	Py_ssize_t len;
	char* name_as_ccp;
	PyObject* asciiString = PyUnicode_AsASCIIString(name);
	if (asciiString == NULL)
		return NULL;
	if (PyBytes_AsStringAndSize(asciiString, &name_as_ccp, &len) != 0) {
		Py_DECREF(asciiString);
		return NULL;
	}
	
	PyObject * result = NULL;
	if (len >= 4 && name_as_ccp[0] == '_' && name_as_ccp[1] == '_' && name_as_ccp[len - 1] == '_' && name_as_ccp[len - 2] == '_') {
		result = PyObject_GenericGetAttr(obj, name);
	}
	else if (len == 1) {
		const auto components = PyGLM_snapshot((mvec<L, T>*)obj);
		T x;
		if (unswizzle_mvec(components, name_as_ccp[0], x)) {
			result = PyGLM_PyObject_FromNumber<T>((T)x);
		}
	}
	else if (len == 2) {
		const auto components = PyGLM_snapshot((mvec<L, T>*)obj);
		T x;
		T y;
		if (unswizzle_mvec(components, name_as_ccp[0], x) && unswizzle_mvec(components, name_as_ccp[1], y)) {
			result = pack_vec<2, T>(glm::vec<2, T>(x, y));
		}
	}
	else if (len == 3) {
		const auto components = PyGLM_snapshot((mvec<L, T>*)obj);
		T x;
		T y;
		T z;
		if (unswizzle_mvec(components, name_as_ccp[0], x) && unswizzle_mvec(components, name_as_ccp[1], y) && unswizzle_mvec(components, name_as_ccp[2], z)) {
			result = pack_vec<3, T>(glm::vec<3, T>(x, y, z));
		}
	}
	else if (len == 4) {
		const auto components = PyGLM_snapshot((mvec<L, T>*)obj);
		T x;
		T y;
		T z;
		T w;
		if (unswizzle_mvec(components, name_as_ccp[0], x) && unswizzle_mvec(components, name_as_ccp[1], y) && unswizzle_mvec(components, name_as_ccp[2], z) && unswizzle_mvec(components, name_as_ccp[3], w)) {
			result = pack_vec<4, T>(glm::vec<4, T>(x, y, z, w));
		}
	}
	Py_DECREF(asciiString);
	if (result == NULL)   return PyObject_GenericGetAttr(obj, name);
	else                  return result;
}

template<int L, typename T>
static int mvec_setattr(PyObject * obj, PyObject * name, PyObject* value) {
	if (value == NULL) {
		PyErr_SetString(PyExc_NotImplementedError, "deleting components is not permitted.");
		return -1;
	}

	PyObject* asciiString = PyUnicode_AsASCIIString(name);
	char* name_as_ccp = PyBytes_AsString(asciiString);
	size_t len = strlen(name_as_ccp);

	bool success = true;
	if (PyGLM_Number_Check(value)) {
		T v = PyGLM_Number_FromPyObject<T>(value);
		if (len == 1) {
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			if (success) {
				x = v;
			}
		}
		else if (len == 2) {
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			T& y = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[1], success);
			if (success) {
				x = v;
				y = v;
			}
		}
		else if (len == 3) {
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			T& y = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[1], success);
			T& z = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[2], success);
			if (success) {
				x = v;
				y = v;
				z = v;
			}
		}
		else if (len == 4) {
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			T& y = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[1], success);
			T& z = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[2], success);
			T& w = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[3], success);
			if (success) {
				x = v;
				y = v;
				z = v;
				w = v;
			}
		}
	}
	else {
		PyGLM_PTI_Init0(value, PyGLM_T_VEC | PyGLM_SHAPE_ALL | PyGLM_PTI_GetDT(T));
		if (len == 1 && PyGLM_Vec_PTI_Check0(1, T, value)) {
			glm::vec<1, T> v = PyGLM_Vec_PTI_Get0(1, T, value);
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			if (success) {
				x = v.x;
			}
		}
		else if (len == 2 && PyGLM_Vec_PTI_Check0(2, T, value)) {
			glm::vec<2, T> v = PyGLM_Vec_PTI_Get0(2, T, value);
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			T& y = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[1], success);
			if (success) {
				x = v.x;
				y = v.y;
			}
		}
		else if (len == 3 && PyGLM_Vec_PTI_Check0(3, T, value)) {
			glm::vec<3, T> v = PyGLM_Vec_PTI_Get0(3, T, value);
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			T& y = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[1], success);
			T& z = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[2], success);
			if (success) {
				x = v.x;
				y = v.y;
				z = v.z;
			}
		}
		else if (len == 4 && PyGLM_Vec_PTI_Check0(4, T, value)) {
			glm::vec<4, T> v = PyGLM_Vec_PTI_Get0(4, T, value);
			const PyGLMViewLock guard((mvec<L, T>*)obj);
			T& x = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[0], success);
			T& y = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[1], success);
			T& z = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[2], success);
			T& w = unswizzle2_mvec((mvec<L, T>*)obj, name_as_ccp[3], success);
			if (success) {
				x = v.x;
				y = v.y;
				z = v.z;
				w = v.w;
			}
		}
	}
	
	Py_DECREF(asciiString);
	if (success)    return 0;
	else            return PyObject_GenericSetAttr(obj, name, value);
}

// iterator

template<int L, typename T>
static PyObject *
mvecIter_new(PyTypeObject *type, PyObject *args, PyObject *)
{
	mvec<L, T> *sequence;

	if (!PyArg_UnpackTuple(args, "__iter__", 1, 1, &sequence))
		return NULL;

	if (!PyObject_TypeCheck(sequence, (PyGLM_MVEC_TYPE<L, T>()))) {
		PyErr_SetString(PyExc_TypeError, "iterator requires a matching mvec");
		return NULL;
	}

	mvecIter<L, T> *rgstate = (mvecIter<L, T> *)type->tp_alloc(type, 0);
	if (!rgstate)
		return NULL;

	rgstate->sequence = sequence;
	Py_INCREF(sequence);
	rgstate->seq_index = 0;

	return (PyObject *)rgstate;
}

template<int L, typename T>
static void
mvecIter_dealloc(mvecIter<L, T> *rgstate)
{
	Py_XDECREF(rgstate->sequence);
	Py_TYPE(rgstate)->tp_free(rgstate);
}

template<int L, typename T>
static PyObject *
mvecIter_next(mvecIter<L, T>* iterator)
{
	Py_ssize_t index;
	auto* sequence = PyGLM_next_iterator_source(iterator, index, [](mvec<L, T>*) { return L; });
	if (sequence == NULL) {
		return NULL;
	}
	const T value = PyGLM_snapshot(sequence)[static_cast<glm::length_t>(index)];
	Py_DECREF(sequence);
	return PyGLM_PyObject_FromNumber<T>(value);
}

template<typename T>
static PyObject* mvec2Iter_next(mvecIter<2, T>* iterator) {
	return mvecIter_next(iterator);
}

template<typename T>
static PyObject* mvec3Iter_next(mvecIter<3, T>* iterator) {
	return mvecIter_next(iterator);
}

template<typename T>
static PyObject* mvec4Iter_next(mvecIter<4, T>* iterator) {
	return mvecIter_next(iterator);
}

template<int L, typename T>
static PyObject * mvec_geniter(mvec<L, T>* self) {
	mvecIter<L, T> *rgstate = (mvecIter<L, T> *)(PyGLM_MVECITER_TYPE<L, T>()->tp_alloc(PyGLM_MVECITER_TYPE<L, T>(), 0));
	if (!rgstate)
		return NULL;

	rgstate->sequence = self;
	Py_INCREF(self);
	rgstate->seq_index = 0;

	return (PyObject *)rgstate;
}

template<int L, typename T>
static int
mvec_getbuffer(mvec<L, T>* self, Py_buffer* view, int flags) {
	if (view == NULL) {
		PyErr_SetString(PyExc_ValueError, "NULL view in getbuffer");
		return -1;
	}
	view->obj = NULL;
	const PyGLMLock guard(self->lock);
	if (self->super_type == NULL) {
		PyErr_SetString(PyExc_BufferError, "Vector view is not initialized.");
		return -1;
	}
	view->buf = (void*)self->super_type;
	view->len = sizeof(glm::vec<L, T>);
	view->readonly = 0;
	view->itemsize = sizeof(T);
	if (flags & PyBUF_FORMAT) {
		view->format = (std::is_same<T, float>::value) ? const_cast<char*>("f") : \
			(std::is_same <T, double>::value) ? const_cast<char*>("d") : \
			(std::is_same <T, std::int32_t>::value) ? const_cast<char*>("i") : \
			(std::is_same <T, std::uint32_t>::value) ? const_cast<char*>("I") : NULL;
	}
	else {
		view->format = NULL;
	}
	view->ndim = 1;
	if (flags & PyBUF_ND) {
		view->shape = (Py_ssize_t*)PyMem_Malloc(sizeof(Py_ssize_t));
		if (view->shape == NULL) {
			PyErr_NoMemory();
			return -1;
		}
		view->shape[0] = L;
	}
	else {
		view->shape = NULL;
	}
	if ((flags & PyBUF_STRIDES) == PyBUF_STRIDES) {
		view->strides = &view->itemsize;
	}
	else {
		view->strides = NULL;
	}
	view->suboffsets = NULL;
	view->internal = NULL;
	view->obj = PyGLM_INCREF((PyObject*)self);
	++self->exports;
	return 0;
}

static void
mvec_releasebuffer(PyObject* exporter, Py_buffer* view) {
	auto* self = reinterpret_cast<mvec_helper*>(exporter);
	{
		const PyGLMLock guard(self->lock);
		--self->exports;
	}
	PyMem_Free(view->shape);
}

template<int L, typename T>
static Py_hash_t
mvec_hash(mvec<L, T>* self) {
	const auto components = PyGLM_snapshot(self);
	std::hash<glm::vec<L, T>> hasher;
	Py_hash_t out = (Py_hash_t)hasher(components);
	if (out == -1) {
		return -2;
	}
	return out;
}

template<typename T>
static PyObject*
mvec1_to_list(mvec<1, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	PyObject* out = PyList_New(1);
	PyList_SET_ITEM(out, 0, PyGLM_PyObject_FromNumber<T>(components.x));
	return out;
}

template<typename T>
static PyObject*
mvec2_to_list(mvec<2, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	PyObject* out = PyList_New(2);
	PyList_SET_ITEM(out, 0, PyGLM_PyObject_FromNumber<T>(components.x));
	PyList_SET_ITEM(out, 1, PyGLM_PyObject_FromNumber<T>(components.y));
	return out;
}

template<typename T>
static PyObject*
mvec3_to_list(mvec<3, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	PyObject* out = PyList_New(3);
	PyList_SET_ITEM(out, 0, PyGLM_PyObject_FromNumber<T>(components.x));
	PyList_SET_ITEM(out, 1, PyGLM_PyObject_FromNumber<T>(components.y));
	PyList_SET_ITEM(out, 2, PyGLM_PyObject_FromNumber<T>(components.z));
	return out;
}

template<typename T>
static PyObject*
mvec4_to_list(mvec<4, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	PyObject* out = PyList_New(4);
	PyList_SET_ITEM(out, 0, PyGLM_PyObject_FromNumber<T>(components.x));
	PyList_SET_ITEM(out, 1, PyGLM_PyObject_FromNumber<T>(components.y));
	PyList_SET_ITEM(out, 2, PyGLM_PyObject_FromNumber<T>(components.z));
	PyList_SET_ITEM(out, 3, PyGLM_PyObject_FromNumber<T>(components.w));
	return out;
}

template<typename T>
static PyObject*
mvec1_to_tuple(mvec<1, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	return Py_BuildValue("(N)",
		PyGLM_PyObject_FromNumber<T>(components.x));
}

template<typename T>
static PyObject*
mvec2_to_tuple(mvec<2, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	return Py_BuildValue("(NN)",
		PyGLM_PyObject_FromNumber<T>(components.x),
		PyGLM_PyObject_FromNumber<T>(components.y));
}

template<typename T>
static PyObject*
mvec3_to_tuple(mvec<3, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	return Py_BuildValue("(NNN)",
		PyGLM_PyObject_FromNumber<T>(components.x),
		PyGLM_PyObject_FromNumber<T>(components.y),
		PyGLM_PyObject_FromNumber<T>(components.z));
}

template<typename T>
static PyObject*
mvec4_to_tuple(mvec<4, T>* self, PyObject*) {
	const auto components = PyGLM_snapshot(self);
	return Py_BuildValue("(NNNN)",
		PyGLM_PyObject_FromNumber<T>(components.x),
		PyGLM_PyObject_FromNumber<T>(components.y),
		PyGLM_PyObject_FromNumber<T>(components.z),
		PyGLM_PyObject_FromNumber<T>(components.w));
}

template<int L, typename T>
static PyObject* mvec_setstate(mvec<L, T>* self, PyObject* state) {
	if (!PyTuple_CheckExact(state) || PyTuple_GET_SIZE(state) != L) {
		PyErr_Format(PyExc_AssertionError, "Invalid state. Expected a length %d tuple.", L);
		return NULL;
	}
	glm::vec<L, T> components;
	for (int i = 0; i < L; ++i) {
		components[i] = PyGLM_Number_FromPyObject<T>(PyTuple_GET_ITEM(state, i));
		if (PyErr_Occurred()) return NULL;
	}
	PyGLMOwnedRef master(pack_vec(components));
	if (!master) return NULL;
	auto* value = &reinterpret_cast<vec<L, T>*>(master.get())->super_type;
	if (mvec_bind(self, std::move(master), value) < 0) return NULL;
	Py_RETURN_NONE;
}

template<typename T>
static PyObject* mvec2_setstate(mvec<2, T>* self, PyObject* state) {
	return mvec_setstate(self, state);
}

template<typename T>
static PyObject* mvec3_setstate(mvec<3, T>* self, PyObject* state) {
	return mvec_setstate(self, state);
}

template<typename T>
static PyObject* mvec4_setstate(mvec<4, T>* self, PyObject* state) {
	return mvec_setstate(self, state);
}

template<int L, typename T>
static PyObject*
mvec_copy(PyObject* self, PyObject*) {
	return pack_vec(PyGLM_snapshot((mvec<L, T>*)self));
}

template<int L, typename T>
static PyObject*
mvec_deepcopy(PyObject* self, PyObject* memo) {
	return memoize_copy(self, memo, mvec_copy<L, T>(self, NULL));
}
