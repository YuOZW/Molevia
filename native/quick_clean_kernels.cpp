#include "native_common.hpp"

namespace molevia_native {

static bool best_fit_plane_from_ring(
    const double* xp,
    const int64_t* ring_indices,
    int64_t n_ring,
    int64_t n_atoms,
    double center[3],
    double normal[3]
) {
    if (n_ring < 3) return false;
    center[0] = center[1] = center[2] = 0.0;
    int64_t valid = 0;
    for (int64_t t = 0; t < n_ring; ++t) {
        int64_t idx = ring_indices[t];
        if (idx < 0 || idx >= n_atoms) continue;
        center[0] += xp[3 * idx + 0];
        center[1] += xp[3 * idx + 1];
        center[2] += xp[3 * idx + 2];
        ++valid;
    }
    if (valid < 3) return false;
    center[0] /= static_cast<double>(valid);
    center[1] /= static_cast<double>(valid);
    center[2] /= static_cast<double>(valid);

    double cov[3][3] = {{0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}, {0.0, 0.0, 0.0}};
    double centered_norm2 = 0.0;
    for (int64_t t = 0; t < n_ring; ++t) {
        int64_t idx = ring_indices[t];
        if (idx < 0 || idx >= n_atoms) continue;
        double x = xp[3 * idx + 0] - center[0];
        double y = xp[3 * idx + 1] - center[1];
        double z = xp[3 * idx + 2] - center[2];
        centered_norm2 += x * x + y * y + z * z;
        cov[0][0] += x * x; cov[0][1] += x * y; cov[0][2] += x * z;
        cov[1][0] += y * x; cov[1][1] += y * y; cov[1][2] += y * z;
        cov[2][0] += z * x; cov[2][1] += z * y; cov[2][2] += z * z;
    }
    if (centered_norm2 < 1.0e-20) return false;

    double a[3][3] = {
        {cov[0][0], cov[0][1], cov[0][2]},
        {cov[1][0], cov[1][1], cov[1][2]},
        {cov[2][0], cov[2][1], cov[2][2]},
    };
    double v[3][3] = {{1.0, 0.0, 0.0}, {0.0, 1.0, 0.0}, {0.0, 0.0, 1.0}};

    for (int iter = 0; iter < 40; ++iter) {
        int p = 0, q = 1;
        double max_off = std::abs(a[0][1]);
        if (std::abs(a[0][2]) > max_off) { p = 0; q = 2; max_off = std::abs(a[0][2]); }
        if (std::abs(a[1][2]) > max_off) { p = 1; q = 2; max_off = std::abs(a[1][2]); }
        if (max_off < 1.0e-14) break;

        double app = a[p][p];
        double aqq = a[q][q];
        double apq = a[p][q];
        double tau = (aqq - app) / (2.0 * apq);
        double t = (tau >= 0.0 ? 1.0 : -1.0) / (std::abs(tau) + std::sqrt(1.0 + tau * tau));
        double c = 1.0 / std::sqrt(1.0 + t * t);
        double s = t * c;

        a[p][p] = app - t * apq;
        a[q][q] = aqq + t * apq;
        a[p][q] = a[q][p] = 0.0;
        for (int k = 0; k < 3; ++k) {
            if (k == p || k == q) continue;
            double akp = a[k][p];
            double akq = a[k][q];
            a[k][p] = a[p][k] = c * akp - s * akq;
            a[k][q] = a[q][k] = s * akp + c * akq;
        }
        for (int k = 0; k < 3; ++k) {
            double vkp = v[k][p];
            double vkq = v[k][q];
            v[k][p] = c * vkp - s * vkq;
            v[k][q] = s * vkp + c * vkq;
        }
    }

    int min_idx = 0;
    if (a[1][1] < a[min_idx][min_idx]) min_idx = 1;
    if (a[2][2] < a[min_idx][min_idx]) min_idx = 2;
    normal[0] = v[0][min_idx];
    normal[1] = v[1][min_idx];
    normal[2] = v[2][min_idx];
    double norm = std::sqrt(normal[0] * normal[0] + normal[1] * normal[1] + normal[2] * normal[2]);
    if (norm < 1.0e-12) return false;
    normal[0] /= norm;
    normal[1] /= norm;
    normal[2] /= norm;
    return true;
}

PyObject* quick_clean_energy_gradient(PyObject*, PyObject* args) {
    PyObject *x_obj=nullptr, *start_obj=nullptr, *bonds_obj=nullptr, *angles_obj=nullptr, *vdw_obj=nullptr, *bonded_obj=nullptr, *one3_obj=nullptr, *fixed_obj=nullptr;
    PyObject *ring_offsets_obj=nullptr, *ring_indices_obj=nullptr, *planar_offsets_obj=nullptr, *planar_indices_obj=nullptr;
    double k_bond=9.0, k_angle=0.18, k_nonbond=1.8, k_anchor=0.010, k_planarity=4.0, nonbond_cutoff=2.0;
    if (!PyArg_ParseTuple(args, "OOOOOOOOOOOOdddddd", &x_obj, &start_obj, &bonds_obj, &angles_obj, &vdw_obj, &bonded_obj, &one3_obj, &fixed_obj, &ring_offsets_obj, &ring_indices_obj, &planar_offsets_obj, &planar_indices_obj, &k_bond, &k_angle, &k_nonbond, &k_anchor, &k_planarity, &nonbond_cutoff)) return nullptr;
    PyArrayObject* x = as_array(x_obj, NPY_DOUBLE, 1, "x"); if (!x) return nullptr;
    PyArrayObject* start = as_array(start_obj, NPY_DOUBLE, 2, "start"); if (!start) { Py_DECREF(x); return nullptr; }
    PyArrayObject* bonds = as_array(bonds_obj, NPY_DOUBLE, 2, "bonds"); if (!bonds) { Py_DECREF(x); Py_DECREF(start); return nullptr; }
    PyArrayObject* angles = as_array(angles_obj, NPY_DOUBLE, 2, "angle_terms"); if (!angles) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); return nullptr; }
    PyArrayObject* vdw = as_array(vdw_obj, NPY_DOUBLE, 1, "vdw"); if (!vdw) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); return nullptr; }
    PyArrayObject* bonded = as_array(bonded_obj, NPY_INT64, 2, "bonded_pairs"); if (!bonded) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); return nullptr; }
    PyArrayObject* one3 = as_array(one3_obj, NPY_INT64, 2, "one_three_pairs"); if (!one3) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); return nullptr; }
    PyArrayObject* fixed = as_array(fixed_obj, NPY_INT64, 1, "fixed_indices"); if (!fixed) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); return nullptr; }
    PyArrayObject* ring_offsets = as_array(ring_offsets_obj, NPY_INT64, 1, "planarity_ring_offsets"); if (!ring_offsets) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); return nullptr; }
    PyArrayObject* ring_indices = as_array(ring_indices_obj, NPY_INT64, 1, "planarity_ring_indices"); if (!ring_indices) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); Py_DECREF(ring_offsets); return nullptr; }
    PyArrayObject* planar_offsets = as_array(planar_offsets_obj, NPY_INT64, 1, "planarity_planar_offsets"); if (!planar_offsets) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); Py_DECREF(ring_offsets); Py_DECREF(ring_indices); return nullptr; }
    PyArrayObject* planar_indices = as_array(planar_indices_obj, NPY_INT64, 1, "planarity_planar_indices"); if (!planar_indices) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); Py_DECREF(ring_offsets); Py_DECREF(ring_indices); Py_DECREF(planar_offsets); return nullptr; }
    int64_t n = PyArray_DIM(start,0);
    if (PyArray_DIM(start,1)!=3 || PyArray_DIM(x,0)!=3*n || PyArray_DIM(vdw,0)!=n || PyArray_DIM(ring_offsets,0) != PyArray_DIM(planar_offsets,0)) { PyErr_SetString(PyExc_ValueError, "invalid quick cleaner dimensions"); Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); Py_DECREF(ring_offsets); Py_DECREF(ring_indices); Py_DECREF(planar_offsets); Py_DECREF(planar_indices); return nullptr; }
    npy_intp gdims[1] = {3*n};
    PyArrayObject* grad_arr = reinterpret_cast<PyArrayObject*>(PyArray_SimpleNew(1, gdims, NPY_DOUBLE));
    if (!grad_arr) { Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); Py_DECREF(ring_offsets); Py_DECREF(ring_indices); Py_DECREF(planar_offsets); Py_DECREF(planar_indices); return nullptr; }
    const double* xp=cdptr(x); const double* sp=cdptr(start); const double* vb=cdptr(bonds); const double* va=cdptr(angles); const double* rv=cdptr(vdw);
    double* grad=dptr(grad_arr); std::fill(grad, grad+3*n, 0.0);
    double energy=0.0;
    auto fallback_dir = [](int64_t i, int64_t j, double& x, double& y, double& z) {
        x = std::fmod((i + 1) * 0.754877666 + (j + 1) * 0.569840291, 1.0) - 0.5;
        y = std::fmod((i + 1) * 0.438753251 + (j + 1) * 0.951244703, 1.0) - 0.5;
        z = std::fmod((i + 1) * 0.897913321 + (j + 1) * 0.123456789, 1.0) - 0.5;
        double r=std::sqrt(x*x+y*y+z*z); if(r < 1e-12){x=1.0;y=0.0;z=0.0;} else {x/=r;y/=r;z/=r;}
    };
    auto safe_diff = [&](int64_t i, int64_t j, double& dx, double& dy, double& dz, double& r) {
        dx=xp[3*i]-xp[3*j]; dy=xp[3*i+1]-xp[3*j+1]; dz=xp[3*i+2]-xp[3*j+2];
        r=std::sqrt(dx*dx+dy*dy+dz*dz);
        if(r < 1.0e-8){ fallback_dir(i,j,dx,dy,dz); r=1.0e-8; }
    };
    // Bonds: rows i,j,order,r0 as double.
    npy_intp nb=PyArray_DIM(bonds,0), sb=PyArray_DIM(bonds,1);
    for(npy_intp b=0;b<nb;++b){
        int64_t i=(int64_t)vb[b*sb], j=(int64_t)vb[b*sb+1]; double order=vb[b*sb+2], r0=vb[b*sb+3];
        if(i<0||j<0||i>=n||j>=n) continue;
        double dx,dy,dz,r; safe_diff(i,j,dx,dy,dz,r); double ux=dx/r, uy=dy/r, uz=dz/r; double delta=r-r0;
        double effective_order = (std::abs(order-4.0) < 0.1) ? 1.5 : order;
        double order_factor = 1.0 + 0.25 * std::max(0.0, effective_order - 1.0);
        double kk = k_bond * order_factor;
        energy += 0.5*kk*delta*delta; double gx=kk*delta*ux, gy=kk*delta*uy, gz=kk*delta*uz;
        grad[3*i]+=gx; grad[3*i+1]+=gy; grad[3*i+2]+=gz; grad[3*j]-=gx; grad[3*j+1]-=gy; grad[3*j+2]-=gz;
    }
    // Angles: rows i,j,k,theta0.
    npy_intp na=PyArray_DIM(angles,0), sa=PyArray_DIM(angles,1);
    for(npy_intp a=0;a<na;++a){
        int64_t i=(int64_t)va[a*sa], j=(int64_t)va[a*sa+1], k=(int64_t)va[a*sa+2]; double theta0=va[a*sa+3];
        if(i<0||j<0||k<0||i>=n||j>=n||k>=n) continue;
        double ax=xp[3*i]-xp[3*j], ay=xp[3*i+1]-xp[3*j+1], az=xp[3*i+2]-xp[3*j+2];
        double bx=xp[3*k]-xp[3*j], by=xp[3*k+1]-xp[3*j+1], bz=xp[3*k+2]-xp[3*j+2];
        double ra=std::sqrt(ax*ax+ay*ay+az*az), rb=std::sqrt(bx*bx+by*by+bz*bz); if(ra<1e-8||rb<1e-8) continue;
        double ux=ax/ra, uy=ay/ra, uz=az/ra, vx=bx/rb, vy=by/rb, vz=bz/rb;
        double c=std::max(-0.999999, std::min(0.999999, ux*vx+uy*vy+uz*vz)); double theta=std::acos(c); double sin_theta=std::sqrt(std::max(1.0e-12,1.0-c*c)); double delta=theta-theta0;
        energy += 0.5*k_angle*delta*delta; double pref=k_angle*delta;
        double gix=pref*(c*ux-vx)/(ra*sin_theta), giy=pref*(c*uy-vy)/(ra*sin_theta), giz=pref*(c*uz-vz)/(ra*sin_theta);
        double gkx=pref*(c*vx-ux)/(rb*sin_theta), gky=pref*(c*vy-uy)/(rb*sin_theta), gkz=pref*(c*vz-uz)/(rb*sin_theta);
        grad[3*i]+=gix; grad[3*i+1]+=giy; grad[3*i+2]+=giz; grad[3*k]+=gkx; grad[3*k+1]+=gky; grad[3*k+2]+=gkz;
        grad[3*j]-=gix+gkx; grad[3*j+1]-=giy+gky; grad[3*j+2]-=giz+gkz;
    }
    // Aromatic/ring planarity: rows are represented by offset/index arrays.
    // The plane is refit at each evaluation step, matching the Python quick cleaner's
    // approximate gradient model while allowing aromatic structures to stay on the native path.
    const int64_t* rop = ci64ptr(ring_offsets);
    const int64_t* rip = ci64ptr(ring_indices);
    const int64_t* pop = ci64ptr(planar_offsets);
    const int64_t* pip = ci64ptr(planar_indices);
    npy_intp n_groups = std::max<npy_intp>(0, PyArray_DIM(ring_offsets, 0) - 1);
    for (npy_intp g = 0; g < n_groups; ++g) {
        int64_t r0 = rop[g], r1 = rop[g + 1];
        int64_t p0 = pop[g], p1 = pop[g + 1];
        if (r0 < 0 || r1 < r0 || r1 > PyArray_DIM(ring_indices, 0) || p0 < 0 || p1 < p0 || p1 > PyArray_DIM(planar_indices, 0)) continue;
        double center[3] = {0.0, 0.0, 0.0};
        double normal[3] = {0.0, 0.0, 1.0};
        if (!best_fit_plane_from_ring(xp, rip + r0, r1 - r0, n, center, normal)) continue;
        std::set<int64_t> ring_set;
        for (int64_t rr = r0; rr < r1; ++rr) {
            int64_t idx = rip[rr];
            if (idx >= 0 && idx < n) ring_set.insert(idx);
        }
        for (int64_t pp = p0; pp < p1; ++pp) {
            int64_t idx = pip[pp];
            if (idx < 0 || idx >= n) continue;
            double dx = xp[3 * idx + 0] - center[0];
            double dy = xp[3 * idx + 1] - center[1];
            double dz = xp[3 * idx + 2] - center[2];
            double dist = dx * normal[0] + dy * normal[1] + dz * normal[2];
            double local_k = ring_set.count(idx) ? k_planarity : 0.35 * k_planarity;
            energy += 0.5 * local_k * dist * dist;
            grad[3 * idx + 0] += local_k * dist * normal[0];
            grad[3 * idx + 1] += local_k * dist * normal[1];
            grad[3 * idx + 2] += local_k * dist * normal[2];
        }
    }

    std::set<std::pair<int64_t,int64_t>> bonded_set, one3_set;
    const int64_t* bop=ci64ptr(bonded); npy_intp mbo=PyArray_DIM(bonded,0), sbo=PyArray_DIM(bonded,1);
    for(npy_intp r=0;r<mbo;++r){ int64_t i=bop[r*sbo],j=bop[r*sbo+1]; if(i>j)std::swap(i,j); bonded_set.insert({i,j}); }
    const int64_t* oop=ci64ptr(one3); npy_intp moo=PyArray_DIM(one3,0), soo=PyArray_DIM(one3,1);
    for(npy_intp r=0;r<moo;++r){ int64_t i=oop[r*soo],j=oop[r*soo+1]; if(i>j)std::swap(i,j); one3_set.insert({i,j}); }
    for(int64_t i=0;i<n;++i){ for(int64_t j=i+1;j<n;++j){
        if (bonded_set.count({i,j})) continue;
        double dx,dy,dz,r;
        safe_diff(i,j,dx,dy,dz,r);
        if (r > nonbond_cutoff) continue;
        double target=std::min(2.45, 0.72*(rv[i]+rv[j]));
        double local_k=k_nonbond;
        if (one3_set.count({i,j})) { target*=0.82; local_k*=0.35; }
        if (r >= target) continue;
        double ux=dx/r, uy=dy/r, uz=dz/r;
        double delta=r-target;
        energy += 0.5*local_k*delta*delta;
        double gx=local_k*delta*ux, gy=local_k*delta*uy, gz=local_k*delta*uz;
        grad[3*i]+=gx; grad[3*i+1]+=gy; grad[3*i+2]+=gz; grad[3*j]-=gx; grad[3*j+1]-=gy; grad[3*j+2]-=gz;
    }}
    for(int64_t i=0;i<n;++i){ for(int a=0;a<3;++a){ double disp=xp[3*i+a]-sp[3*i+a]; energy += 0.5*k_anchor*disp*disp; grad[3*i+a]+=k_anchor*disp; }}
    const int64_t* fp=ci64ptr(fixed); for(npy_intp q=0;q<PyArray_DIM(fixed,0);++q){ int64_t idx=fp[q]; if(idx>=0&&idx<n){ grad[3*idx]=grad[3*idx+1]=grad[3*idx+2]=0.0; }}
    PyObject* ret = Py_BuildValue("dN", energy, reinterpret_cast<PyObject*>(grad_arr));
    Py_DECREF(x); Py_DECREF(start); Py_DECREF(bonds); Py_DECREF(angles); Py_DECREF(vdw); Py_DECREF(bonded); Py_DECREF(one3); Py_DECREF(fixed); Py_DECREF(ring_offsets); Py_DECREF(ring_indices); Py_DECREF(planar_offsets); Py_DECREF(planar_indices);
    return ret;
}

}  // namespace molevia_native
