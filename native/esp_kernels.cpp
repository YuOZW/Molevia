#include "native_common.hpp"

namespace molevia_native {

PyObject* esp_point_charges(PyObject*, PyObject* args) {
    PyObject *coords_obj=nullptr, *charges_obj=nullptr, *points_obj=nullptr;
    double softening=0.20, dielectric=1.0, scale=1.0;
    if (!PyArg_ParseTuple(args, "OOOddd", &coords_obj, &charges_obj, &points_obj, &softening, &dielectric, &scale)) return nullptr;
    PyArrayObject* coords = as_array(coords_obj, NPY_DOUBLE, 2, "coords"); if (!coords) return nullptr;
    PyArrayObject* charges = as_array(charges_obj, NPY_DOUBLE, 1, "charges"); if (!charges) { Py_DECREF(coords); return nullptr; }
    PyArrayObject* points = as_array(points_obj, NPY_DOUBLE, 2, "points"); if (!points) { Py_DECREF(coords); Py_DECREF(charges); return nullptr; }
    npy_intp n = PyArray_DIM(coords, 0);
    npy_intp m = PyArray_DIM(points, 0);
    if (PyArray_DIM(coords,1) != 3 || PyArray_DIM(points,1) != 3 || PyArray_DIM(charges,0) != n) {
        PyErr_SetString(PyExc_ValueError, "coords/points must be Nx3/Mx3 and charges length must match coords");
        Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(points); return nullptr;
    }
    npy_intp dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(points); return nullptr; }
    const double* c = cdptr(coords); const double* q = cdptr(charges); const double* pts = cdptr(points); double* vals = dptr(out);
    double eps2 = softening * softening;
    double denom_scale = dielectric;
    Py_BEGIN_ALLOW_THREADS
    for (npy_intp p = 0; p < m; ++p) {
        double v = 0.0;
        double px = pts[3*p], py = pts[3*p+1], pz = pts[3*p+2];
        for (npy_intp i = 0; i < n; ++i) {
            double qi = q[i];
            if (std::abs(qi) < 1.0e-15) continue;
            double dx = px - c[3*i], dy = py - c[3*i+1], dz = pz - c[3*i+2];
            double r = std::sqrt(dx*dx + dy*dy + dz*dz + eps2);
            v += qi / (denom_scale * r);
        }
        vals[p] = v * scale;
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(points);
    return reinterpret_cast<PyObject*>(out);
}


PyObject* esp_point_charges_grid(PyObject*, PyObject* args) {
    PyObject *coords_obj=nullptr, *charges_obj=nullptr, *origin_obj=nullptr, *axes_obj=nullptr, *dims_obj=nullptr;
    double softening=0.20, dielectric=1.0, scale=1.0;
    if (!PyArg_ParseTuple(args, "OOOOOddd", &coords_obj, &charges_obj, &origin_obj, &axes_obj, &dims_obj, &softening, &dielectric, &scale)) return nullptr;
    PyArrayObject* coords = as_array(coords_obj, NPY_DOUBLE, 2, "coords"); if (!coords) return nullptr;
    PyArrayObject* charges = as_array(charges_obj, NPY_DOUBLE, 1, "charges"); if (!charges) { Py_DECREF(coords); return nullptr; }
    PyArrayObject* origin = as_array(origin_obj, NPY_DOUBLE, 1, "origin"); if (!origin) { Py_DECREF(coords); Py_DECREF(charges); return nullptr; }
    PyArrayObject* axes = as_array(axes_obj, NPY_DOUBLE, 2, "axes"); if (!axes) { Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); return nullptr; }
    PyArrayObject* dims_arr = as_array(dims_obj, NPY_INT64, 1, "dimensions"); if (!dims_arr) { Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); Py_DECREF(axes); return nullptr; }
    npy_intp n = PyArray_DIM(coords, 0);
    if (PyArray_DIM(coords,1) != 3 || PyArray_DIM(charges,0) != n || PyArray_DIM(origin,0) != 3 || PyArray_DIM(axes,0) != 3 || PyArray_DIM(axes,1) != 3 || PyArray_DIM(dims_arr,0) != 3) {
        PyErr_SetString(PyExc_ValueError, "coords must be Nx3, charges length N, origin length 3, axes 3x3, dimensions length 3");
        Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr;
    }
    const int64_t* dims_ptr = ci64ptr(dims_arr);
    int64_t nx = dims_ptr[0], ny = dims_ptr[1], nz = dims_ptr[2];
    if (nx <= 0 || ny <= 0 || nz <= 0) {
        PyErr_SetString(PyExc_ValueError, "grid dimensions must be positive");
        Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr;
    }
    long double voxels_ld = static_cast<long double>(nx) * static_cast<long double>(ny) * static_cast<long double>(nz);
    if (voxels_ld > static_cast<long double>(std::numeric_limits<npy_intp>::max())) {
        PyErr_SetString(PyExc_OverflowError, "grid dimensions are too large");
        Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr;
    }
    npy_intp m = static_cast<npy_intp>(voxels_ld);
    npy_intp out_dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, out_dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    const double* c = cdptr(coords);
    const double* q = cdptr(charges);
    const double* o = cdptr(origin);
    const double* a = cdptr(axes);
    double* vals = dptr(out);
    double eps2 = softening * softening;
    double denom_scale = dielectric;
    Py_BEGIN_ALLOW_THREADS
    for (int64_t ix = 0; ix < nx; ++ix) {
        for (int64_t iy = 0; iy < ny; ++iy) {
            for (int64_t iz = 0; iz < nz; ++iz) {
                npy_intp p = static_cast<npy_intp>((ix * ny + iy) * nz + iz);
                double px = o[0] + static_cast<double>(ix) * a[0] + static_cast<double>(iy) * a[3] + static_cast<double>(iz) * a[6];
                double py = o[1] + static_cast<double>(ix) * a[1] + static_cast<double>(iy) * a[4] + static_cast<double>(iz) * a[7];
                double pz = o[2] + static_cast<double>(ix) * a[2] + static_cast<double>(iy) * a[5] + static_cast<double>(iz) * a[8];
                double v = 0.0;
                for (npy_intp i = 0; i < n; ++i) {
                    double qi = q[i];
                    if (std::abs(qi) < 1.0e-15) continue;
                    double dx = px - c[3*i], dy = py - c[3*i+1], dz = pz - c[3*i+2];
                    double r = std::sqrt(dx*dx + dy*dy + dz*dz + eps2);
                    v += qi / (denom_scale * r);
                }
                vals[p] = v * scale;
            }
        }
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(coords); Py_DECREF(charges); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr);
    return reinterpret_cast<PyObject*>(out);
}

}  // namespace molevia_native
