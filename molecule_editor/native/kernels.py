from __future__ import annotations

"""Native-acceleration kernel registry.

This module is intentionally lightweight.  It lets diagnostics, tests, and
future fallback wrappers reason about available optional C++ kernels without
importing the compiled extension during application startup.
"""

NATIVE_KERNEL_GROUPS: dict[str, tuple[str, ...]] = {
    "esp": (
        "esp_point_charges",
        "esp_point_charges_grid",
    ),
    "gto": (
        "gto_mo_values",
        "gto_quadratic_values",
        "gto_mo_values_grid",
        "gto_quadratic_values_grid",
    ),
    "bond_geometry": (
        "build_bond_geometry",
    ),
    "crystal_graph": (
        "connected_components",
        "component_indices_from_seeds",
        "component_indices_for_component_ids",
        "infer_covalent_display_bonds",
    ),
    "crystal_symmetry": (
        "expand_asu_images",
    ),
    "crystal_contact": (
        "short_contacts",
        "hydrogen_bonds",
        "halogen_bonds",
        "grow_component_graph",
    ),
    "quick_clean": (
        "quick_clean_energy_gradient",
    ),
}

ALL_NATIVE_KERNELS: tuple[str, ...] = tuple(
    kernel for kernels in NATIVE_KERNEL_GROUPS.values() for kernel in kernels
)

__all__ = ["ALL_NATIVE_KERNELS", "NATIVE_KERNEL_GROUPS"]
