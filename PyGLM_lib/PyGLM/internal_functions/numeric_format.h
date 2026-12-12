#pragma once

#include <cstdarg>
#include <cstdio>
#include <locale.h>

// Match the existing printf formatting without changing the process locale.
static void PyGLM_format_numbers(char* output, size_t size, const char* format, ...) {
	va_list args;
	va_start(args, format);
#ifdef _WIN32
	struct NumericLocale {
		_locale_t value = _create_locale(LC_NUMERIC, "C");
		~NumericLocale() { if (value) _free_locale(value); }
	};
	static const NumericLocale locale;
	_vsnprintf_l(output, size, format, locale.value, args);
	output[size - 1] = '\0';
#else
	struct NumericLocale {
		locale_t value = newlocale(LC_NUMERIC_MASK, "C", NULL);
		~NumericLocale() { if (value) freelocale(value); }
	};
	static const NumericLocale locale;
	locale_t previous = locale.value ? uselocale(locale.value) : NULL;
	std::vsnprintf(output, size, format, args);
	if (previous) {
		uselocale(previous);
	}
#endif
	va_end(args);
}
