#include "native_common.hpp"

namespace molevia_native {

PyObject* short_contacts(PyObject*, PyObject* args) {
    PyObject *positions_obj=nullptr, *radii_obj=nullptr, *bonded_obj=nullptr, *one_three_obj=nullptr;
    double tolerance=0.10; long max_results=2500;
    if (!PyArg_ParseTuple(args, "OOOOdl", &positions_obj, &radii_obj, &bonded_obj, &one_three_obj, &tolerance, &max_results)) return nullptr;
    PyArrayObject* pos = as_array(positions_obj, NPY_DOUBLE, 2, "positions"); if (!pos) return nullptr;
    PyArrayObject* radii = as_array(radii_obj, NPY_DOUBLE, 1, "vdw_radii"); if (!radii) { Py_DECREF(pos); return nullptr; }
    PyArrayObject* bonded = as_array(bonded_obj, NPY_INT64, 2, "bonded_pairs"); if (!bonded) { Py_DECREF(pos); Py_DECREF(radii); return nullptr; }
    PyArrayObject* one3 = as_array(one_three_obj, NPY_INT64, 2, "one_three_pairs"); if (!one3) { Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(bonded); return nullptr; }
    int64_t n = PyArray_DIM(pos,0);
    if (PyArray_DIM(pos,1) != 3 || PyArray_DIM(radii,0) != n) { PyErr_SetString(PyExc_ValueError, "invalid positions/radii dimensions"); Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(bonded); Py_DECREF(one3); return nullptr; }
    std::set<std::pair<int64_t,int64_t>> excluded;
    const int64_t* bp=ci64ptr(bonded); npy_intp mb=PyArray_DIM(bonded,0), sb=PyArray_DIM(bonded,1);
    for(npy_intp k=0;k<mb;++k){ int64_t i=bp[k*sb], j=bp[k*sb+1]; if(i>j) std::swap(i,j); excluded.insert({i,j}); }
    const int64_t* op=ci64ptr(one3); npy_intp mo=PyArray_DIM(one3,0), so=PyArray_DIM(one3,1);
    for(npy_intp k=0;k<mo;++k){ int64_t i=op[k*so], j=op[k*so+1]; if(i>j) std::swap(i,j); excluded.insert({i,j}); }
    const double* p=cdptr(pos); const double* r=cdptr(radii);
    std::vector<double> rec;
    for(int64_t i=0;i<n && static_cast<long>(rec.size()/4)<max_results;++i){
        for(int64_t j=i+1;j<n && static_cast<long>(rec.size()/4)<max_results;++j){
            if (excluded.count({i,j})) continue;
            double dx=p[3*i]-p[3*j], dy=p[3*i+1]-p[3*j+1], dz=p[3*i+2]-p[3*j+2];
            double d=std::sqrt(dx*dx+dy*dy+dz*dz);
            if (d > 4.2) continue;
            double cutoff = r[i] + r[j] - tolerance;
            if (d < cutoff) { rec.push_back(static_cast<double>(i)); rec.push_back(static_cast<double>(j)); rec.push_back(d); rec.push_back(cutoff); }
        }
    }
    npy_intp dims[2] = {static_cast<npy_intp>(rec.size()/4), 4};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(bonded); Py_DECREF(one3); return nullptr; }
    std::copy(rec.begin(), rec.end(), dptr(out));
    Py_DECREF(pos); Py_DECREF(radii); Py_DECREF(bonded); Py_DECREF(one3);
    return reinterpret_cast<PyObject*>(out);
}



static inline double distance3(const double* p, int64_t i, int64_t j) {
    double dx = p[3*i] - p[3*j];
    double dy = p[3*i+1] - p[3*j+1];
    double dz = p[3*i+2] - p[3*j+2];
    return std::sqrt(dx*dx + dy*dy + dz*dz);
}

static inline double angle_degrees3(const double* p, int64_t a, int64_t b, int64_t c) {
    double v1x = p[3*a] - p[3*b];
    double v1y = p[3*a+1] - p[3*b+1];
    double v1z = p[3*a+2] - p[3*b+2];
    double v2x = p[3*c] - p[3*b];
    double v2y = p[3*c+1] - p[3*b+1];
    double v2z = p[3*c+2] - p[3*b+2];
    double n1 = std::sqrt(v1x*v1x + v1y*v1y + v1z*v1z);
    double n2 = std::sqrt(v2x*v2x + v2y*v2y + v2z*v2z);
    if (n1 < 1.0e-12 || n2 < 1.0e-12) return 0.0;
    double cosang = (v1x*v2x + v1y*v2y + v1z*v2z) / (n1*n2);
    cosang = std::max(-1.0, std::min(1.0, cosang));
    return std::acos(cosang) * 180.0 / 3.141592653589793238462643383279502884;
}

static std::set<std::pair<int64_t,int64_t>> pair_set_from_array(PyArrayObject* arr) {
    std::set<std::pair<int64_t,int64_t>> out;
    const int64_t* p = ci64ptr(arr);
    npy_intp m = PyArray_DIM(arr, 0);
    npy_intp stride = PyArray_DIM(arr, 1);
    for (npy_intp k = 0; k < m; ++k) {
        int64_t i = p[k*stride];
        int64_t j = p[k*stride + 1];
        if (i > j) std::swap(i, j);
        out.insert({i, j});
    }
    return out;
}

PyObject* hydrogen_bonds(PyObject*, PyObject* args) {
    PyObject *positions_obj=nullptr, *donor_h_obj=nullptr, *acceptors_obj=nullptr, *bonded_obj=nullptr, *components_obj=nullptr;
    long max_results = 2000;
    if (!PyArg_ParseTuple(args, "OOOOOl", &positions_obj, &donor_h_obj, &acceptors_obj, &bonded_obj, &components_obj, &max_results)) return nullptr;
    PyArrayObject* pos = as_array(positions_obj, NPY_DOUBLE, 2, "positions"); if (!pos) return nullptr;
    PyArrayObject* donor_h = as_array(donor_h_obj, NPY_INT64, 2, "donor_h_pairs"); if (!donor_h) { Py_DECREF(pos); return nullptr; }
    PyArrayObject* acc = as_array(acceptors_obj, NPY_INT64, 1, "acceptor_indices"); if (!acc) { Py_DECREF(pos); Py_DECREF(donor_h); return nullptr; }
    PyArrayObject* bonded = as_array(bonded_obj, NPY_INT64, 2, "bonded_pairs"); if (!bonded) { Py_DECREF(pos); Py_DECREF(donor_h); Py_DECREF(acc); return nullptr; }
    PyArrayObject* comps = as_array(components_obj, NPY_INT64, 1, "component_ids"); if (!comps) { Py_DECREF(pos); Py_DECREF(donor_h); Py_DECREF(acc); Py_DECREF(bonded); return nullptr; }
    int64_t n = PyArray_DIM(pos,0);
    if (PyArray_DIM(pos,1) != 3 || PyArray_DIM(comps,0) != n || PyArray_DIM(donor_h,1) < 2 || PyArray_DIM(bonded,1) < 2) {
        PyErr_SetString(PyExc_ValueError, "invalid hydrogen_bonds input dimensions");
        Py_DECREF(pos); Py_DECREF(donor_h); Py_DECREF(acc); Py_DECREF(bonded); Py_DECREF(comps); return nullptr;
    }
    const double* p = cdptr(pos);
    const int64_t* dh = ci64ptr(donor_h);
    const int64_t* ap = ci64ptr(acc);
    const int64_t* cp = ci64ptr(comps);
    npy_intp ndh = PyArray_DIM(donor_h,0);
    npy_intp sdh = PyArray_DIM(donor_h,1);
    npy_intp na = PyArray_DIM(acc,0);
    std::set<std::pair<int64_t,int64_t>> bonded_set = pair_set_from_array(bonded);
    std::vector<double> rec;
    rec.reserve(std::min<long>(max_results, 256) * 7);
    for (npy_intp u = 0; u < ndh && static_cast<long>(rec.size()/7) < max_results; ++u) {
        int64_t d = dh[u*sdh];
        int64_t h = dh[u*sdh + 1];
        if (d < 0 || h < 0 || d >= n || h >= n) continue;
        for (npy_intp q = 0; q < na && static_cast<long>(rec.size()/7) < max_results; ++q) {
            int64_t a = ap[q];
            if (a < 0 || a >= n || a == d || a == h) continue;
            int64_t x1=d, y1=a; if (x1>y1) std::swap(x1,y1);
            int64_t x2=h, y2=a; if (x2>y2) std::swap(x2,y2);
            if (bonded_set.count({x1,y1}) || bonded_set.count({x2,y2})) continue;
            double ha = distance3(p, h, a);
            if (ha > 2.75) continue;
            double da = distance3(p, d, a);
            if (da > 3.45) continue;
            double angle = angle_degrees3(p, d, h, a);
            if (angle < 120.0) continue;
            rec.push_back(static_cast<double>(d));
            rec.push_back(static_cast<double>(h));
            rec.push_back(static_cast<double>(a));
            rec.push_back(ha);
            rec.push_back(da);
            rec.push_back(angle);
            rec.push_back(cp[d] != cp[a] ? 1.0 : 0.0);
        }
    }
    npy_intp dims[2] = {static_cast<npy_intp>(rec.size()/7), 7};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(pos); Py_DECREF(donor_h); Py_DECREF(acc); Py_DECREF(bonded); Py_DECREF(comps); return nullptr; }
    std::copy(rec.begin(), rec.end(), dptr(out));
    Py_DECREF(pos); Py_DECREF(donor_h); Py_DECREF(acc); Py_DECREF(bonded); Py_DECREF(comps);
    return reinterpret_cast<PyObject*>(out);
}

PyObject* halogen_bonds(PyObject*, PyObject* args) {
    PyObject *positions_obj=nullptr, *donor_x_obj=nullptr, *acceptors_obj=nullptr, *radii_obj=nullptr, *bonded_obj=nullptr;
    long max_results = 1000;
    if (!PyArg_ParseTuple(args, "OOOOOl", &positions_obj, &donor_x_obj, &acceptors_obj, &radii_obj, &bonded_obj, &max_results)) return nullptr;
    PyArrayObject* pos = as_array(positions_obj, NPY_DOUBLE, 2, "positions"); if (!pos) return nullptr;
    PyArrayObject* donor_x = as_array(donor_x_obj, NPY_INT64, 2, "donor_x_pairs"); if (!donor_x) { Py_DECREF(pos); return nullptr; }
    PyArrayObject* acc = as_array(acceptors_obj, NPY_INT64, 1, "acceptor_indices"); if (!acc) { Py_DECREF(pos); Py_DECREF(donor_x); return nullptr; }
    PyArrayObject* radii = as_array(radii_obj, NPY_DOUBLE, 1, "vdw_radii"); if (!radii) { Py_DECREF(pos); Py_DECREF(donor_x); Py_DECREF(acc); return nullptr; }
    PyArrayObject* bonded = as_array(bonded_obj, NPY_INT64, 2, "bonded_pairs"); if (!bonded) { Py_DECREF(pos); Py_DECREF(donor_x); Py_DECREF(acc); Py_DECREF(radii); return nullptr; }
    int64_t n = PyArray_DIM(pos,0);
    if (PyArray_DIM(pos,1) != 3 || PyArray_DIM(radii,0) != n || PyArray_DIM(donor_x,1) < 2 || PyArray_DIM(bonded,1) < 2) {
        PyErr_SetString(PyExc_ValueError, "invalid halogen_bonds input dimensions");
        Py_DECREF(pos); Py_DECREF(donor_x); Py_DECREF(acc); Py_DECREF(radii); Py_DECREF(bonded); return nullptr;
    }
    const double* p = cdptr(pos);
    const double* r = cdptr(radii);
    const int64_t* dxp = ci64ptr(donor_x);
    const int64_t* ap = ci64ptr(acc);
    npy_intp ndx = PyArray_DIM(donor_x,0);
    npy_intp sdx = PyArray_DIM(donor_x,1);
    npy_intp na = PyArray_DIM(acc,0);
    std::set<std::pair<int64_t,int64_t>> bonded_set = pair_set_from_array(bonded);
    std::vector<double> rec;
    rec.reserve(std::min<long>(max_results, 256) * 6);
    for (npy_intp u = 0; u < ndx && static_cast<long>(rec.size()/6) < max_results; ++u) {
        int64_t d = dxp[u*sdx];
        int64_t x = dxp[u*sdx + 1];
        if (d < 0 || x < 0 || d >= n || x >= n) continue;
        for (npy_intp q = 0; q < na && static_cast<long>(rec.size()/6) < max_results; ++q) {
            int64_t a = ap[q];
            if (a < 0 || a >= n || a == x || a == d) continue;
            int64_t x1=x, y1=a; if (x1>y1) std::swap(x1,y1);
            if (bonded_set.count({x1,y1})) continue;
            double dist = distance3(p, x, a);
            if (dist > 4.0) continue;
            double angle = angle_degrees3(p, d, x, a);
            double cutoff = r[x] + r[a] + 0.15;
            if (dist <= cutoff && angle >= 145.0) {
                rec.push_back(static_cast<double>(d));
                rec.push_back(static_cast<double>(x));
                rec.push_back(static_cast<double>(a));
                rec.push_back(dist);
                rec.push_back(angle);
                rec.push_back(cutoff);
            }
        }
    }
    npy_intp dims[2] = {static_cast<npy_intp>(rec.size()/6), 6};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(pos); Py_DECREF(donor_x); Py_DECREF(acc); Py_DECREF(radii); Py_DECREF(bonded); return nullptr; }
    std::copy(rec.begin(), rec.end(), dptr(out));
    Py_DECREF(pos); Py_DECREF(donor_x); Py_DECREF(acc); Py_DECREF(radii); Py_DECREF(bonded);
    return reinterpret_cast<PyObject*>(out);
}

}  // namespace molevia_native

namespace molevia_native {

PyObject* grow_component_graph(PyObject*, PyObject* args) {
    PyObject *component_ids_obj=nullptr, *interaction_pairs_obj=nullptr, *seed_atoms_obj=nullptr;
    long generations = 1;
    if (!PyArg_ParseTuple(args, "OOOl", &component_ids_obj, &interaction_pairs_obj, &seed_atoms_obj, &generations)) return nullptr;
    PyArrayObject* comps_arr = as_array(component_ids_obj, NPY_INT64, 1, "component_ids"); if (!comps_arr) return nullptr;
    PyArrayObject* pairs_arr = as_array(interaction_pairs_obj, NPY_INT64, 2, "interaction_pairs"); if (!pairs_arr) { Py_DECREF(comps_arr); return nullptr; }
    PyArrayObject* seeds_arr = as_array(seed_atoms_obj, NPY_INT64, 1, "seed_atom_indices"); if (!seeds_arr) { Py_DECREF(comps_arr); Py_DECREF(pairs_arr); return nullptr; }
    const int64_t n = PyArray_DIM(comps_arr, 0);
    if (PyArray_DIM(pairs_arr, 1) < 2) {
        PyErr_SetString(PyExc_ValueError, "interaction_pairs must have shape (m, 2)");
        Py_DECREF(comps_arr); Py_DECREF(pairs_arr); Py_DECREF(seeds_arr); return nullptr;
    }
    const int64_t* comps = ci64ptr(comps_arr);
    const int64_t* pairs = ci64ptr(pairs_arr);
    const int64_t* seeds = ci64ptr(seeds_arr);
    const npy_intp npairs = PyArray_DIM(pairs_arr, 0);
    const npy_intp pair_stride = PyArray_DIM(pairs_arr, 1);
    const npy_intp nseeds = PyArray_DIM(seeds_arr, 0);

    std::set<int64_t> seed_components_set;
    for (npy_intp k = 0; k < nseeds; ++k) {
        int64_t atom = seeds[k];
        if (atom >= 0 && atom < n) seed_components_set.insert(comps[atom]);
    }

    std::map<int64_t, std::set<int64_t>> graph;
    for (npy_intp k = 0; k < npairs; ++k) {
        int64_t a = pairs[k * pair_stride];
        int64_t b = pairs[k * pair_stride + 1];
        if (a < 0 || b < 0 || a >= n || b >= n) continue;
        int64_t ca = comps[a];
        int64_t cb = comps[b];
        if (ca == cb) continue;
        graph[ca].insert(cb);
        graph[cb].insert(ca);
    }

    std::set<int64_t> include = seed_components_set;
    std::set<int64_t> frontier = seed_components_set;
    const long depth = std::max<long>(1, generations);
    for (long gen = 0; gen < depth && !frontier.empty(); ++gen) {
        std::set<int64_t> next_frontier;
        for (int64_t cid : frontier) {
            auto it = graph.find(cid);
            if (it == graph.end()) continue;
            for (int64_t nb : it->second) {
                if (include.insert(nb).second) next_frontier.insert(nb);
            }
        }
        frontier.swap(next_frontier);
    }

    std::vector<int64_t> selected_atoms;
    selected_atoms.reserve(static_cast<size_t>(n));
    for (int64_t atom = 0; atom < n; ++atom) {
        if (include.count(comps[atom])) selected_atoms.push_back(atom);
    }

    std::set<std::pair<int64_t, int64_t>> edge_set;
    for (const auto& item : graph) {
        for (int64_t nb : item.second) {
            int64_t a = item.first, b = nb;
            if (a > b) std::swap(a, b);
            edge_set.insert({a, b});
        }
    }

    npy_intp dims_seed[1] = {static_cast<npy_intp>(seed_components_set.size())};
    PyArrayObject* out_seed = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims_seed, NPY_INT64));
    npy_intp dims_inc[1] = {static_cast<npy_intp>(include.size())};
    PyArrayObject* out_inc = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims_inc, NPY_INT64));
    npy_intp dims_sel[1] = {static_cast<npy_intp>(selected_atoms.size())};
    PyArrayObject* out_sel = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims_sel, NPY_INT64));
    npy_intp dims_edges[2] = {static_cast<npy_intp>(edge_set.size()), 2};
    PyArrayObject* out_edges = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, dims_edges, NPY_INT64));
    if (!out_seed || !out_inc || !out_sel || !out_edges) {
        Py_XDECREF(out_seed); Py_XDECREF(out_inc); Py_XDECREF(out_sel); Py_XDECREF(out_edges);
        Py_DECREF(comps_arr); Py_DECREF(pairs_arr); Py_DECREF(seeds_arr); return nullptr;
    }

    int64_t* ps = i64ptr(out_seed);
    for (int64_t cid : seed_components_set) *ps++ = cid;
    int64_t* pi = i64ptr(out_inc);
    for (int64_t cid : include) *pi++ = cid;
    int64_t* pa = i64ptr(out_sel);
    for (int64_t atom : selected_atoms) *pa++ = atom;
    int64_t* pe = i64ptr(out_edges);
    for (const auto& e : edge_set) { *pe++ = e.first; *pe++ = e.second; }

    Py_DECREF(comps_arr); Py_DECREF(pairs_arr); Py_DECREF(seeds_arr);
    return Py_BuildValue("NNNN", out_seed, out_inc, out_sel, out_edges);
}

}  // namespace molevia_native
