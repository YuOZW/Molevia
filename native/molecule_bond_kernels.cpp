#include "native_common.hpp"

namespace molevia_native {

PyObject* infer_molecule_bonds(PyObject*, PyObject* args) {
    PyObject *positions_obj=nullptr, *radii_obj=nullptr;
    double max_cutoff=0.0, scale=1.25, margin=0.10, min_distance=0.35;
    if (!PyArg_ParseTuple(args, "OOdddd", &positions_obj, &radii_obj, &max_cutoff, &scale, &margin, &min_distance)) return nullptr;
    PyArrayObject* pos = as_array(positions_obj, NPY_DOUBLE, 2, "positions"); if (!pos) return nullptr;
    PyArrayObject* radii = as_array(radii_obj, NPY_DOUBLE, 1, "covalent_radii"); if (!radii) { Py_DECREF(pos); return nullptr; }
    int64_t n = static_cast<int64_t>(PyArray_DIM(pos, 0));
    if (PyArray_DIM(pos, 1) != 3 || PyArray_DIM(radii, 0) != n) {
        PyErr_SetString(PyExc_ValueError, "positions must have shape (n, 3) and covalent_radii must have shape (n,)");
        Py_DECREF(pos); Py_DECREF(radii); return nullptr;
    }
    if (!(max_cutoff > 0.0) || !std::isfinite(max_cutoff)) {
        PyErr_SetString(PyExc_ValueError, "max_cutoff must be a finite positive number");
        Py_DECREF(pos); Py_DECREF(radii); return nullptr;
    }
    if (!(scale > 0.0) || !std::isfinite(scale)) scale = 1.25;
    if (!std::isfinite(margin)) margin = 0.10;
    if (!(min_distance >= 0.0) || !std::isfinite(min_distance)) min_distance = 0.35;

    const double* p = cdptr(pos);
    const double* r = cdptr(radii);
    const double cell = max_cutoff;
    const double min_distance2 = min_distance * min_distance;

    std::map<std::tuple<int64_t,int64_t,int64_t>, std::vector<int64_t>> grid;
    auto cell_key = [cell](double x, double y, double z) -> std::tuple<int64_t,int64_t,int64_t> {
        return std::make_tuple(
            static_cast<int64_t>(std::floor(x / cell)),
            static_cast<int64_t>(std::floor(y / cell)),
            static_cast<int64_t>(std::floor(z / cell))
        );
    };

    for (int64_t i = 0; i < n; ++i) {
        const double x = p[3*i];
        const double y = p[3*i + 1];
        const double z = p[3*i + 2];
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z) || !std::isfinite(r[i])) continue;
        grid[cell_key(x, y, z)].push_back(i);
    }

    std::vector<int64_t> outv;
    for (const auto& kv : grid) {
        int64_t cx, cy, cz;
        std::tie(cx, cy, cz) = kv.first;
        const auto& ids = kv.second;
        for (int64_t dx = -1; dx <= 1; ++dx) {
            for (int64_t dy = -1; dy <= 1; ++dy) {
                for (int64_t dz = -1; dz <= 1; ++dz) {
                    auto nk = std::make_tuple(cx + dx, cy + dy, cz + dz);
                    auto it = grid.find(nk);
                    if (it == grid.end()) continue;
                    const auto& js = it->second;
                    for (int64_t i : ids) {
                        for (int64_t j : js) {
                            if (j <= i) continue;
                            const double ddx = p[3*j] - p[3*i];
                            const double ddy = p[3*j + 1] - p[3*i + 1];
                            const double ddz = p[3*j + 2] - p[3*i + 2];
                            const double d2 = ddx*ddx + ddy*ddy + ddz*ddz;
                            if (!(d2 > min_distance2)) continue;
                            const double cutoff = scale * (r[i] + r[j]) + margin;
                            if (d2 < cutoff * cutoff) {
                                outv.push_back(i);
                                outv.push_back(j);
                            }
                        }
                    }
                }
            }
        }
    }

    npy_intp dims[2] = {static_cast<npy_intp>(outv.size() / 2), 2};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, dims, NPY_INT64));
    if (!out) { Py_DECREF(pos); Py_DECREF(radii); return nullptr; }
    std::copy(outv.begin(), outv.end(), i64ptr(out));
    Py_DECREF(pos); Py_DECREF(radii);
    return reinterpret_cast<PyObject*>(out);
}

}  // namespace molevia_native
