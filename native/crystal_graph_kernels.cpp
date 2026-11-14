#include "native_common.hpp"

namespace molevia_native {

PyObject* connected_components(PyObject*, PyObject* args) {
    PyObject* bonds_obj=nullptr;
    long n_atoms_long=0;
    if (!PyArg_ParseTuple(args, "lO", &n_atoms_long, &bonds_obj)) return nullptr;
    if (n_atoms_long < 0) { PyErr_SetString(PyExc_ValueError, "n_atoms must be nonnegative"); return nullptr; }
    PyArrayObject* bonds = as_array(bonds_obj, NPY_INT64, 2, "bonds"); if (!bonds) return nullptr;
    if (PyArray_DIM(bonds,1) < 2) { PyErr_SetString(PyExc_ValueError, "bonds must have shape (m, >=2)"); Py_DECREF(bonds); return nullptr; }
    int64_t n = static_cast<int64_t>(n_atoms_long);
    std::vector<std::vector<int64_t>> adj(static_cast<size_t>(n));
    const int64_t* bp = ci64ptr(bonds);
    npy_intp m = PyArray_DIM(bonds,0); npy_intp stride = PyArray_DIM(bonds,1);
    for (npy_intp k = 0; k < m; ++k) {
        int64_t i = bp[k*stride], j = bp[k*stride+1];
        if (i >= 0 && i < n && j >= 0 && j < n && i != j) {
            adj[static_cast<size_t>(i)].push_back(j);
            adj[static_cast<size_t>(j)].push_back(i);
        }
    }
    npy_intp dims[1] = {static_cast<npy_intp>(n)};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims, NPY_INT64));
    if (!out) { Py_DECREF(bonds); return nullptr; }
    int64_t* comp = i64ptr(out);
    std::fill(comp, comp + n, -1);
    int64_t cid = 0;
    std::queue<int64_t> q;
    for (int64_t s = 0; s < n; ++s) {
        if (comp[s] >= 0) continue;
        comp[s] = cid; q.push(s);
        while (!q.empty()) {
            int64_t i = q.front(); q.pop();
            for (int64_t j : adj[static_cast<size_t>(i)]) {
                if (comp[j] < 0) { comp[j] = cid; q.push(j); }
            }
        }
        ++cid;
    }
    Py_DECREF(bonds);
    return reinterpret_cast<PyObject*>(out);
}

PyObject* component_indices_from_seeds(PyObject*, PyObject* args) {
    PyObject *comp_obj=nullptr, *seeds_obj=nullptr;
    if (!PyArg_ParseTuple(args, "OO", &comp_obj, &seeds_obj)) return nullptr;
    PyArrayObject* comps = as_array(comp_obj, NPY_INT64, 1, "component_ids"); if (!comps) return nullptr;
    PyArrayObject* seeds = as_array(seeds_obj, NPY_INT64, 1, "seed_indices"); if (!seeds) { Py_DECREF(comps); return nullptr; }
    const int64_t* cp = ci64ptr(comps); const int64_t* sp = ci64ptr(seeds);
    npy_intp n = PyArray_DIM(comps,0); npy_intp ns = PyArray_DIM(seeds,0);
    std::set<int64_t> selected_components;
    for (npy_intp i=0; i<ns; ++i) { int64_t idx=sp[i]; if (idx>=0 && idx<n) selected_components.insert(cp[idx]); }
    std::vector<int64_t> outv;
    for (npy_intp i=0; i<n; ++i) if (selected_components.count(cp[i])) outv.push_back(static_cast<int64_t>(i));
    npy_intp dims[1] = {static_cast<npy_intp>(outv.size())};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims, NPY_INT64));
    if (!out) { Py_DECREF(comps); Py_DECREF(seeds); return nullptr; }
    std::copy(outv.begin(), outv.end(), i64ptr(out));
    Py_DECREF(comps); Py_DECREF(seeds);
    return reinterpret_cast<PyObject*>(out);
}

PyObject* component_indices_for_component_ids(PyObject*, PyObject* args) {
    PyObject *comp_obj=nullptr, *selected_obj=nullptr;
    if (!PyArg_ParseTuple(args, "OO", &comp_obj, &selected_obj)) return nullptr;
    PyArrayObject* comps = as_array(comp_obj, NPY_INT64, 1, "component_ids"); if (!comps) return nullptr;
    PyArrayObject* selected = as_array(selected_obj, NPY_INT64, 1, "selected_component_ids"); if (!selected) { Py_DECREF(comps); return nullptr; }
    const int64_t* cp = ci64ptr(comps);
    const int64_t* sp = ci64ptr(selected);
    npy_intp n = PyArray_DIM(comps, 0);
    npy_intp ns = PyArray_DIM(selected, 0);
    std::set<int64_t> include;
    for (npy_intp i=0; i<ns; ++i) include.insert(sp[i]);
    std::vector<int64_t> outv;
    outv.reserve(static_cast<size_t>(std::min<npy_intp>(n, 1024)));
    for (npy_intp i=0; i<n; ++i) {
        if (include.count(cp[i])) outv.push_back(static_cast<int64_t>(i));
    }
    npy_intp dims[1] = {static_cast<npy_intp>(outv.size())};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims, NPY_INT64));
    if (!out) { Py_DECREF(comps); Py_DECREF(selected); return nullptr; }
    std::copy(outv.begin(), outv.end(), i64ptr(out));
    Py_DECREF(comps); Py_DECREF(selected);
    return reinterpret_cast<PyObject*>(out);
}

PyObject* infer_covalent_display_bonds(PyObject*, PyObject* args) {
    PyObject *positions_obj=nullptr, *radii_obj=nullptr, *hydrogen_obj=nullptr, *assembly_obj=nullptr, *group_obj=nullptr, *excluded_obj=nullptr;
    double max_cutoff=2.35, min_distance=0.25;
    if (!PyArg_ParseTuple(args, "OOOOOOdd", &positions_obj, &radii_obj, &hydrogen_obj, &assembly_obj, &group_obj, &excluded_obj, &max_cutoff, &min_distance)) return nullptr;
    PyArrayObject* pos = as_array(positions_obj, NPY_DOUBLE, 2, "positions"); if (!pos) return nullptr;
    PyArrayObject* radii = as_array(radii_obj, NPY_DOUBLE, 1, "radii"); if (!radii) { Py_DECREF(pos); return nullptr; }
    PyArrayObject* hydrogen = as_array(hydrogen_obj, NPY_INT64, 1, "is_hydrogen"); if (!hydrogen) { Py_DECREF(pos); Py_DECREF(radii); return nullptr; }
    PyArrayObject* assembly = as_array(assembly_obj, NPY_INT64, 1, "disorder_assembly_ids"); if (!assembly) { Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(hydrogen); return nullptr; }
    PyArrayObject* group = as_array(group_obj, NPY_INT64, 1, "disorder_group_ids"); if (!group) { Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(hydrogen); Py_DECREF(assembly); return nullptr; }
    PyArrayObject* excluded = as_array(excluded_obj, NPY_INT64, 2, "excluded_pairs"); if (!excluded) { Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(hydrogen); Py_DECREF(assembly); Py_DECREF(group); return nullptr; }
    int64_t n = static_cast<int64_t>(PyArray_DIM(pos, 0));
    if (PyArray_DIM(pos, 1) != 3 || PyArray_DIM(radii,0) != n || PyArray_DIM(hydrogen,0) != n || PyArray_DIM(assembly,0) != n || PyArray_DIM(group,0) != n || PyArray_DIM(excluded,1) < 2) {
        PyErr_SetString(PyExc_ValueError, "invalid crystal bond perception dimensions");
        Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(hydrogen); Py_DECREF(assembly); Py_DECREF(group); Py_DECREF(excluded); return nullptr;
    }
    if (!(max_cutoff > 0.0) || !std::isfinite(max_cutoff)) max_cutoff = 2.35;
    if (!(min_distance >= 0.0) || !std::isfinite(min_distance)) min_distance = 0.25;
    const double* p = cdptr(pos);
    const double* r = cdptr(radii);
    const int64_t* h = ci64ptr(hydrogen);
    const int64_t* a = ci64ptr(assembly);
    const int64_t* g = ci64ptr(group);
    const int64_t* ex = ci64ptr(excluded);
    npy_intp mex = PyArray_DIM(excluded,0), sex = PyArray_DIM(excluded,1);
    std::set<std::pair<int64_t,int64_t>> seen;
    for (npy_intp k=0; k<mex; ++k) {
        int64_t i = ex[k*sex], j = ex[k*sex+1];
        if (i == j) continue;
        if (i > j) std::swap(i, j);
        if (i >= 0 && j >= 0 && i < n && j < n) seen.insert({i, j});
    }

    const double cell = max_cutoff;
    std::map<std::tuple<int64_t,int64_t,int64_t>, std::vector<int64_t>> grid;
    auto cell_key = [cell](double x, double y, double z) -> std::tuple<int64_t,int64_t,int64_t> {
        return std::make_tuple(
            static_cast<int64_t>(std::floor(x / cell)),
            static_cast<int64_t>(std::floor(y / cell)),
            static_cast<int64_t>(std::floor(z / cell))
        );
    };
    for (int64_t i=0; i<n; ++i) {
        if (!std::isfinite(p[3*i]) || !std::isfinite(p[3*i+1]) || !std::isfinite(p[3*i+2])) continue;
        grid[cell_key(p[3*i], p[3*i+1], p[3*i+2])].push_back(i);
    }

    std::vector<int64_t> outv;
    const double max_cutoff2 = max_cutoff * max_cutoff;
    const double min_distance2 = min_distance * min_distance;
    for (const auto& kv : grid) {
        int64_t cx, cy, cz;
        std::tie(cx, cy, cz) = kv.first;
        const auto& ids = kv.second;
        for (int64_t dx=-1; dx<=1; ++dx) {
            for (int64_t dy=-1; dy<=1; ++dy) {
                for (int64_t dz=-1; dz<=1; ++dz) {
                    auto nk = std::make_tuple(cx+dx, cy+dy, cz+dz);
                    auto it = grid.find(nk);
                    if (it == grid.end()) continue;
                    const auto& js = it->second;
                    for (int64_t i : ids) {
                        for (int64_t j : js) {
                            if (j <= i) continue;
                            auto key = std::make_pair(i, j);
                            if (seen.count(key)) continue;
                            if (a[i] > 0 && a[i] == a[j] && g[i] > 0 && g[j] > 0 && g[i] != g[j]) continue;
                            double ddx = p[3*i] - p[3*j];
                            double ddy = p[3*i+1] - p[3*j+1];
                            double ddz = p[3*i+2] - p[3*j+2];
                            double d2 = ddx*ddx + ddy*ddy + ddz*ddz;
                            if (d2 < min_distance2 || d2 > max_cutoff2) continue;
                            double scale = (h[i] || h[j]) ? 1.16 : 1.22;
                            double cutoff = scale * (r[i] + r[j]) + 0.08;
                            if (d2 <= cutoff * cutoff) {
                                seen.insert(key);
                                outv.push_back(i);
                                outv.push_back(j);
                            }
                        }
                    }
                }
            }
        }
    }
    npy_intp dims[2] = {static_cast<npy_intp>(outv.size()/2), 2};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, dims, NPY_INT64));
    if (!out) { Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(hydrogen); Py_DECREF(assembly); Py_DECREF(group); Py_DECREF(excluded); return nullptr; }
    std::copy(outv.begin(), outv.end(), i64ptr(out));
    Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(hydrogen); Py_DECREF(assembly); Py_DECREF(group); Py_DECREF(excluded);
    return reinterpret_cast<PyObject*>(out);
}

}  // namespace molevia_native
