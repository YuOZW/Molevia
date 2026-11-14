#define MOLEVIA_NATIVE_IMPORT_ARRAY
#include "native_common.hpp"

namespace {

PyMethodDef Methods[] = {
    {"native_info", molevia_native::native_info, METH_NOARGS, "Return native extension diagnostics."},
    {"esp_point_charges", molevia_native::esp_point_charges, METH_VARARGS, "Evaluate point-charge ESP at points."},
    {"esp_point_charges_grid", molevia_native::esp_point_charges_grid, METH_VARARGS, "Evaluate point-charge ESP directly on a regular grid."},
    {"gto_parallel_info", molevia_native::gto_parallel_info, METH_NOARGS, "Return GTO OpenMP/thread diagnostics."},
    {"gto_cutoff_info", molevia_native::gto_cutoff_info, METH_NOARGS, "Return GTO distance-cutoff diagnostics."},
    {"gto_mo_values", molevia_native::gto_mo_values, METH_VARARGS, "Evaluate MO values for a flattened GTO basis."},
    {"gto_quadratic_values", molevia_native::gto_quadratic_values, METH_VARARGS, "Evaluate phi^T M phi values for a flattened GTO basis."},
    {"gto_mo_values_grid", molevia_native::gto_mo_values_grid, METH_VARARGS, "Evaluate MO values directly on a regular grid."},
    {"gto_quadratic_values_grid", molevia_native::gto_quadratic_values_grid, METH_VARARGS, "Evaluate phi^T M phi values directly on a regular grid."},
    {"gto_occupied_density_grid", molevia_native::gto_occupied_density_grid, METH_VARARGS, "Evaluate weighted occupied-MO density directly on a regular grid."},
    {"connected_components", molevia_native::connected_components, METH_VARARGS, "Connected components for integer bond pairs."},
    {"quick_clean_energy_gradient", molevia_native::quick_clean_energy_gradient, METH_VARARGS, "Evaluate quick-cleaning energy and gradient."},
    {"component_indices_from_seeds", molevia_native::component_indices_from_seeds, METH_VARARGS, "Select all indices whose component id is present at seed indices."},
    {"component_indices_for_component_ids", molevia_native::component_indices_for_component_ids, METH_VARARGS, "Select all indices whose component id is in the selected component-id set."},
    {"infer_covalent_display_bonds", molevia_native::infer_covalent_display_bonds, METH_VARARGS, "Infer display covalent bonds from positions, radii, disorder ids, and excluded pairs."},
    {"infer_molecule_bonds", molevia_native::infer_molecule_bonds, METH_VARARGS, "Infer Molecule covalent bonds from positions and covalent radii."},
    {"build_bond_geometry", molevia_native::build_bond_geometry, METH_VARARGS, "Build contiguous bond line points and legacy cells."},
    {"expand_asu_images", molevia_native::expand_asu_images, METH_VARARGS, "Expand ASU fractional positions by symmetry operations and cell ranges."},
    {"short_contacts", molevia_native::short_contacts, METH_VARARGS, "Detect short-contact numeric records."},
    {"hydrogen_bonds", molevia_native::hydrogen_bonds, METH_VARARGS, "Detect hydrogen-bond numeric records."},
    {"halogen_bonds", molevia_native::halogen_bonds, METH_VARARGS, "Detect halogen-bond numeric records."},
    {"grow_component_graph", molevia_native::grow_component_graph, METH_VARARGS, "Grow component selection over atom-pair interaction edges."},
    {nullptr, nullptr, 0, nullptr}
};

PyModuleDef moduledef = {
    PyModuleDef_HEAD_INIT,
    "_molevia_native",
    "Optional C++ acceleration kernels for Molevia.",
    -1,
    Methods
};

}  // namespace

PyMODINIT_FUNC PyInit__molevia_native(void) {
    import_array();
    return PyModule_Create(&moduledef);
}
