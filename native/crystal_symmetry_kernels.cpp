#include "native_common.hpp"

#include <sstream>
#include <unordered_set>

namespace molevia_native {
namespace {

inline double round_nearest(double x) {
    return std::floor(x + 0.5);
}

inline double cart_norm_from_frac_delta(const double* frac_to_cart, const double d0, const double d1, const double d2) {
    // UnitCell.frac_to_cartesian(frac) uses row-vector multiplication by the
    // 3x3 matrix, so cart_j = sum_i frac_i * matrix[i, j].
    const double x = d0 * frac_to_cart[0] + d1 * frac_to_cart[3] + d2 * frac_to_cart[6];
    const double y = d0 * frac_to_cart[1] + d1 * frac_to_cart[4] + d2 * frac_to_cart[7];
    const double z = d0 * frac_to_cart[2] + d1 * frac_to_cart[5] + d2 * frac_to_cart[8];
    return std::sqrt(x * x + y * y + z * z);
}

struct ImageResult {
    std::vector<double> frac;       // n * 3
    std::vector<int64_t> cell_shift; // n * 3
};

ImageResult unwrap_components(
    const double* raw,
    const int64_t n,
    const double* frac_to_cart,
    const double* radii,
    const int64_t* is_hydrogen,
    const int64_t display_a,
    const int64_t display_b,
    const int64_t display_c
) {
    ImageResult result;
    result.frac.assign(raw, raw + n * 3);
    result.cell_shift.assign(static_cast<size_t>(n * 3), 0);
    if (n <= 0) return result;

    std::vector<std::vector<int64_t>> adj(static_cast<size_t>(n));
    for (int64_t i = 0; i < n; ++i) {
        for (int64_t j = i + 1; j < n; ++j) {
            double d0 = raw[j * 3 + 0] - raw[i * 3 + 0];
            double d1 = raw[j * 3 + 1] - raw[i * 3 + 1];
            double d2 = raw[j * 3 + 2] - raw[i * 3 + 2];
            d0 -= round_nearest(d0);
            d1 -= round_nearest(d1);
            d2 -= round_nearest(d2);
            const double dist = cart_norm_from_frac_delta(frac_to_cart, d0, d1, d2);
            const bool has_h = (is_hydrogen[i] != 0) || (is_hydrogen[j] != 0);
            const double scale = has_h ? 1.16 : 1.22;
            const double cutoff = scale * (radii[i] + radii[j]) + 0.08;
            if (dist >= 0.25 && dist <= cutoff) {
                adj[static_cast<size_t>(i)].push_back(j);
                adj[static_cast<size_t>(j)].push_back(i);
            }
        }
    }

    std::vector<uint8_t> seen(static_cast<size_t>(n), 0);
    std::vector<int64_t> q;
    std::vector<int64_t> component;
    for (int64_t start = 0; start < n; ++start) {
        if (seen[static_cast<size_t>(start)]) continue;
        seen[static_cast<size_t>(start)] = 1;
        q.clear();
        component.clear();
        q.push_back(start);
        component.push_back(start);
        // First atom of each component is anchored at its raw transformed
        // coordinate, matching the Python implementation.
        result.frac[start * 3 + 0] = raw[start * 3 + 0];
        result.frac[start * 3 + 1] = raw[start * 3 + 1];
        result.frac[start * 3 + 2] = raw[start * 3 + 2];

        size_t head = 0;
        while (head < q.size()) {
            const int64_t i = q[head++];
            for (const int64_t j : adj[static_cast<size_t>(i)]) {
                if (seen[static_cast<size_t>(j)]) continue;
                double d0 = raw[j * 3 + 0] - raw[i * 3 + 0];
                double d1 = raw[j * 3 + 1] - raw[i * 3 + 1];
                double d2 = raw[j * 3 + 2] - raw[i * 3 + 2];
                d0 -= round_nearest(d0);
                d1 -= round_nearest(d1);
                d2 -= round_nearest(d2);
                result.frac[j * 3 + 0] = result.frac[i * 3 + 0] + d0;
                result.frac[j * 3 + 1] = result.frac[i * 3 + 1] + d1;
                result.frac[j * 3 + 2] = result.frac[i * 3 + 2] + d2;
                seen[static_cast<size_t>(j)] = 1;
                component.push_back(j);
                q.push_back(j);
            }
        }

        double min0 = std::numeric_limits<double>::infinity();
        double min1 = std::numeric_limits<double>::infinity();
        double min2 = std::numeric_limits<double>::infinity();
        for (const int64_t idx : component) {
            min0 = std::min(min0, result.frac[idx * 3 + 0]);
            min1 = std::min(min1, result.frac[idx * 3 + 1]);
            min2 = std::min(min2, result.frac[idx * 3 + 2]);
        }
        const int64_t comp0 = static_cast<int64_t>(std::floor(min0));
        const int64_t comp1 = static_cast<int64_t>(std::floor(min1));
        const int64_t comp2 = static_cast<int64_t>(std::floor(min2));
        const int64_t sh0 = display_a - comp0;
        const int64_t sh1 = display_b - comp1;
        const int64_t sh2 = display_c - comp2;
        for (const int64_t idx : component) {
            result.frac[idx * 3 + 0] += static_cast<double>(sh0);
            result.frac[idx * 3 + 1] += static_cast<double>(sh1);
            result.frac[idx * 3 + 2] += static_cast<double>(sh2);
            result.cell_shift[idx * 3 + 0] = sh0;
            result.cell_shift[idx * 3 + 1] = sh1;
            result.cell_shift[idx * 3 + 2] = sh2;
        }
    }
    return result;
}

std::string image_key(const std::vector<double>& frac, const int64_t* element_ids, const int64_t n) {
    struct Entry {
        int64_t element_id;
        double r0;
        double r1;
        double r2;
    };
    std::vector<Entry> entries;
    entries.reserve(static_cast<size_t>(n));
    for (int64_t i = 0; i < n; ++i) {
        entries.push_back(Entry{
            element_ids[i],
            std::round(frac[i * 3 + 0] * 100000.0) / 100000.0,
            std::round(frac[i * 3 + 1] * 100000.0) / 100000.0,
            std::round(frac[i * 3 + 2] * 100000.0) / 100000.0,
        });
    }
    std::sort(entries.begin(), entries.end(), [](const Entry& a, const Entry& b) {
        return std::tie(a.element_id, a.r0, a.r1, a.r2) < std::tie(b.element_id, b.r0, b.r1, b.r2);
    });
    std::ostringstream oss;
    oss.setf(std::ios::fixed);
    oss.precision(5);
    for (const Entry& e : entries) {
        oss << e.element_id << ':' << e.r0 << ',' << e.r1 << ',' << e.r2 << ';';
    }
    return oss.str();
}

}  // namespace

PyObject* expand_asu_images(PyObject*, PyObject* args) {
    PyObject *frac_obj = nullptr, *rot_obj = nullptr, *trans_obj = nullptr, *ranges_obj = nullptr;
    PyObject *frac_to_cart_obj = nullptr, *radii_obj = nullptr, *hydrogen_obj = nullptr, *element_ids_obj = nullptr;
    int deduplicate = 1;
    if (!PyArg_ParseTuple(
            args,
            "OOOOOOOOp",
            &frac_obj,
            &rot_obj,
            &trans_obj,
            &ranges_obj,
            &frac_to_cart_obj,
            &radii_obj,
            &hydrogen_obj,
            &element_ids_obj,
            &deduplicate)) {
        return nullptr;
    }

    PyArrayObject* frac_arr = as_array(frac_obj, NPY_DOUBLE, 2, "frac_positions");
    if (!frac_arr) return nullptr;
    PyArrayObject* rot_arr = as_array(rot_obj, NPY_DOUBLE, 3, "rotations");
    if (!rot_arr) { Py_DECREF(frac_arr); return nullptr; }
    PyArrayObject* trans_arr = as_array(trans_obj, NPY_DOUBLE, 2, "translations");
    if (!trans_arr) { Py_DECREF(frac_arr); Py_DECREF(rot_arr); return nullptr; }
    PyArrayObject* ranges_arr = as_array(ranges_obj, NPY_INT64, 2, "ranges");
    if (!ranges_arr) { Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); return nullptr; }
    PyArrayObject* frac_to_cart_arr = as_array(frac_to_cart_obj, NPY_DOUBLE, 2, "frac_to_cart");
    if (!frac_to_cart_arr) { Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr); return nullptr; }
    PyArrayObject* radii_arr = as_array(radii_obj, NPY_DOUBLE, 1, "covalent_radii");
    if (!radii_arr) { Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr); Py_DECREF(frac_to_cart_arr); return nullptr; }
    PyArrayObject* hydrogen_arr = as_array(hydrogen_obj, NPY_INT64, 1, "is_hydrogen");
    if (!hydrogen_arr) { Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr); Py_DECREF(frac_to_cart_arr); Py_DECREF(radii_arr); return nullptr; }
    PyArrayObject* element_ids_arr = as_array(element_ids_obj, NPY_INT64, 1, "element_ids");
    if (!element_ids_arr) { Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr); Py_DECREF(frac_to_cart_arr); Py_DECREF(radii_arr); Py_DECREF(hydrogen_arr); return nullptr; }

    const npy_intp n = PyArray_DIM(frac_arr, 0);
    const npy_intp m = PyArray_DIM(rot_arr, 0);
    if (PyArray_DIM(frac_arr, 1) != 3 || PyArray_DIM(rot_arr, 1) != 3 || PyArray_DIM(rot_arr, 2) != 3 ||
        PyArray_DIM(trans_arr, 0) != m || PyArray_DIM(trans_arr, 1) != 3 ||
        PyArray_DIM(ranges_arr, 0) != 3 || PyArray_DIM(ranges_arr, 1) != 2 ||
        PyArray_DIM(frac_to_cart_arr, 0) != 3 || PyArray_DIM(frac_to_cart_arr, 1) != 3 ||
        PyArray_DIM(radii_arr, 0) != n || PyArray_DIM(hydrogen_arr, 0) != n || PyArray_DIM(element_ids_arr, 0) != n) {
        PyErr_SetString(PyExc_ValueError, "invalid array shapes for expand_asu_images");
        Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr);
        Py_DECREF(frac_to_cart_arr); Py_DECREF(radii_arr); Py_DECREF(hydrogen_arr); Py_DECREF(element_ids_arr);
        return nullptr;
    }

    const double* frac = cdptr(frac_arr);
    const double* rot = cdptr(rot_arr);
    const double* trans = cdptr(trans_arr);
    const int64_t* ranges = ci64ptr(ranges_arr);
    const double* frac_to_cart = cdptr(frac_to_cart_arr);
    const double* radii = cdptr(radii_arr);
    const int64_t* hydrogen = ci64ptr(hydrogen_arr);
    const int64_t* element_ids = ci64ptr(element_ids_arr);

    std::vector<int64_t> site_indices;
    std::vector<int64_t> symop_indices;
    std::vector<int64_t> cell_shifts;
    std::vector<int64_t> display_shifts;
    std::vector<double> out_fracs;
    std::unordered_set<std::string> seen;

    std::vector<double> raw(static_cast<size_t>(n * 3));
    for (int64_t ia = ranges[0]; ia < ranges[1]; ++ia) {
        for (int64_t ib = ranges[2]; ib < ranges[3]; ++ib) {
            for (int64_t ic = ranges[4]; ic < ranges[5]; ++ic) {
                for (int64_t sym = 0; sym < static_cast<int64_t>(m); ++sym) {
                    const double* r = rot + sym * 9;
                    const double* t = trans + sym * 3;
                    for (int64_t i = 0; i < static_cast<int64_t>(n); ++i) {
                        const double x = frac[i * 3 + 0];
                        const double y = frac[i * 3 + 1];
                        const double z = frac[i * 3 + 2];
                        // SymmetryOperation.apply uses frac @ rotation.T + translation.
                        raw[i * 3 + 0] = x * r[0] + y * r[1] + z * r[2] + t[0];
                        raw[i * 3 + 1] = x * r[3] + y * r[4] + z * r[5] + t[1];
                        raw[i * 3 + 2] = x * r[6] + y * r[7] + z * r[8] + t[2];
                    }
                    ImageResult image = unwrap_components(raw.data(), static_cast<int64_t>(n), frac_to_cart, radii, hydrogen, ia, ib, ic);
                    if (deduplicate) {
                        const std::string key = image_key(image.frac, element_ids, static_cast<int64_t>(n));
                        if (seen.find(key) != seen.end()) continue;
                        seen.insert(key);
                    }
                    for (int64_t i = 0; i < static_cast<int64_t>(n); ++i) {
                        site_indices.push_back(i);
                        symop_indices.push_back(sym);
                        cell_shifts.push_back(image.cell_shift[i * 3 + 0]);
                        cell_shifts.push_back(image.cell_shift[i * 3 + 1]);
                        cell_shifts.push_back(image.cell_shift[i * 3 + 2]);
                        display_shifts.push_back(ia);
                        display_shifts.push_back(ib);
                        display_shifts.push_back(ic);
                        out_fracs.push_back(image.frac[i * 3 + 0]);
                        out_fracs.push_back(image.frac[i * 3 + 1]);
                        out_fracs.push_back(image.frac[i * 3 + 2]);
                    }
                }
            }
        }
    }

    npy_intp one_dim[1] = {static_cast<npy_intp>(site_indices.size())};
    npy_intp two_dim[2] = {static_cast<npy_intp>(site_indices.size()), 3};
    PyObject* site_arr = PyArray_SimpleNew(1, one_dim, NPY_INT64);
    PyObject* sym_arr = PyArray_SimpleNew(1, one_dim, NPY_INT64);
    PyObject* shift_arr = PyArray_SimpleNew(2, two_dim, NPY_INT64);
    PyObject* display_arr = PyArray_SimpleNew(2, two_dim, NPY_INT64);
    PyObject* out_frac_arr = PyArray_SimpleNew(2, two_dim, NPY_DOUBLE);
    if (!site_arr || !sym_arr || !shift_arr || !display_arr || !out_frac_arr) {
        Py_XDECREF(site_arr); Py_XDECREF(sym_arr); Py_XDECREF(shift_arr); Py_XDECREF(display_arr); Py_XDECREF(out_frac_arr);
        Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr);
        Py_DECREF(frac_to_cart_arr); Py_DECREF(radii_arr); Py_DECREF(hydrogen_arr); Py_DECREF(element_ids_arr);
        return nullptr;
    }
    std::copy(site_indices.begin(), site_indices.end(), static_cast<int64_t*>(PyArray_DATA(reinterpret_cast<PyArrayObject*>(site_arr))));
    std::copy(symop_indices.begin(), symop_indices.end(), static_cast<int64_t*>(PyArray_DATA(reinterpret_cast<PyArrayObject*>(sym_arr))));
    std::copy(cell_shifts.begin(), cell_shifts.end(), static_cast<int64_t*>(PyArray_DATA(reinterpret_cast<PyArrayObject*>(shift_arr))));
    std::copy(display_shifts.begin(), display_shifts.end(), static_cast<int64_t*>(PyArray_DATA(reinterpret_cast<PyArrayObject*>(display_arr))));
    std::copy(out_fracs.begin(), out_fracs.end(), static_cast<double*>(PyArray_DATA(reinterpret_cast<PyArrayObject*>(out_frac_arr))));

    Py_DECREF(frac_arr); Py_DECREF(rot_arr); Py_DECREF(trans_arr); Py_DECREF(ranges_arr);
    Py_DECREF(frac_to_cart_arr); Py_DECREF(radii_arr); Py_DECREF(hydrogen_arr); Py_DECREF(element_ids_arr);
    return Py_BuildValue("NNNNN", site_arr, sym_arr, shift_arr, display_arr, out_frac_arr);
}

}  // namespace molevia_native
