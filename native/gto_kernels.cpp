#include "native_common.hpp"

#include <cstdlib>
#include <cstring>

#ifdef MOLEVIA_USE_OPENMP
#include <omp.h>
#endif

namespace molevia_native {

namespace {

constexpr int kDefaultGtoThreadCap = 8;
constexpr double kDefaultGtoCutoffEpsilon = 1.0e-12;

int gto_max_threads() {
#ifdef MOLEVIA_USE_OPENMP
    return std::max(1, omp_get_max_threads());
#else
    return 1;
#endif
}

int gto_thread_count() {
    const int max_threads = gto_max_threads();
    const int default_threads = std::max(1, std::min(max_threads, kDefaultGtoThreadCap));
    const char* raw = std::getenv("MOLEVIA_GTO_THREADS");
    if (!raw || !*raw) return default_threads;
    char* end = nullptr;
    const long requested = std::strtol(raw, &end, 10);
    if (end == raw || requested <= 0) return default_threads;
    return std::max(1, std::min(max_threads, static_cast<int>(requested)));
}

bool env_truthy(const char* name) {
    const char* raw = std::getenv(name);
    if (!raw || !*raw) return false;
    return std::strcmp(raw, "1") == 0
        || std::strcmp(raw, "true") == 0
        || std::strcmp(raw, "TRUE") == 0
        || std::strcmp(raw, "yes") == 0
        || std::strcmp(raw, "YES") == 0
        || std::strcmp(raw, "on") == 0
        || std::strcmp(raw, "ON") == 0;
}

bool gto_cutoff_enabled() {
    return !env_truthy("MOLEVIA_DISABLE_GTO_CUTOFF");
}

double gto_cutoff_epsilon() {
    const char* raw = std::getenv("MOLEVIA_GTO_CUTOFF_EPS");
    if (!raw || !*raw) return kDefaultGtoCutoffEpsilon;
    char* end = nullptr;
    const double parsed = std::strtod(raw, &end);
    if (end == raw || !std::isfinite(parsed) || parsed <= 0.0) return kDefaultGtoCutoffEpsilon;
    return parsed;
}

}  // namespace

PyObject* gto_parallel_info(PyObject*, PyObject*) {
#ifdef MOLEVIA_USE_OPENMP
    const int enabled = 1;
#else
    const int enabled = 0;
#endif
    return Py_BuildValue(
        "{s:O,s:i,s:i,s:i}",
        "openmp_enabled", enabled ? Py_True : Py_False,
        "max_threads", gto_max_threads(),
        "selected_threads", gto_thread_count(),
        "thread_cap", kDefaultGtoThreadCap
    );
}

PyObject* gto_cutoff_info(PyObject*, PyObject*) {
    return Py_BuildValue(
        "{s:O,s:d}",
        "enabled", gto_cutoff_enabled() ? Py_True : Py_False,
        "epsilon", gto_cutoff_epsilon()
    );
}


static long double_factorial_odd(int n) {
    if (n <= 0) return 1;
    long value = 1;
    for (int k = n; k > 0; k -= 2) value *= k;
    return value;
}

inline double pow_int_small(double x, int n) {
    switch (n) {
        case 0: return 1.0;
        case 1: return x;
        case 2: return x * x;
        case 3: return x * x * x;
        case 4: { double x2 = x * x; return x2 * x2; }
        default: return std::pow(x, static_cast<double>(n));
    }
}

struct PreparedShellGroup {
    int64_t first_function = 0;
    int64_t function_count = 0;
    int angular_momentum = 0;
    bool shared_radial = true;
    double center[3] = {0.0, 0.0, 0.0};
    std::vector<double> primitive_exponents;
    std::vector<double> primitive_radial_weights;
    std::vector<int64_t> function_angular_offsets;
    std::vector<double> angular_weights;
    std::vector<double> fallback_normalized_weights;
    std::vector<int64_t> angular_lx;
    std::vector<int64_t> angular_ly;
    std::vector<int64_t> angular_lz;
};

struct PreparedBasis {
    int64_t n_functions = 0;
    std::vector<PreparedShellGroup> shell_groups;
};

struct PreparedMoCutoffGroup {
    bool enabled = false;
    double shell_cutoff_r2 = std::numeric_limits<double>::infinity();
    std::vector<double> primitive_cutoff_r2;
};

struct PreparedMoCutoffPolicy {
    bool enabled = false;
    double epsilon = kDefaultGtoCutoffEpsilon;
    std::vector<PreparedMoCutoffGroup> groups;
};

static int function_angular_momentum(
    int64_t function,
    const int64_t* angular_offsets,
    const int64_t* lx_arr,
    const int64_t* ly_arr,
    const int64_t* lz_arr
) {
    const int64_t a0 = angular_offsets[function];
    const int64_t a1 = angular_offsets[function + 1];
    if (a0 >= a1) return 0;
    const int first = static_cast<int>(lx_arr[a0] + ly_arr[a0] + lz_arr[a0]);
    for (int64_t a = a0 + 1; a < a1; ++a) {
        const int current = static_cast<int>(lx_arr[a] + ly_arr[a] + lz_arr[a]);
        if (current != first) return -1;
    }
    return first;
}

static bool same_radial_signature(
    int64_t reference,
    int64_t candidate,
    int angular_momentum,
    const double* centers,
    const int64_t* primitive_offsets,
    const double* primitive_exponents,
    const double* primitive_coefficients,
    const int64_t* angular_offsets,
    const int64_t* angular_lx,
    const int64_t* angular_ly,
    const int64_t* angular_lz
) {
    if (function_angular_momentum(candidate, angular_offsets, angular_lx, angular_ly, angular_lz) != angular_momentum) {
        return false;
    }
    for (int axis = 0; axis < 3; ++axis) {
        if (centers[3 * reference + axis] != centers[3 * candidate + axis]) return false;
    }
    const int64_t reference_p0 = primitive_offsets[reference];
    const int64_t reference_p1 = primitive_offsets[reference + 1];
    const int64_t candidate_p0 = primitive_offsets[candidate];
    const int64_t candidate_p1 = primitive_offsets[candidate + 1];
    if ((reference_p1 - reference_p0) != (candidate_p1 - candidate_p0)) return false;
    for (int64_t offset = 0; offset < reference_p1 - reference_p0; ++offset) {
        if (primitive_exponents[reference_p0 + offset] != primitive_exponents[candidate_p0 + offset]) return false;
        if (primitive_coefficients[reference_p0 + offset] != primitive_coefficients[candidate_p0 + offset]) return false;
    }
    return true;
}

static double shell_radial_normalization(int angular_momentum, double exponent) {
    const double pi = 3.141592653589793238462643383279502884;
    const int L = angular_momentum;
    const double numer = std::pow(2.0, 2 * L + 1.5) * std::pow(exponent, L + 1.5);
    return std::sqrt(numer / std::pow(pi, 1.5));
}

static double angular_normalization(int lx, int ly, int lz) {
    const double denom = static_cast<double>(double_factorial_odd(2 * lx - 1))
                       * static_cast<double>(double_factorial_odd(2 * ly - 1))
                       * static_cast<double>(double_factorial_odd(2 * lz - 1));
    return 1.0 / std::sqrt(denom);
}

static PreparedBasis prepare_basis(
    int64_t n_functions,
    const double* centers,
    const int64_t* prim_offsets,
    const double* exps,
    const double* prim_coeffs,
    const int64_t* ang_offsets,
    const double* ang_factors,
    const int64_t* lx_arr,
    const int64_t* ly_arr,
    const int64_t* lz_arr
) {
    PreparedBasis prepared;
    prepared.n_functions = n_functions;
    prepared.shell_groups.reserve(static_cast<size_t>(n_functions));

    int64_t function = 0;
    while (function < n_functions) {
        const int angular_momentum = function_angular_momentum(function, ang_offsets, lx_arr, ly_arr, lz_arr);
        // Supported FCHK Cartesian/real-spherical functions contain terms with
        // one total angular momentum.  A negative value is kept as a singleton
        // group and evaluated using the first term's momentum below.
        const int group_momentum = angular_momentum >= 0
            ? angular_momentum
            : static_cast<int>(lx_arr[ang_offsets[function]] + ly_arr[ang_offsets[function]] + lz_arr[ang_offsets[function]]);

        int64_t group_end = function + 1;
        if (angular_momentum >= 0) {
            while (
                group_end < n_functions
                && same_radial_signature(
                    function,
                    group_end,
                    group_momentum,
                    centers,
                    prim_offsets,
                    exps,
                    prim_coeffs,
                    ang_offsets,
                    lx_arr,
                    ly_arr,
                    lz_arr
                )
            ) {
                ++group_end;
            }
        }

        PreparedShellGroup group;
        group.first_function = function;
        group.function_count = group_end - function;
        group.angular_momentum = group_momentum;
        group.shared_radial = angular_momentum >= 0;
        group.center[0] = centers[3 * function + 0];
        group.center[1] = centers[3 * function + 1];
        group.center[2] = centers[3 * function + 2];

        const int64_t p0 = prim_offsets[function];
        const int64_t p1 = prim_offsets[function + 1];
        group.primitive_exponents.reserve(static_cast<size_t>(p1 - p0));
        group.primitive_radial_weights.reserve(static_cast<size_t>(p1 - p0));
        for (int64_t p = p0; p < p1; ++p) {
            group.primitive_exponents.push_back(exps[p]);
            if (group.shared_radial) {
                group.primitive_radial_weights.push_back(
                    prim_coeffs[p] * shell_radial_normalization(group_momentum, exps[p])
                );
            } else {
                group.primitive_radial_weights.push_back(prim_coeffs[p]);
            }
        }

        group.function_angular_offsets.reserve(static_cast<size_t>(group.function_count) + 1U);
        group.function_angular_offsets.push_back(0);
        for (int64_t f = function; f < group_end; ++f) {
            const int64_t a0 = ang_offsets[f];
            const int64_t a1 = ang_offsets[f + 1];
            for (int64_t a = a0; a < a1; ++a) {
                const int lx = static_cast<int>(lx_arr[a]);
                const int ly = static_cast<int>(ly_arr[a]);
                const int lz = static_cast<int>(lz_arr[a]);
                group.angular_weights.push_back(ang_factors[a] * angular_normalization(lx, ly, lz));
                group.angular_lx.push_back(lx_arr[a]);
                group.angular_ly.push_back(ly_arr[a]);
                group.angular_lz.push_back(lz_arr[a]);
            }
            group.function_angular_offsets.push_back(static_cast<int64_t>(group.angular_weights.size()));
        }
        if (!group.shared_radial) {
            const int64_t a0 = ang_offsets[function];
            const int64_t a1 = ang_offsets[function + 1];
            const int64_t n_angular = a1 - a0;
            group.fallback_normalized_weights.reserve(
                static_cast<size_t>(p1 - p0) * static_cast<size_t>(n_angular)
            );
            for (int64_t p = p0; p < p1; ++p) {
                for (int64_t a = a0; a < a1; ++a) {
                    const int lx = static_cast<int>(lx_arr[a]);
                    const int ly = static_cast<int>(ly_arr[a]);
                    const int lz = static_cast<int>(lz_arr[a]);
                    const int L = lx + ly + lz;
                    group.fallback_normalized_weights.push_back(
                        prim_coeffs[p]
                        * ang_factors[a]
                        * shell_radial_normalization(L, exps[p])
                        * angular_normalization(lx, ly, lz)
                    );
                }
            }
        }
        prepared.shell_groups.push_back(std::move(group));
        function = group_end;
    }
    return prepared;
}

static double primitive_tail_bound(
    int angular_momentum,
    double amplitude,
    double exponent,
    double r2
) {
    if (!(amplitude > 0.0) || !(exponent > 0.0)) return 0.0;
    double angular_radius = 1.0;
    if (angular_momentum > 0) {
        angular_radius = std::pow(std::max(0.0, r2), 0.5 * static_cast<double>(angular_momentum));
    }
    return amplitude * angular_radius * std::exp(-exponent * r2);
}

static double primitive_cutoff_radius_squared(
    int angular_momentum,
    double amplitude,
    double exponent,
    double threshold
) {
    if (!(amplitude > 0.0) || !(exponent > 0.0) || !(threshold > 0.0)) return 0.0;
    const double peak_r2 = angular_momentum > 0
        ? static_cast<double>(angular_momentum) / (2.0 * exponent)
        : 0.0;
    if (primitive_tail_bound(angular_momentum, amplitude, exponent, peak_r2) <= threshold) {
        return 0.0;
    }
    double low = peak_r2;
    double high = std::max(1.0, peak_r2);
    while (primitive_tail_bound(angular_momentum, amplitude, exponent, high) > threshold) {
        high = high > 0.0 ? high * 4.0 : 1.0;
        if (high > 1.0e12) return std::numeric_limits<double>::infinity();
    }
    for (int iteration = 0; iteration < 64; ++iteration) {
        const double mid = 0.5 * (low + high);
        if (primitive_tail_bound(angular_momentum, amplitude, exponent, mid) > threshold) {
            low = mid;
        } else {
            high = mid;
        }
    }
    // Move the threshold very slightly outward so rounding cannot make the
    // cutoff less conservative than the analytical tail bound.
    return high * (1.0 + 1.0e-12) + 1.0e-12;
}

static PreparedMoCutoffPolicy build_mo_cutoff_policy(
    const PreparedBasis& basis,
    const double* coefficients
) {
    PreparedMoCutoffPolicy policy;
    policy.enabled = gto_cutoff_enabled();
    policy.epsilon = gto_cutoff_epsilon();
    policy.groups.resize(basis.shell_groups.size());
    if (!policy.enabled) return policy;

    size_t primitive_term_count = 0;
    for (const PreparedShellGroup& group : basis.shell_groups) {
        if (group.shared_radial) primitive_term_count += group.primitive_exponents.size();
    }
    if (primitive_term_count == 0) {
        policy.enabled = false;
        return policy;
    }
    const double primitive_budget = policy.epsilon / static_cast<double>(primitive_term_count);

    for (size_t group_index = 0; group_index < basis.shell_groups.size(); ++group_index) {
        const PreparedShellGroup& group = basis.shell_groups[group_index];
        PreparedMoCutoffGroup& cutoff = policy.groups[group_index];
        if (!group.shared_radial) continue;

        double coefficient_angular_bound = 0.0;
        for (int64_t local_function = 0; local_function < group.function_count; ++local_function) {
            const int64_t function_index = group.first_function + local_function;
            double angular_bound = 0.0;
            const int64_t a0 = group.function_angular_offsets[static_cast<size_t>(local_function)];
            const int64_t a1 = group.function_angular_offsets[static_cast<size_t>(local_function + 1)];
            for (int64_t a = a0; a < a1; ++a) {
                angular_bound += std::abs(group.angular_weights[static_cast<size_t>(a)]);
            }
            coefficient_angular_bound += std::abs(coefficients[function_index]) * angular_bound;
        }

        cutoff.enabled = true;
        cutoff.shell_cutoff_r2 = 0.0;
        cutoff.primitive_cutoff_r2.reserve(group.primitive_exponents.size());
        for (size_t p = 0; p < group.primitive_exponents.size(); ++p) {
            const double amplitude = std::abs(group.primitive_radial_weights[p]) * coefficient_angular_bound;
            const double primitive_r2 = primitive_cutoff_radius_squared(
                group.angular_momentum,
                amplitude,
                group.primitive_exponents[p],
                primitive_budget
            );
            cutoff.primitive_cutoff_r2.push_back(primitive_r2);
            cutoff.shell_cutoff_r2 = std::max(cutoff.shell_cutoff_r2, primitive_r2);
        }
    }
    return policy;
}

static double eval_shell_radial(const PreparedShellGroup& group, double r2) {
    double radial_sum = 0.0;
    const size_t n_primitives = group.primitive_exponents.size();
    for (size_t p = 0; p < n_primitives; ++p) {
        radial_sum += group.primitive_radial_weights[p] * std::exp(-group.primitive_exponents[p] * r2);
    }
    return radial_sum;
}

static double eval_shell_radial_cutoff(
    const PreparedShellGroup& group,
    const PreparedMoCutoffGroup& cutoff,
    double r2
) {
    double radial_sum = 0.0;
    const size_t n_primitives = group.primitive_exponents.size();
    for (size_t p = 0; p < n_primitives; ++p) {
        if (cutoff.enabled && r2 > cutoff.primitive_cutoff_r2[p]) continue;
        radial_sum += group.primitive_radial_weights[p] * std::exp(-group.primitive_exponents[p] * r2);
    }
    return radial_sum;
}

static double eval_shell_angular_function(
    const PreparedShellGroup& group,
    int64_t local_function,
    double x,
    double y,
    double z
) {
    double angular_sum = 0.0;
    const int64_t a0 = group.function_angular_offsets[static_cast<size_t>(local_function)];
    const int64_t a1 = group.function_angular_offsets[static_cast<size_t>(local_function + 1)];
    for (int64_t a = a0; a < a1; ++a) {
        const int lx = static_cast<int>(group.angular_lx[static_cast<size_t>(a)]);
        const int ly = static_cast<int>(group.angular_ly[static_cast<size_t>(a)]);
        const int lz = static_cast<int>(group.angular_lz[static_cast<size_t>(a)]);
        angular_sum += group.angular_weights[static_cast<size_t>(a)]
                     * pow_int_small(x, lx)
                     * pow_int_small(y, ly)
                     * pow_int_small(z, lz);
    }
    return angular_sum;
}

static double eval_mixed_function_fallback(
    const PreparedShellGroup& group,
    double x,
    double y,
    double z,
    double r2
) {
    double value = 0.0;
    const int64_t a0 = group.function_angular_offsets[0];
    const int64_t a1 = group.function_angular_offsets[1];
    const int64_t n_angular = a1 - a0;
    for (size_t p = 0; p < group.primitive_exponents.size(); ++p) {
        const double radial = std::exp(-group.primitive_exponents[p] * r2);
        double angular_sum = 0.0;
        const size_t weight0 = p * static_cast<size_t>(n_angular);
        for (int64_t local_a = 0; local_a < n_angular; ++local_a) {
            const int64_t a = a0 + local_a;
            const int lx = static_cast<int>(group.angular_lx[static_cast<size_t>(a)]);
            const int ly = static_cast<int>(group.angular_ly[static_cast<size_t>(a)]);
            const int lz = static_cast<int>(group.angular_lz[static_cast<size_t>(a)]);
            angular_sum += group.fallback_normalized_weights[weight0 + static_cast<size_t>(local_a)]
                         * pow_int_small(x, lx)
                         * pow_int_small(y, ly)
                         * pow_int_small(z, lz);
        }
        value += radial * angular_sum;
    }
    return value;
}

static void eval_shell_group(
    const PreparedShellGroup& group,
    double px,
    double py,
    double pz,
    double* basis_values
) {
    const double x = px - group.center[0];
    const double y = py - group.center[1];
    const double z = pz - group.center[2];
    const double r2 = x * x + y * y + z * z;
    if (!group.shared_radial) {
        basis_values[static_cast<size_t>(group.first_function)] =
            eval_mixed_function_fallback(group, x, y, z, r2);
        return;
    }
    const double radial_sum = eval_shell_radial(group, r2);
    for (int64_t local_function = 0; local_function < group.function_count; ++local_function) {
        const int64_t function_index = group.first_function + local_function;
        basis_values[static_cast<size_t>(function_index)] = radial_sum
            * eval_shell_angular_function(group, local_function, x, y, z);
    }
}

static void eval_basis_values(
    const PreparedBasis& basis,
    double px,
    double py,
    double pz,
    double* basis_values
) {
    for (const PreparedShellGroup& group : basis.shell_groups) {
        eval_shell_group(group, px, py, pz, basis_values);
    }
}

static double eval_mo_value(
    const PreparedBasis& basis,
    const double* coefficients,
    const PreparedMoCutoffPolicy& cutoff_policy,
    double px,
    double py,
    double pz
) {
    double value = 0.0;
    for (size_t group_index = 0; group_index < basis.shell_groups.size(); ++group_index) {
        const PreparedShellGroup& group = basis.shell_groups[group_index];
        const PreparedMoCutoffGroup& cutoff = cutoff_policy.groups[group_index];
        const double x = px - group.center[0];
        const double y = py - group.center[1];
        const double z = pz - group.center[2];
        const double r2 = x * x + y * y + z * z;
        if (!group.shared_radial) {
            value += coefficients[group.first_function]
                   * eval_mixed_function_fallback(group, x, y, z, r2);
            continue;
        }
        if (cutoff_policy.enabled && cutoff.enabled && r2 > cutoff.shell_cutoff_r2) continue;
        const double radial_sum = cutoff_policy.enabled
            ? eval_shell_radial_cutoff(group, cutoff, r2)
            : eval_shell_radial(group, r2);
        double shell_angular_mo = 0.0;
        for (int64_t local_function = 0; local_function < group.function_count; ++local_function) {
            const int64_t function_index = group.first_function + local_function;
            shell_angular_mo += coefficients[function_index]
                              * eval_shell_angular_function(group, local_function, x, y, z);
        }
        value += radial_sum * shell_angular_mo;
    }
    return value;
}

PyObject* gto_mo_values(PyObject*, PyObject* args) {
    PyObject *centers_obj, *po_obj, *pexp_obj, *pcoef_obj, *ao_obj, *af_obj, *lx_obj, *ly_obj, *lz_obj, *coeff_obj, *points_obj;
    double bohr_to_angstrom;
    if (!PyArg_ParseTuple(args, "OOOOOOOOOOOd", &centers_obj, &po_obj, &pexp_obj, &pcoef_obj, &ao_obj, &af_obj, &lx_obj, &ly_obj, &lz_obj, &coeff_obj, &points_obj, &bohr_to_angstrom)) return nullptr;
    PyArrayObject* centers = as_array(centers_obj, NPY_DOUBLE, 2, "centers_bohr"); if (!centers) return nullptr;
    PyArrayObject* po = as_array(po_obj, NPY_INT64, 1, "primitive_offsets"); if (!po) { Py_DECREF(centers); return nullptr; }
    PyArrayObject* pexp = as_array(pexp_obj, NPY_DOUBLE, 1, "primitive_exponents"); if (!pexp) { Py_DECREF(centers); Py_DECREF(po); return nullptr; }
    PyArrayObject* pcoef = as_array(pcoef_obj, NPY_DOUBLE, 1, "primitive_coefficients"); if (!pcoef) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); return nullptr; }
    PyArrayObject* ao = as_array(ao_obj, NPY_INT64, 1, "angular_offsets"); if (!ao) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); return nullptr; }
    PyArrayObject* af = as_array(af_obj, NPY_DOUBLE, 1, "angular_factors"); if (!af) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); return nullptr; }
    PyArrayObject* lx = as_array(lx_obj, NPY_INT64, 1, "angular_lx"); if (!lx) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); return nullptr; }
    PyArrayObject* ly = as_array(ly_obj, NPY_INT64, 1, "angular_ly"); if (!ly) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); return nullptr; }
    PyArrayObject* lz = as_array(lz_obj, NPY_INT64, 1, "angular_lz"); if (!lz) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); return nullptr; }
    PyArrayObject* coeff = as_array(coeff_obj, NPY_DOUBLE, 1, "coefficients"); if (!coeff) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); return nullptr; }
    PyArrayObject* points = as_array(points_obj, NPY_DOUBLE, 2, "points_angstrom"); if (!points) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); return nullptr; }
    int64_t nf = PyArray_DIM(centers, 0); npy_intp m = PyArray_DIM(points, 0);
    if (PyArray_DIM(centers,1) != 3 || PyArray_DIM(points,1) != 3 || PyArray_DIM(coeff,0) != nf || PyArray_DIM(po,0) != nf+1 || PyArray_DIM(ao,0) != nf+1) {
        PyErr_SetString(PyExc_ValueError, "basis and point array dimensions are inconsistent");
        Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(points); return nullptr;
    }
    npy_intp dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(points); return nullptr; }
    const double *cent=cdptr(centers), *exps=cdptr(pexp), *pcoefs=cdptr(pcoef), *afs=cdptr(af), *co=cdptr(coeff), *pts=cdptr(points);
    const int64_t *pos=ci64ptr(po), *aos=ci64ptr(ao), *lxp=ci64ptr(lx), *lyp=ci64ptr(ly), *lzp=ci64ptr(lz);
    PreparedBasis prepared = prepare_basis(nf, cent, pos, exps, pcoefs, aos, afs, lxp, lyp, lzp);
    PreparedMoCutoffPolicy cutoff_policy = build_mo_cutoff_policy(prepared, co);
    double* vals=dptr(out);
    Py_BEGIN_ALLOW_THREADS
    for (npy_intp p = 0; p < m; ++p) {
        double px = pts[3*p] / bohr_to_angstrom;
        double py = pts[3*p+1] / bohr_to_angstrom;
        double pz = pts[3*p+2] / bohr_to_angstrom;
        vals[p] = eval_mo_value(prepared, co, cutoff_policy, px, py, pz);
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(points);
    return reinterpret_cast<PyObject*>(out);
}

PyObject* gto_quadratic_values(PyObject*, PyObject* args) {
    PyObject *centers_obj, *po_obj, *pexp_obj, *pcoef_obj, *ao_obj, *af_obj, *lx_obj, *ly_obj, *lz_obj, *matrix_obj, *points_obj;
    double bohr_to_angstrom;
    if (!PyArg_ParseTuple(args, "OOOOOOOOOOOd", &centers_obj, &po_obj, &pexp_obj, &pcoef_obj, &ao_obj, &af_obj, &lx_obj, &ly_obj, &lz_obj, &matrix_obj, &points_obj, &bohr_to_angstrom)) return nullptr;
    PyArrayObject* centers = as_array(centers_obj, NPY_DOUBLE, 2, "centers_bohr"); if (!centers) return nullptr;
    PyArrayObject* po = as_array(po_obj, NPY_INT64, 1, "primitive_offsets"); if (!po) { Py_DECREF(centers); return nullptr; }
    PyArrayObject* pexp = as_array(pexp_obj, NPY_DOUBLE, 1, "primitive_exponents"); if (!pexp) { Py_DECREF(centers); Py_DECREF(po); return nullptr; }
    PyArrayObject* pcoef = as_array(pcoef_obj, NPY_DOUBLE, 1, "primitive_coefficients"); if (!pcoef) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); return nullptr; }
    PyArrayObject* ao = as_array(ao_obj, NPY_INT64, 1, "angular_offsets"); if (!ao) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); return nullptr; }
    PyArrayObject* af = as_array(af_obj, NPY_DOUBLE, 1, "angular_factors"); if (!af) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); return nullptr; }
    PyArrayObject* lx = as_array(lx_obj, NPY_INT64, 1, "angular_lx"); if (!lx) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); return nullptr; }
    PyArrayObject* ly = as_array(ly_obj, NPY_INT64, 1, "angular_ly"); if (!ly) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); return nullptr; }
    PyArrayObject* lz = as_array(lz_obj, NPY_INT64, 1, "angular_lz"); if (!lz) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); return nullptr; }
    PyArrayObject* matrix = as_array(matrix_obj, NPY_DOUBLE, 2, "matrix"); if (!matrix) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); return nullptr; }
    PyArrayObject* points = as_array(points_obj, NPY_DOUBLE, 2, "points_angstrom"); if (!points) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); return nullptr; }
    int64_t nf = PyArray_DIM(centers, 0); npy_intp m = PyArray_DIM(points, 0);
    if (PyArray_DIM(centers,1) != 3 || PyArray_DIM(points,1) != 3 || PyArray_DIM(matrix,0) != nf || PyArray_DIM(matrix,1) != nf || PyArray_DIM(po,0) != nf+1 || PyArray_DIM(ao,0) != nf+1) {
        PyErr_SetString(PyExc_ValueError, "basis/matrix and point array dimensions are inconsistent");
        Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(points); return nullptr;
    }
    npy_intp dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(points); return nullptr; }
    const double *cent=cdptr(centers), *exps=cdptr(pexp), *pcoefs=cdptr(pcoef), *afs=cdptr(af), *mat=cdptr(matrix), *pts=cdptr(points);
    const int64_t *pos=ci64ptr(po), *aos=ci64ptr(ao), *lxp=ci64ptr(lx), *lyp=ci64ptr(ly), *lzp=ci64ptr(lz);
    PreparedBasis prepared = prepare_basis(nf, cent, pos, exps, pcoefs, aos, afs, lxp, lyp, lzp);
    double* vals=dptr(out);
    std::vector<double> phi(static_cast<size_t>(nf));
    Py_BEGIN_ALLOW_THREADS
    for (npy_intp p = 0; p < m; ++p) {
        double px = pts[3*p] / bohr_to_angstrom;
        double py = pts[3*p+1] / bohr_to_angstrom;
        double pz = pts[3*p+2] / bohr_to_angstrom;
        eval_basis_values(prepared, px, py, pz, phi.data());
        double value = 0.0;
        for (int64_t i = 0; i < nf; ++i) {
            double row = 0.0;
            const double* matrow = mat + i * nf;
            for (int64_t j = 0; j < nf; ++j) row += matrow[j] * phi[static_cast<size_t>(j)];
            value += phi[static_cast<size_t>(i)] * row;
        }
        vals[p] = value;
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(points);
    return reinterpret_cast<PyObject*>(out);
}



PyObject* gto_mo_values_grid(PyObject*, PyObject* args) {
    PyObject *centers_obj, *po_obj, *pexp_obj, *pcoef_obj, *ao_obj, *af_obj, *lx_obj, *ly_obj, *lz_obj, *coeff_obj, *origin_obj, *axes_obj, *dims_obj;
    double bohr_to_angstrom;
    if (!PyArg_ParseTuple(args, "OOOOOOOOOOOOOd", &centers_obj, &po_obj, &pexp_obj, &pcoef_obj, &ao_obj, &af_obj, &lx_obj, &ly_obj, &lz_obj, &coeff_obj, &origin_obj, &axes_obj, &dims_obj, &bohr_to_angstrom)) return nullptr;
    PyArrayObject* centers = as_array(centers_obj, NPY_DOUBLE, 2, "centers_bohr"); if (!centers) return nullptr;
    PyArrayObject* po = as_array(po_obj, NPY_INT64, 1, "primitive_offsets"); if (!po) { Py_DECREF(centers); return nullptr; }
    PyArrayObject* pexp = as_array(pexp_obj, NPY_DOUBLE, 1, "primitive_exponents"); if (!pexp) { Py_DECREF(centers); Py_DECREF(po); return nullptr; }
    PyArrayObject* pcoef = as_array(pcoef_obj, NPY_DOUBLE, 1, "primitive_coefficients"); if (!pcoef) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); return nullptr; }
    PyArrayObject* ao = as_array(ao_obj, NPY_INT64, 1, "angular_offsets"); if (!ao) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); return nullptr; }
    PyArrayObject* af = as_array(af_obj, NPY_DOUBLE, 1, "angular_factors"); if (!af) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); return nullptr; }
    PyArrayObject* lx = as_array(lx_obj, NPY_INT64, 1, "angular_lx"); if (!lx) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); return nullptr; }
    PyArrayObject* ly = as_array(ly_obj, NPY_INT64, 1, "angular_ly"); if (!ly) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); return nullptr; }
    PyArrayObject* lz = as_array(lz_obj, NPY_INT64, 1, "angular_lz"); if (!lz) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); return nullptr; }
    PyArrayObject* coeff = as_array(coeff_obj, NPY_DOUBLE, 1, "coefficients"); if (!coeff) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); return nullptr; }
    PyArrayObject* origin = as_array(origin_obj, NPY_DOUBLE, 1, "origin"); if (!origin) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); return nullptr; }
    PyArrayObject* axes = as_array(axes_obj, NPY_DOUBLE, 2, "axes"); if (!axes) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); return nullptr; }
    PyArrayObject* dims_arr = as_array(dims_obj, NPY_INT64, 1, "dimensions"); if (!dims_arr) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); Py_DECREF(axes); return nullptr; }
    int64_t nf = PyArray_DIM(centers, 0);
    if (PyArray_DIM(centers,1) != 3 || PyArray_DIM(coeff,0) != nf || PyArray_DIM(po,0) != nf+1 || PyArray_DIM(ao,0) != nf+1 || PyArray_DIM(origin,0) != 3 || PyArray_DIM(axes,0) != 3 || PyArray_DIM(axes,1) != 3 || PyArray_DIM(dims_arr,0) != 3) {
        PyErr_SetString(PyExc_ValueError, "basis and regular grid dimensions are inconsistent");
        Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr;
    }
    const int64_t* dims_ptr = ci64ptr(dims_arr);
    int64_t nx=dims_ptr[0], ny=dims_ptr[1], nz=dims_ptr[2];
    if (nx <= 0 || ny <= 0 || nz <= 0) { PyErr_SetString(PyExc_ValueError, "grid dimensions must be positive"); Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    long double voxels_ld = static_cast<long double>(nx) * static_cast<long double>(ny) * static_cast<long double>(nz);
    if (voxels_ld > static_cast<long double>(std::numeric_limits<npy_intp>::max())) { PyErr_SetString(PyExc_OverflowError, "grid dimensions are too large"); Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    npy_intp m = static_cast<npy_intp>(voxels_ld);
    npy_intp out_dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, out_dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    const double *cent=cdptr(centers), *exps=cdptr(pexp), *pcoefs=cdptr(pcoef), *afs=cdptr(af), *co=cdptr(coeff), *o=cdptr(origin), *a=cdptr(axes);
    const int64_t *pos=ci64ptr(po), *aos=ci64ptr(ao), *lxp=ci64ptr(lx), *lyp=ci64ptr(ly), *lzp=ci64ptr(lz);
    PreparedBasis prepared = prepare_basis(nf, cent, pos, exps, pcoefs, aos, afs, lxp, lyp, lzp);
    PreparedMoCutoffPolicy cutoff_policy = build_mo_cutoff_policy(prepared, co);
    double* vals=dptr(out);
    const int thread_count = gto_thread_count();
#ifndef MOLEVIA_USE_OPENMP
    (void)thread_count;
#endif
    Py_BEGIN_ALLOW_THREADS
#ifdef MOLEVIA_USE_OPENMP
#pragma omp parallel for schedule(static) num_threads(thread_count)
#endif
    for (npy_intp p=0; p<m; ++p) {
        const int64_t iz = static_cast<int64_t>(p % nz);
        const npy_intp plane_index = p / nz;
        const int64_t iy = static_cast<int64_t>(plane_index % ny);
        const int64_t ix = static_cast<int64_t>(plane_index / ny);
        double px = (o[0] + static_cast<double>(ix)*a[0] + static_cast<double>(iy)*a[3] + static_cast<double>(iz)*a[6]) / bohr_to_angstrom;
        double py = (o[1] + static_cast<double>(ix)*a[1] + static_cast<double>(iy)*a[4] + static_cast<double>(iz)*a[7]) / bohr_to_angstrom;
        double pz = (o[2] + static_cast<double>(ix)*a[2] + static_cast<double>(iy)*a[5] + static_cast<double>(iz)*a[8]) / bohr_to_angstrom;
        vals[p] = eval_mo_value(prepared, co, cutoff_policy, px, py, pz);
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr);
    return reinterpret_cast<PyObject*>(out);
}

PyObject* gto_quadratic_values_grid(PyObject*, PyObject* args) {
    PyObject *centers_obj, *po_obj, *pexp_obj, *pcoef_obj, *ao_obj, *af_obj, *lx_obj, *ly_obj, *lz_obj, *matrix_obj, *origin_obj, *axes_obj, *dims_obj;
    double bohr_to_angstrom;
    if (!PyArg_ParseTuple(args, "OOOOOOOOOOOOOd", &centers_obj, &po_obj, &pexp_obj, &pcoef_obj, &ao_obj, &af_obj, &lx_obj, &ly_obj, &lz_obj, &matrix_obj, &origin_obj, &axes_obj, &dims_obj, &bohr_to_angstrom)) return nullptr;
    PyArrayObject* centers = as_array(centers_obj, NPY_DOUBLE, 2, "centers_bohr"); if (!centers) return nullptr;
    PyArrayObject* po = as_array(po_obj, NPY_INT64, 1, "primitive_offsets"); if (!po) { Py_DECREF(centers); return nullptr; }
    PyArrayObject* pexp = as_array(pexp_obj, NPY_DOUBLE, 1, "primitive_exponents"); if (!pexp) { Py_DECREF(centers); Py_DECREF(po); return nullptr; }
    PyArrayObject* pcoef = as_array(pcoef_obj, NPY_DOUBLE, 1, "primitive_coefficients"); if (!pcoef) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); return nullptr; }
    PyArrayObject* ao = as_array(ao_obj, NPY_INT64, 1, "angular_offsets"); if (!ao) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); return nullptr; }
    PyArrayObject* af = as_array(af_obj, NPY_DOUBLE, 1, "angular_factors"); if (!af) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); return nullptr; }
    PyArrayObject* lx = as_array(lx_obj, NPY_INT64, 1, "angular_lx"); if (!lx) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); return nullptr; }
    PyArrayObject* ly = as_array(ly_obj, NPY_INT64, 1, "angular_ly"); if (!ly) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); return nullptr; }
    PyArrayObject* lz = as_array(lz_obj, NPY_INT64, 1, "angular_lz"); if (!lz) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); return nullptr; }
    PyArrayObject* matrix = as_array(matrix_obj, NPY_DOUBLE, 2, "matrix"); if (!matrix) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); return nullptr; }
    PyArrayObject* origin = as_array(origin_obj, NPY_DOUBLE, 1, "origin"); if (!origin) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); return nullptr; }
    PyArrayObject* axes = as_array(axes_obj, NPY_DOUBLE, 2, "axes"); if (!axes) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); return nullptr; }
    PyArrayObject* dims_arr = as_array(dims_obj, NPY_INT64, 1, "dimensions"); if (!dims_arr) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); Py_DECREF(axes); return nullptr; }
    int64_t nf = PyArray_DIM(centers, 0);
    if (PyArray_DIM(centers,1) != 3 || PyArray_DIM(matrix,0) != nf || PyArray_DIM(matrix,1) != nf || PyArray_DIM(po,0) != nf+1 || PyArray_DIM(ao,0) != nf+1 || PyArray_DIM(origin,0) != 3 || PyArray_DIM(axes,0) != 3 || PyArray_DIM(axes,1) != 3 || PyArray_DIM(dims_arr,0) != 3) {
        PyErr_SetString(PyExc_ValueError, "basis/matrix and regular grid dimensions are inconsistent");
        Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr;
    }
    const int64_t* dims_ptr = ci64ptr(dims_arr);
    int64_t nx=dims_ptr[0], ny=dims_ptr[1], nz=dims_ptr[2];
    if (nx <= 0 || ny <= 0 || nz <= 0) { PyErr_SetString(PyExc_ValueError, "grid dimensions must be positive"); Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    long double voxels_ld = static_cast<long double>(nx) * static_cast<long double>(ny) * static_cast<long double>(nz);
    if (voxels_ld > static_cast<long double>(std::numeric_limits<npy_intp>::max())) { PyErr_SetString(PyExc_OverflowError, "grid dimensions are too large"); Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    npy_intp m = static_cast<npy_intp>(voxels_ld);
    npy_intp out_dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, out_dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    const double *cent=cdptr(centers), *exps=cdptr(pexp), *pcoefs=cdptr(pcoef), *afs=cdptr(af), *mat=cdptr(matrix), *o=cdptr(origin), *a=cdptr(axes);
    const int64_t *pos=ci64ptr(po), *aos=ci64ptr(ao), *lxp=ci64ptr(lx), *lyp=ci64ptr(ly), *lzp=ci64ptr(lz);
    PreparedBasis prepared = prepare_basis(nf, cent, pos, exps, pcoefs, aos, afs, lxp, lyp, lzp);
    double* vals=dptr(out);
    const int thread_count = gto_thread_count();
    std::vector<double> phi_workspaces(static_cast<size_t>(thread_count) * static_cast<size_t>(nf));
    Py_BEGIN_ALLOW_THREADS
#ifdef MOLEVIA_USE_OPENMP
#pragma omp parallel for schedule(static) num_threads(thread_count)
#endif
    for (npy_intp p=0; p<m; ++p) {
#ifdef MOLEVIA_USE_OPENMP
        const int thread_index = omp_get_thread_num();
#else
        const int thread_index = 0;
#endif
        double* phi = phi_workspaces.data() + static_cast<size_t>(thread_index) * static_cast<size_t>(nf);
        const int64_t iz = static_cast<int64_t>(p % nz);
        const npy_intp plane_index = p / nz;
        const int64_t iy = static_cast<int64_t>(plane_index % ny);
        const int64_t ix = static_cast<int64_t>(plane_index / ny);
        double px = (o[0] + static_cast<double>(ix)*a[0] + static_cast<double>(iy)*a[3] + static_cast<double>(iz)*a[6]) / bohr_to_angstrom;
        double py = (o[1] + static_cast<double>(ix)*a[1] + static_cast<double>(iy)*a[4] + static_cast<double>(iz)*a[7]) / bohr_to_angstrom;
        double pz = (o[2] + static_cast<double>(ix)*a[2] + static_cast<double>(iy)*a[5] + static_cast<double>(iz)*a[8]) / bohr_to_angstrom;
        eval_basis_values(prepared, px, py, pz, phi);
        double value = 0.0;
        for (int64_t i=0; i<nf; ++i) {
            double row = 0.0;
            const double* matrow = mat + i * nf;
            for (int64_t j=0; j<nf; ++j) row += matrow[j] * phi[static_cast<size_t>(j)];
            value += phi[static_cast<size_t>(i)] * row;
        }
        vals[p] = value;
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(matrix); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr);
    return reinterpret_cast<PyObject*>(out);
}


PyObject* gto_occupied_density_grid(PyObject*, PyObject* args) {
    PyObject *centers_obj, *po_obj, *pexp_obj, *pcoef_obj, *ao_obj, *af_obj, *lx_obj, *ly_obj, *lz_obj, *coeff_obj, *weights_obj, *origin_obj, *axes_obj, *dims_obj;
    double bohr_to_angstrom;
    if (!PyArg_ParseTuple(args, "OOOOOOOOOOOOOOd", &centers_obj, &po_obj, &pexp_obj, &pcoef_obj, &ao_obj, &af_obj, &lx_obj, &ly_obj, &lz_obj, &coeff_obj, &weights_obj, &origin_obj, &axes_obj, &dims_obj, &bohr_to_angstrom)) return nullptr;
    PyArrayObject* centers = as_array(centers_obj, NPY_DOUBLE, 2, "centers_bohr"); if (!centers) return nullptr;
    PyArrayObject* po = as_array(po_obj, NPY_INT64, 1, "primitive_offsets"); if (!po) { Py_DECREF(centers); return nullptr; }
    PyArrayObject* pexp = as_array(pexp_obj, NPY_DOUBLE, 1, "primitive_exponents"); if (!pexp) { Py_DECREF(centers); Py_DECREF(po); return nullptr; }
    PyArrayObject* pcoef = as_array(pcoef_obj, NPY_DOUBLE, 1, "primitive_coefficients"); if (!pcoef) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); return nullptr; }
    PyArrayObject* ao = as_array(ao_obj, NPY_INT64, 1, "angular_offsets"); if (!ao) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); return nullptr; }
    PyArrayObject* af = as_array(af_obj, NPY_DOUBLE, 1, "angular_factors"); if (!af) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); return nullptr; }
    PyArrayObject* lx = as_array(lx_obj, NPY_INT64, 1, "angular_lx"); if (!lx) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); return nullptr; }
    PyArrayObject* ly = as_array(ly_obj, NPY_INT64, 1, "angular_ly"); if (!ly) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); return nullptr; }
    PyArrayObject* lz = as_array(lz_obj, NPY_INT64, 1, "angular_lz"); if (!lz) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); return nullptr; }
    PyArrayObject* coeff = as_array(coeff_obj, NPY_DOUBLE, 2, "coefficients"); if (!coeff) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); return nullptr; }
    PyArrayObject* weights = as_array(weights_obj, NPY_DOUBLE, 1, "weights"); if (!weights) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); return nullptr; }
    PyArrayObject* origin = as_array(origin_obj, NPY_DOUBLE, 1, "origin"); if (!origin) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); return nullptr; }
    PyArrayObject* axes = as_array(axes_obj, NPY_DOUBLE, 2, "axes"); if (!axes) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); return nullptr; }
    PyArrayObject* dims_arr = as_array(dims_obj, NPY_INT64, 1, "dimensions"); if (!dims_arr) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); Py_DECREF(axes); return nullptr; }
    int64_t nf = PyArray_DIM(centers, 0); int64_t nocc = PyArray_DIM(coeff, 0);
    if (PyArray_DIM(centers,1) != 3 || PyArray_DIM(coeff,1) != nf || PyArray_DIM(weights,0) != nocc || PyArray_DIM(po,0) != nf+1 || PyArray_DIM(ao,0) != nf+1 || PyArray_DIM(origin,0) != 3 || PyArray_DIM(axes,0) != 3 || PyArray_DIM(axes,1) != 3 || PyArray_DIM(dims_arr,0) != 3) {
        PyErr_SetString(PyExc_ValueError, "basis/occupied-orbital and regular grid dimensions are inconsistent");
        Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr;
    }
    const int64_t* dims_ptr = ci64ptr(dims_arr); int64_t nx=dims_ptr[0], ny=dims_ptr[1], nz=dims_ptr[2];
    if (nx <= 0 || ny <= 0 || nz <= 0) { PyErr_SetString(PyExc_ValueError, "grid dimensions must be positive"); Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    long double voxels_ld = static_cast<long double>(nx) * static_cast<long double>(ny) * static_cast<long double>(nz);
    if (voxels_ld > static_cast<long double>(std::numeric_limits<npy_intp>::max())) { PyErr_SetString(PyExc_OverflowError, "grid dimensions are too large"); Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    npy_intp m = static_cast<npy_intp>(voxels_ld); npy_intp out_dims[1] = {m};
    PyArrayObject* out = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, out_dims, NPY_DOUBLE));
    if (!out) { Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr); return nullptr; }
    const double *cent=cdptr(centers), *exps=cdptr(pexp), *pcoefs=cdptr(pcoef), *afs=cdptr(af), *co=cdptr(coeff), *occ=cdptr(weights), *o=cdptr(origin), *a=cdptr(axes);
    const int64_t *pos=ci64ptr(po), *aos=ci64ptr(ao), *lxp=ci64ptr(lx), *lyp=ci64ptr(ly), *lzp=ci64ptr(lz);
    PreparedBasis prepared = prepare_basis(nf, cent, pos, exps, pcoefs, aos, afs, lxp, lyp, lzp);
    double* vals=dptr(out); const int thread_count = gto_thread_count();
    std::vector<double> phi_workspaces(static_cast<size_t>(thread_count) * static_cast<size_t>(nf));
    Py_BEGIN_ALLOW_THREADS
#ifdef MOLEVIA_USE_OPENMP
#pragma omp parallel for schedule(static) num_threads(thread_count)
#endif
    for (npy_intp p=0; p<m; ++p) {
#ifdef MOLEVIA_USE_OPENMP
        const int thread_index = omp_get_thread_num();
#else
        const int thread_index = 0;
#endif
        double* phi = phi_workspaces.data() + static_cast<size_t>(thread_index) * static_cast<size_t>(nf);
        const int64_t iz = static_cast<int64_t>(p % nz); const npy_intp plane_index = p / nz;
        const int64_t iy = static_cast<int64_t>(plane_index % ny); const int64_t ix = static_cast<int64_t>(plane_index / ny);
        double px = (o[0] + static_cast<double>(ix)*a[0] + static_cast<double>(iy)*a[3] + static_cast<double>(iz)*a[6]) / bohr_to_angstrom;
        double py = (o[1] + static_cast<double>(ix)*a[1] + static_cast<double>(iy)*a[4] + static_cast<double>(iz)*a[7]) / bohr_to_angstrom;
        double pz = (o[2] + static_cast<double>(ix)*a[2] + static_cast<double>(iy)*a[5] + static_cast<double>(iz)*a[8]) / bohr_to_angstrom;
        eval_basis_values(prepared, px, py, pz, phi);
        double value = 0.0;
        for (int64_t orbital=0; orbital<nocc; ++orbital) {
            const double* orbital_coefficients = co + orbital * nf;
            double psi = 0.0;
            for (int64_t function=0; function<nf; ++function) psi += orbital_coefficients[function] * phi[static_cast<size_t>(function)];
            value += occ[orbital] * psi * psi;
        }
        vals[p] = value;
    }
    Py_END_ALLOW_THREADS
    Py_DECREF(centers); Py_DECREF(po); Py_DECREF(pexp); Py_DECREF(pcoef); Py_DECREF(ao); Py_DECREF(af); Py_DECREF(lx); Py_DECREF(ly); Py_DECREF(lz); Py_DECREF(coeff); Py_DECREF(weights); Py_DECREF(origin); Py_DECREF(axes); Py_DECREF(dims_arr);
    return reinterpret_cast<PyObject*>(out);
}

}  // namespace molevia_native
