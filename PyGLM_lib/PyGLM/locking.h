#pragma once

#include <Python.h>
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
