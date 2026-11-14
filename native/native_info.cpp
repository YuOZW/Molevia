#include "native_common.hpp"

namespace molevia_native {

PyObject* native_info(PyObject*, PyObject*) {
    PyObject* functions = Py_BuildValue(
        "[ssssssssssssssssss]",
        "esp_point_charges",
        "esp_point_charges_grid",
        "gto_mo_values",
        "gto_quadratic_values",
        "gto_mo_values_grid",
        "gto_quadratic_values_grid",
        "gto_occupied_density_grid",
        "connected_components",
        "component_indices_from_seeds",
        "component_indices_for_component_ids",
        "infer_covalent_display_bonds",
        "infer_molecule_bonds",
        "build_bond_geometry",
        "expand_asu_images",
        "quick_clean_energy_gradient",
        "short_contacts",
        "hydrogen_bonds",
        "halogen_bonds",
        "grow_component_graph"
    );
    if (!functions) return nullptr;
#ifdef _MSC_VER
    const char* compiler = "MSVC";
    long compiler_version = static_cast<long>(_MSC_VER);
#else
    const char* compiler = "GCC/Clang";
    long compiler_version = 0;
#endif
#ifdef NDEBUG
    const char* build_type = "release";
#else
    const char* build_type = "debug";
#endif
    PyObject* info = Py_BuildValue(
        "{s:s,s:s,s:s,s:s,s:l,s:N,s:s,s:s,s:s}",
        "name", "molecule_editor._molevia_native",
        "abi", "numpy-c-api",
        "language", "c++17",
        "compiler", compiler,
        "compiler_version", compiler_version,
        "functions", functions,
        "build_type", build_type,
        "compiled_date", __DATE__,
        "compiled_time", __TIME__
    );
    return info;
}

}  // namespace molevia_native
