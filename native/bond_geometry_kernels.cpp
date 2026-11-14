#include "native_common.hpp"

namespace molevia_native {
namespace {

struct Vec3 {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

inline Vec3 add(const Vec3& a, const Vec3& b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3 sub(const Vec3& a, const Vec3& b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3 scale(const Vec3& a, double s) { return {a.x * s, a.y * s, a.z * s}; }
inline double dot(const Vec3& a, const Vec3& b) { return a.x*b.x + a.y*b.y + a.z*b.z; }
inline Vec3 cross(const Vec3& a, const Vec3& b) {
    return {a.y*b.z - a.z*b.y, a.z*b.x - a.x*b.z, a.x*b.y - a.y*b.x};
}
inline double norm(const Vec3& a) { return std::sqrt(dot(a, a)); }
inline Vec3 unit(const Vec3& a) {
    const double n = norm(a);
    if (n < 1.0e-12 || !std::isfinite(n)) return {};
    return scale(a, 1.0 / n);
}
inline Vec3 perpendicular(const Vec3& p1, const Vec3& p2, double amount) {
    const Vec3 direction = unit(sub(p2, p1));
    Vec3 axis = cross(direction, {0.0, 0.0, 1.0});
    if (norm(axis) < 1.0e-8) axis = cross(direction, {0.0, 1.0, 0.0});
    return scale(unit(axis), amount);
}

inline void append_line(std::vector<float>& points, std::vector<int64_t>& cells, const Vec3& p1, const Vec3& p2) {
    const int64_t p0 = static_cast<int64_t>(points.size() / 3);
    points.push_back(static_cast<float>(p1.x)); points.push_back(static_cast<float>(p1.y)); points.push_back(static_cast<float>(p1.z));
    points.push_back(static_cast<float>(p2.x)); points.push_back(static_cast<float>(p2.y)); points.push_back(static_cast<float>(p2.z));
    cells.push_back(2); cells.push_back(p0); cells.push_back(p0 + 1);
}

inline int normalized_order(int64_t value) {
    return static_cast<int>(std::max<int64_t>(1, std::min<int64_t>(4, value)));
}

void append_dotted(
    std::vector<float>& points,
    std::vector<int64_t>& cells,
    const Vec3& q1,
    const Vec3& q2,
    bool line_display
) {
    const Vec3 delta = sub(q2, q1);
    const double length = norm(delta);
    if (length <= 1.0e-8) return;
    const Vec3 direction = scale(delta, 1.0 / length);
    const double dash_len = line_display ? 0.095 : 0.115;
    const double gap_len = line_display ? 0.075 : 0.095;
    const double pitch = dash_len + gap_len;
    const int count = std::max(3, static_cast<int>(std::floor((length + gap_len) / pitch)));
    const double used = count * dash_len + (count - 1) * gap_len;
    const double start_offset = std::max(0.0, 0.5 * (length - used));
    for (int idx = 0; idx < count; ++idx) {
        const double s0 = start_offset + idx * pitch;
        const double s1 = std::min(s0 + dash_len, length);
        if (s1 <= s0) continue;
        append_line(points, cells, add(q1, scale(direction, s0)), add(q1, scale(direction, s1)));
    }
}

}  // namespace

PyObject* build_bond_geometry(PyObject*, PyObject* args) {
    PyObject *positions_obj=nullptr, *pairs_obj=nullptr, *orders_obj=nullptr, *aromatic_offsets_obj=nullptr;
    const char* display_mode=nullptr;
    int explicit_orders=1;
    if (!PyArg_ParseTuple(
        args,
        "OOOOsp",
        &positions_obj,
        &pairs_obj,
        &orders_obj,
        &aromatic_offsets_obj,
        &display_mode,
        &explicit_orders
    )) return nullptr;

    PyArrayObject* positions = as_array(positions_obj, NPY_DOUBLE, 2, "positions");
    if (!positions) return nullptr;
    PyArrayObject* pairs = as_array(pairs_obj, NPY_INT64, 2, "bond_pairs");
    if (!pairs) { Py_DECREF(positions); return nullptr; }
    PyArrayObject* orders = as_array(orders_obj, NPY_INT64, 1, "bond_orders");
    if (!orders) { Py_DECREF(positions); Py_DECREF(pairs); return nullptr; }
    PyArrayObject* aromatic_offsets = as_array(aromatic_offsets_obj, NPY_DOUBLE, 2, "aromatic_offsets");
    if (!aromatic_offsets) { Py_DECREF(positions); Py_DECREF(pairs); Py_DECREF(orders); return nullptr; }

    const npy_intp atom_count = PyArray_DIM(positions, 0);
    const npy_intp bond_count = PyArray_DIM(pairs, 0);
    if (
        PyArray_DIM(positions, 1) != 3 ||
        PyArray_DIM(pairs, 1) < 2 ||
        PyArray_DIM(orders, 0) != bond_count ||
        PyArray_DIM(aromatic_offsets, 0) != bond_count ||
        PyArray_DIM(aromatic_offsets, 1) != 3
    ) {
        PyErr_SetString(PyExc_ValueError, "invalid bond geometry array dimensions");
        Py_DECREF(positions); Py_DECREF(pairs); Py_DECREF(orders); Py_DECREF(aromatic_offsets);
        return nullptr;
    }

    const double* pos = cdptr(positions);
    const int64_t* pair_data = ci64ptr(pairs);
    const int64_t* order_data = ci64ptr(orders);
    const double* offset_data = cdptr(aromatic_offsets);
    const npy_intp pair_stride = PyArray_DIM(pairs, 1);
    const bool line_display = std::string(display_mode ? display_mode : "") == "Line";
    const double offset_amount = line_display ? 0.045 : 0.12;

    std::vector<float> points;
    std::vector<int64_t> cells;
    points.reserve(static_cast<size_t>(bond_count) * 6U);
    cells.reserve(static_cast<size_t>(bond_count) * 3U);

    for (npy_intp k = 0; k < bond_count; ++k) {
        const int64_t i = pair_data[k*pair_stride];
        const int64_t j = pair_data[k*pair_stride + 1];
        if (i < 0 || j < 0 || i >= atom_count || j >= atom_count) continue;
        const Vec3 p1{pos[3*i], pos[3*i + 1], pos[3*i + 2]};
        const Vec3 p2{pos[3*j], pos[3*j + 1], pos[3*j + 2]};
        if (!explicit_orders) {
            append_line(points, cells, p1, p2);
            continue;
        }
        const int order = normalized_order(order_data[k]);
        Vec3 off = perpendicular(p1, p2, offset_amount);
        if (order == 4) {
            const Vec3 requested{offset_data[3*k], offset_data[3*k + 1], offset_data[3*k + 2]};
            if (norm(requested) > 1.0e-8) off = requested;
            append_line(points, cells, sub(p1, off), sub(p2, off));
            append_dotted(points, cells, add(p1, off), add(p2, off), line_display);
        } else if (order == 1) {
            append_line(points, cells, p1, p2);
        } else if (order == 2) {
            append_line(points, cells, add(p1, off), add(p2, off));
            append_line(points, cells, sub(p1, off), sub(p2, off));
        } else {
            append_line(points, cells, p1, p2);
            append_line(points, cells, add(p1, off), add(p2, off));
            append_line(points, cells, sub(p1, off), sub(p2, off));
        }
    }

    const npy_intp n_lines = static_cast<npy_intp>(cells.size() / 3);
    npy_intp point_dims[2] = {n_lines * 2, 3};
    npy_intp cell_dims[2] = {n_lines, 3};
    PyArrayObject* points_out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, point_dims, NPY_FLOAT32));
    PyArrayObject* cells_out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(2, cell_dims, NPY_INT64));
    if (!points_out || !cells_out) {
        Py_XDECREF(points_out); Py_XDECREF(cells_out);
        Py_DECREF(positions); Py_DECREF(pairs); Py_DECREF(orders); Py_DECREF(aromatic_offsets);
        return nullptr;
    }
    std::copy(points.begin(), points.end(), static_cast<float*>(PyArray_DATA(points_out)));
    std::copy(cells.begin(), cells.end(), i64ptr(cells_out));
    Py_DECREF(positions); Py_DECREF(pairs); Py_DECREF(orders); Py_DECREF(aromatic_offsets);
    return Py_BuildValue("NN", reinterpret_cast<PyObject*>(points_out), reinterpret_cast<PyObject*>(cells_out));
}

}  // namespace molevia_native
