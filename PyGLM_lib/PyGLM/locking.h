#pragma once

#include <Python.h>
#include <structmember.h>
#include <array>
#include <functional>
#include <utility>

// Python allocators zero-initialize the storage for these locks.
struct PyGLMMutex {
#ifdef Py_GIL_DISABLED
	PyMutex mutex;
#endif
};

class PyGLMLock {
#ifdef Py_GIL_DISABLED
	PyGLMMutex& lock;

public:
	explicit PyGLMLock(PyGLMMutex& lock) : lock(lock) { PyMutex_Lock(&lock.mutex); }
	~PyGLMLock() { PyMutex_Unlock(&lock.mutex); }
#else
public:
	explicit PyGLMLock(PyGLMMutex&) {}
#endif
	PyGLMLock(const PyGLMLock&) = delete;
	PyGLMLock& operator=(const PyGLMLock&) = delete;
};

// Borrowed views can share a mutex. Lock distinct mutexes in address order.
class PyGLMLockPair {
#ifdef Py_GIL_DISABLED
	PyMutex* first;
	PyMutex* second;

public:
	PyGLMLockPair(PyGLMMutex& left, PyGLMMutex& right) : first(&left.mutex), second(&right.mutex) {
		if (std::less<PyMutex*>()(second, first)) std::swap(first, second);
		PyMutex_Lock(first);
		if (second != first) PyMutex_Lock(second);
	}
	~PyGLMLockPair() {
		if (second != first) PyMutex_Unlock(second);
		PyMutex_Unlock(first);
	}
#else
public:
	PyGLMLockPair(PyGLMMutex&, PyGLMMutex&) {}
#endif
	PyGLMLockPair(const PyGLMLockPair&) = delete;
	PyGLMLockPair& operator=(const PyGLMLockPair&) = delete;
};

class PyGLMObjectLock {
#ifdef Py_GIL_DISABLED
	PyCriticalSection section;

public:
	explicit PyGLMObjectLock(PyObject* object) { PyCriticalSection_Begin(&section, object); }
	~PyGLMObjectLock() { PyCriticalSection_End(&section); }
#else
public:
	explicit PyGLMObjectLock(PyObject*) {}
#endif
	PyGLMObjectLock(const PyGLMObjectLock&) = delete;
	PyGLMObjectLock& operator=(const PyGLMObjectLock&) = delete;
};

template<typename Object>
static auto PyGLM_snapshot(Object* object) -> decltype(object->super_type) {
	const PyGLMObjectLock guard(reinterpret_cast<PyObject*>(object));
	return object->super_type;
}

template<typename Object, typename Value>
static void PyGLM_store_value(Object* object, const Value& value) {
	const PyGLMObjectLock guard(reinterpret_cast<PyObject*>(object));
	object->super_type = value;
}

static PyObject* PyGLM_get_component(PyObject* object, void* closure) {
	const PyGLMObjectLock guard(object);
	return PyMember_GetOne(reinterpret_cast<const char*>(object), static_cast<PyMemberDef*>(closure));
}

static int PyGLM_set_component(PyObject* object, PyObject* value, void* closure) {
	// CPython's critical section can suspend while conversion calls Python.
	const PyGLMObjectLock guard(object);
	return PyMember_SetOne(reinterpret_cast<char*>(object), static_cast<PyMemberDef*>(closure), value);
}

template<size_t Count>
static std::array<PyGetSetDef, Count> PyGLM_component_descriptors(PyMemberDef (&members)[Count]) {
	std::array<PyGetSetDef, Count> descriptors = {};
	for (size_t i = 0; i + 1 < Count; ++i) {
		PyMemberDef& member = members[i];
		descriptors[i] = {member.name, PyGLM_get_component, PyGLM_set_component, member.doc, &member};
	}
	return descriptors;
}

template<typename Iterator, typename Length>
static auto PyGLM_next_iterator_source(Iterator* iterator, Py_ssize_t& index, Length length)
	-> decltype(iterator->sequence)
{
	decltype(iterator->sequence) source = NULL;
	decltype(iterator->sequence) exhausted = NULL;
	{
		const PyGLMLock guard(iterator->lock);
		if (iterator->sequence != NULL) {
			if (iterator->seq_index < length(iterator->sequence)) {
				index = iterator->seq_index++;
				source = iterator->sequence;
				Py_INCREF(source);
			}
			else {
				exhausted = iterator->sequence;
				iterator->sequence = NULL;
			}
		}
	}
	Py_XDECREF(exhausted);
	return source;
}
