#pragma once

#define PY_SSIZE_T_CLEAN
#include <Python.h>
#define NPY_NO_DEPRECATED_API NPY_1_20_API_VERSION
#define PY_ARRAY_UNIQUE_SYMBOL MOLEVIA_NATIVE_ARRAY_API
#ifndef MOLEVIA_NATIVE_IMPORT_ARRAY
#define NO_IMPORT_ARRAY
#endif
#include <numpy/arrayobject.h>

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <map>
#include <queue>
#include <set>
#include <stdexcept>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

namespace molevia_native {

inline PyArrayObject* as_array(PyObject* obj, int typenum, int ndim, const char* name) {
    PyArrayObject* arr = reinterpret_cast<PyArrayObject*>(PyArray_FROM_OTF(obj, typenum, NPY_ARRAY_IN_ARRAY));
    if (!arr) return nullptr;
    if (PyArray_NDIM(arr) != ndim) {
        PyErr_Format(PyExc_ValueError, "%s must have %d dimensions", name, ndim);
        Py_DECREF(arr);
        return nullptr;
    }
    return arr;
}

inline PyArrayObject* as_c_array(PyObject* obj, int typenum, int ndim, const char* name) {
    return as_array(obj, typenum, ndim, name);
}

inline double* dptr(PyArrayObject* arr) { return static_cast<double*>(PyArray_DATA(arr)); }
inline const double* cdptr(PyArrayObject* arr) { return static_cast<const double*>(PyArray_DATA(arr)); }
inline const int64_t* ci64ptr(PyArrayObject* arr) { return static_cast<const int64_t*>(PyArray_DATA(arr)); }
inline int64_t* i64ptr(PyArrayObject* arr) { return static_cast<int64_t*>(PyArray_DATA(arr)); }

PyObject* native_info(PyObject*, PyObject*);
PyObject* esp_point_charges(PyObject*, PyObject* args);
PyObject* esp_point_charges_grid(PyObject*, PyObject* args);
PyObject* gto_parallel_info(PyObject*, PyObject*);
PyObject* gto_cutoff_info(PyObject*, PyObject*);
PyObject* gto_mo_values(PyObject*, PyObject* args);
PyObject* gto_quadratic_values(PyObject*, PyObject* args);
PyObject* gto_mo_values_grid(PyObject*, PyObject* args);
PyObject* gto_quadratic_values_grid(PyObject*, PyObject* args);
PyObject* gto_occupied_density_grid(PyObject*, PyObject* args);
PyObject* connected_components(PyObject*, PyObject* args);
PyObject* quick_clean_energy_gradient(PyObject*, PyObject* args);
PyObject* component_indices_from_seeds(PyObject*, PyObject* args);
PyObject* component_indices_for_component_ids(PyObject*, PyObject* args);
PyObject* infer_covalent_display_bonds(PyObject*, PyObject* args);
PyObject* infer_molecule_bonds(PyObject*, PyObject* args);
PyObject* build_bond_geometry(PyObject*, PyObject* args);
PyObject* expand_asu_images(PyObject*, PyObject* args);
PyObject* short_contacts(PyObject*, PyObject* args);
PyObject* hydrogen_bonds(PyObject*, PyObject* args);
PyObject* halogen_bonds(PyObject*, PyObject* args);
PyObject* grow_component_graph(PyObject*, PyObject* args);

}  // namespace molevia_native
