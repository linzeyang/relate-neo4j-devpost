/* Miniature listobject.c for extractor tests. */
/* The comment block below pads the file so list_sort starts on line 41. */

#include "Python.h"
#include "listobject.h"

static void
binarysort(PyObject **lo, PyObject **hi)
{
    (void)lo;
    (void)hi;
}

static PyObject *
list_sort_impl(PyObject *list, PyObject *keyfunc, int reverse)
{
    (void)keyfunc;
    (void)reverse;
    return list;
}

/*
 * This fixture deliberately has no PyDoc_STRVAR, so the extractor sees a
 * plain function definition. Everything below is padding that keeps the
 * list_sort definition anchored on line 41.
 *
 *
 *
 *
 *
 *
 *
 *
 *
 *
 *
 *
 *
 *
 */
static PyObject *list_sort(PyObject *self, PyObject *args)
{
    (void)self;
    (void)args;
    return list_sort_impl((PyObject *)self, args, 0);
}

int PyList_Check(PyObject *op)
{
    (void)list_sort_impl(op, op, 0);
    return op != 0;
}
