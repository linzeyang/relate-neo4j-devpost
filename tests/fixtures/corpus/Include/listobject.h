/* Miniature listobject.h for extractor tests. */
#ifndef CXRAP_LISTOBJECT_H
#define CXRAP_LISTOBJECT_H

#include "Python.h"
#include "Include/pystate.h"

PyObject *list_sort_impl(PyObject *list, PyObject *keyfunc, int reverse);

#endif /* CXRAP_LISTOBJECT_H */
