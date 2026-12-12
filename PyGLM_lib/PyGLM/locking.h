#pragma once

#include <Python.h>
#include <structmember.h>
#include <algorithm>
#include <array>
#include <functional>
#include <utility>

// Python allocators zero-initialize the storage for these locks.
struct PyGLMMutex {
#ifdef Py_GIL_DISABLED
	PyMutex mutex;
	PyMutex* borrowed;

	PyMutex* address() { return borrowed != NULL ? borrowed : &mutex; }
#endif
};

class PyGLMLock {
#ifdef Py_GIL_DISABLED
	PyMutex* mutex;

public:
	explicit PyGLMLock(PyGLMMutex& lock) : mutex(lock.address()) { PyMutex_Lock(mutex); }
	~PyGLMLock() { PyMutex_Unlock(mutex); }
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
	PyGLMLockPair(PyGLMMutex& left, PyGLMMutex& right) : first(left.address()), second(right.address()) {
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
	explicit PyGLMObjectLock(PyObject* object) : object(object) {
		if (object != NULL) PyCriticalSection_Begin(&section, object);
	}
	~PyGLMObjectLock() { if (object != NULL) PyCriticalSection_End(&section); }

private:
	PyObject* object;
#else
public:
	explicit PyGLMObjectLock(PyObject*) {}
#endif
	PyGLMObjectLock(const PyGLMObjectLock&) = delete;
	PyGLMObjectLock& operator=(const PyGLMObjectLock&) = delete;
};

// Used only for native calculations that write several caller-owned objects.
// Lock aliases once and use a consistent order. Python calls belong outside
// this scope so no code can reenter holding one of these mutexes.
template<size_t Count>
class PyGLMObjectLockSet {
#ifdef Py_GIL_DISABLED
	std::array<PyMutex*, Count> mutexes;
	size_t count;

public:
	explicit PyGLMObjectLockSet(const std::array<PyObject*, Count>& objects) {
		for (size_t i = 0; i < Count; ++i) mutexes[i] = &objects[i]->ob_mutex;
		std::sort(mutexes.begin(), mutexes.end(), std::less<PyMutex*>());
		count = std::unique(mutexes.begin(), mutexes.end()) - mutexes.begin();
		for (size_t i = 0; i < count; ++i) PyMutex_Lock(mutexes[i]);
	}
	~PyGLMObjectLockSet() {
		for (size_t i = count; i > 0; --i) PyMutex_Unlock(mutexes[i - 1]);
	}
#else
public:
	explicit PyGLMObjectLockSet(const std::array<PyObject*, Count>&) {}
#endif
	PyGLMObjectLockSet(const PyGLMObjectLockSet&) = delete;
	PyGLMObjectLockSet& operator=(const PyGLMObjectLockSet&) = delete;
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

static void PyGLM_install_vector_descriptors(PyTypeObject& type, PyGetSetDef (&descriptors)[5]) {
	for (size_t i = 0; i < 4 && type.tp_members[i].name != NULL; ++i) {
		PyMemberDef& member = type.tp_members[i];
		descriptors[i] = {member.name, PyGLM_get_component, PyGLM_set_component, member.doc, &member};
	}
	type.tp_members = NULL;
	type.tp_getset = descriptors;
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
