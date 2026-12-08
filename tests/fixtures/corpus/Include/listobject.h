/* Miniature listobject.h for extractor tests. */
#ifndef CXRAP_LISTOBJECT_H
#define CXRAP_LISTOBJECT_H

#include "Python.h"
#include "Include/pystate.h"

PyObject *list_sort_impl(PyObject *list, PyObject *keyfunc, int reverse);
PyObject *list_reverse(PyObject *self, PyObject *args);
void list_dealloc(PyObject *op);
PyObject *list_repr(PyObject *self);

typedef struct _listobject { PyObject ob_base; } PyListObject;
struct _listobject_state { int dummy; };

#define MIN_RUN 64
#define Py_INCREF(op) do { (void)(op); } while (0)

#endif /* CXRAP_LISTOBJECT_H */
