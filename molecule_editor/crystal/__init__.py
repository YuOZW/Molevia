from __future__ import annotations

"""Lazy public API for crystal features.

Importing ``molecule_editor.crystal`` must be cheap.  Heavy symmetry/packing,
contact, XRD, void, and similarity modules are loaded only when their exported
objects are first requested.
"""

from typing import Any

_EXPORTS: dict[str, tuple[str, str]] = {
    # CIF reader
    "read_cif_crystal": ("molecule_editor.crystal.cif_reader", "read_cif_crystal"),
    "read_cif_crystals": ("molecule_editor.crystal.cif_reader", "read_cif_crystals"),
    "read_cif_block_refs": ("molecule_editor.crystal.cif_reader", "read_cif_block_refs"),
    "CifLazyBlockRef": ("molecule_editor.crystal.cif_reader", "CifLazyBlockRef"),
    # Packing/display
    "CRYSTAL_VIEW_LABELS": ("molecule_editor.crystal.packing", "CRYSTAL_VIEW_LABELS"),
    "apply_crystal_view_to_molecule": ("molecule_editor.crystal.packing", "apply_crystal_view_to_molecule"),
    "apply_crystal_packing_to_molecule": ("molecule_editor.crystal.custom_packing", "apply_crystal_packing_to_molecule"),
    "apply_raw_asu_symmetry_packing_to_molecule": ("molecule_editor.crystal.raw_symmetry", "apply_raw_asu_symmetry_packing_to_molecule"),
    "build_raw_asu_symmetry_packing_molecule": ("molecule_editor.crystal.raw_symmetry", "build_raw_asu_symmetry_packing_molecule"),
    "apply_selected_complete_molecules_to_molecule": ("molecule_editor.crystal.packing", "apply_selected_complete_molecules_to_molecule"),
    "apply_selected_environment_to_molecule": ("molecule_editor.crystal.packing", "apply_selected_environment_to_molecule"),
    "build_display_molecule": ("molecule_editor.crystal.packing", "build_display_molecule"),
    "build_initial_cif_display_molecule": ("molecule_editor.crystal.initial_display", "build_initial_cif_display_molecule"),
    "build_packing_molecule": ("molecule_editor.crystal.custom_packing", "build_packing_molecule"),
    "build_selected_complete_molecules": ("molecule_editor.crystal.packing", "build_selected_complete_molecules"),
    "build_selected_molecular_environment": ("molecule_editor.crystal.packing", "build_selected_molecular_environment"),
    "component_colors": ("molecule_editor.crystal.packing", "component_colors"),
    "extract_atoms_as_molecule": ("molecule_editor.crystal.packing", "extract_atoms_as_molecule"),
    "build_interaction_grown_environment": ("molecule_editor.crystal.packing", "build_interaction_grown_environment"),
    "apply_interaction_grown_environment_to_molecule": ("molecule_editor.crystal.packing", "apply_interaction_grown_environment_to_molecule"),

    # Mercury-like packing workflow
    "CrystalPackingPreset": ("molecule_editor.crystal.packing_workflow", "CrystalPackingPreset"),
    "CrystalPackingState": ("molecule_editor.crystal.packing_workflow", "CrystalPackingState"),
    "CrystalViewAlongAxisPlan": ("molecule_editor.crystal.packing_workflow", "CrystalViewAlongAxisPlan"),
    "CrystalPackingUpdatePlan": ("molecule_editor.crystal.packing_workflow", "CrystalPackingUpdatePlan"),
    "builtin_packing_presets": ("molecule_editor.crystal.packing_workflow", "builtin_packing_presets"),
    "packing_preset_by_id": ("molecule_editor.crystal.packing_workflow", "packing_preset_by_id"),
    "capture_packing_state": ("molecule_editor.crystal.packing_workflow", "capture_packing_state"),
    "restore_packing_state": ("molecule_editor.crystal.packing_workflow", "restore_packing_state"),
    "build_view_along_axis_plan": ("molecule_editor.crystal.packing_workflow", "build_view_along_axis_plan"),
    "store_view_along_axis": ("molecule_editor.crystal.packing_workflow", "store_view_along_axis"),
    "apply_view_along_axis_to_camera": ("molecule_editor.crystal.packing_workflow", "apply_view_along_axis_to_camera"),
    "build_selected_molecule_around_packing": ("molecule_editor.crystal.packing_workflow", "build_selected_molecule_around_packing"),
    "apply_selected_molecule_around_to_molecule": ("molecule_editor.crystal.packing_workflow", "apply_selected_molecule_around_to_molecule"),
    "build_shell_grown_packing": ("molecule_editor.crystal.packing_workflow", "build_shell_grown_packing"),
    "apply_shell_grown_packing_to_molecule": ("molecule_editor.crystal.packing_workflow", "apply_shell_grown_packing_to_molecule"),
    "apply_packing_preset_to_molecule": ("molecule_editor.crystal.packing_workflow", "apply_packing_preset_to_molecule"),
    "apply_or_mark_packing_preset": ("molecule_editor.crystal.packing_workflow", "apply_or_mark_packing_preset"),
    # Interaction analysis
    "analyze_interactions": ("molecule_editor.crystal.analysis", "analyze_interactions"),
    "interaction_summary_text": ("molecule_editor.crystal.analysis", "interaction_summary_text"),
    "interaction_network_text": ("molecule_editor.crystal.analysis", "interaction_network_text"),
    "powder_xrd_text": ("molecule_editor.crystal.analysis", "powder_xrd_text"),
    "make_overlay_molecule": ("molecule_editor.crystal.analysis", "make_overlay_molecule"),
    "detect_custom_contacts": ("molecule_editor.crystal.analysis", "detect_custom_contacts"),
    "graph_set_like_text": ("molecule_editor.crystal.analysis", "graph_set_like_text"),
    # Validation / metadata
    "summarize_adps": ("molecule_editor.crystal.adp", "summarize_adps"),
    "validate_uij": ("molecule_editor.crystal.adp", "validate_uij"),
    "probability_scale": ("molecule_editor.crystal.adp", "probability_scale"),
    "validate_crystal_structure": ("molecule_editor.crystal.cif_validation", "validate_crystal_structure"),
    "CifDiagnostic": ("molecule_editor.crystal.cif_validation", "CifDiagnostic"),
    "CifDiagnosticsReport": ("molecule_editor.crystal.cif_validation", "CifDiagnosticsReport"),
    "RawCifJumpTarget": ("molecule_editor.crystal.cif_validation", "RawCifJumpTarget"),
    "build_cif_diagnostics": ("molecule_editor.crystal.cif_validation", "build_cif_diagnostics"),
    "cif_diagnostics_text": ("molecule_editor.crystal.cif_validation", "cif_diagnostics_text"),
    "raw_cif_jump_targets": ("molecule_editor.crystal.cif_validation", "raw_cif_jump_targets"),
    "DisorderSelectionOptions": ("molecule_editor.crystal.disorder", "DisorderSelectionOptions"),
    "select_records": ("molecule_editor.crystal.disorder", "select_records"),
    "summarize_disorder": ("molecule_editor.crystal.disorder", "summarize_disorder"),
    "DisorderComponentOption": ("molecule_editor.crystal.disorder_adp_ui", "DisorderComponentOption"),
    "DisorderVisibilityPlan": ("molecule_editor.crystal.disorder_adp_ui", "DisorderVisibilityPlan"),
    "build_disorder_component_options": ("molecule_editor.crystal.disorder_adp_ui", "build_disorder_component_options"),
    "build_disorder_visibility_plan": ("molecule_editor.crystal.disorder_adp_ui", "build_disorder_visibility_plan"),
    "disorder_adp_roundtrip_metadata": ("molecule_editor.crystal.disorder_adp_ui", "disorder_adp_roundtrip_metadata"),
    "apply_disorder_adp_roundtrip_metadata": ("molecule_editor.crystal.disorder_adp_ui", "apply_disorder_adp_roundtrip_metadata"),
    "summarize_standardization": ("molecule_editor.crystal.standardize", "summarize_standardization"),
    "ensure_crystal_standardization": ("molecule_editor.crystal.lazy_analysis", "ensure_crystal_standardization"),
    "ensure_cif_diagnostics": ("molecule_editor.crystal.lazy_analysis", "ensure_cif_diagnostics"),
    "ensure_crystal_details": ("molecule_editor.crystal.lazy_analysis", "ensure_crystal_details"),
    # Contacts/motifs
    "ContactFilterOptions": ("molecule_editor.crystal.contact_filters", "ContactFilterOptions"),
    "filter_interactions": ("molecule_editor.crystal.contact_filters", "filter_interactions"),
    "interactions_to_csv": ("molecule_editor.crystal.contact_filters", "interactions_to_csv"),
    "summarize_filtered_interactions": ("molecule_editor.crystal.contact_filters", "summarize_filtered_interactions"),
    "CrystalContactTableRow": ("molecule_editor.crystal.interaction_explorer", "CrystalContactTableRow"),
    "build_crystal_contact_table_rows": ("molecule_editor.crystal.interaction_explorer", "build_crystal_contact_table_rows"),
    "contact_rows_to_highlight_plan": ("molecule_editor.crystal.interaction_explorer", "contact_rows_to_highlight_plan"),
    "contact_table_rows_to_csv": ("molecule_editor.crystal.interaction_explorer", "contact_table_rows_to_csv"),
    "ContactGrowHistory": ("molecule_editor.crystal.motifs", "ContactGrowHistory"),
    "build_contact_grow_history": ("molecule_editor.crystal.motifs", "build_contact_grow_history"),
    "contact_grow_history_text": ("molecule_editor.crystal.motifs", "contact_grow_history_text"),
    "ring_centroid_records": ("molecule_editor.crystal.motifs", "ring_centroid_records"),
    "MotifSearchOptions": ("molecule_editor.crystal.motif_search", "MotifSearchOptions"),
    "CrystalMotifRecord": ("molecule_editor.crystal.motif_search", "CrystalMotifRecord"),
    "find_contact_graph_motifs": ("molecule_editor.crystal.motif_search", "find_contact_graph_motifs"),
    "search_crystal_motifs": ("molecule_editor.crystal.motif_search", "search_crystal_motifs"),
    "motif_search_report": ("molecule_editor.crystal.motif_search", "motif_search_report"),
    "ContactPreset": ("molecule_editor.crystal.contact_presets", "ContactPreset"),
    "ContactGrowPlan": ("molecule_editor.crystal.contact_presets", "ContactGrowPlan"),
    "builtin_contact_presets": ("molecule_editor.crystal.contact_presets", "builtin_contact_presets"),
    "contact_preset_by_id": ("molecule_editor.crystal.contact_presets", "contact_preset_by_id"),
    "apply_contact_preset": ("molecule_editor.crystal.contact_presets", "apply_contact_preset"),
    "build_contact_grow_plan": ("molecule_editor.crystal.contact_presets", "build_contact_grow_plan"),
    "ContactGraph": ("molecule_editor.crystal.contact_graph", "ContactGraph"),
    "CrystalEnvironmentRequest": ("molecule_editor.crystal.environment_service", "CrystalEnvironmentRequest"),
    "CrystalEnvironmentResult": ("molecule_editor.crystal.environment_service", "CrystalEnvironmentResult"),
    "ComponentGrowResult": ("molecule_editor.crystal.environment_service", "ComponentGrowResult"),
    "build_environment_result": ("molecule_editor.crystal.environment_service", "build_environment_result"),
    "build_environment_from_molecule": ("molecule_editor.crystal.environment_service", "build_environment_from_molecule"),
    "grow_components_by_interactions": ("molecule_editor.crystal.environment_service", "grow_components_by_interactions"),
    "build_contact_graph": ("molecule_editor.crystal.contact_graph", "build_contact_graph"),
    "graph_set_like_label": ("molecule_editor.crystal.contact_graph", "graph_set_like_label"),
    # Void / XRD / comparison
    "VoidSurfaceOptions": ("molecule_editor.crystal.void_grid", "VoidSurfaceOptions"),
    "estimate_void_fraction": ("molecule_editor.crystal.void_grid", "estimate_void_fraction"),
    "PowderXrdOptions": ("molecule_editor.crystal.xrd", "PowderXrdOptions"),
    "compute_powder_xrd_pattern": ("molecule_editor.crystal.xrd", "compute_powder_xrd_pattern"),
    "powder_xrd_pattern_csv": ("molecule_editor.crystal.xrd", "powder_xrd_pattern_csv"),
    "powder_xrd_report_text": ("molecule_editor.crystal.xrd", "powder_xrd_report_text"),
    "XrdPeakLabel": ("molecule_editor.crystal.analysis_suite", "XrdPeakLabel"),
    "ReferencePatternOverlay": ("molecule_editor.crystal.analysis_suite", "ReferencePatternOverlay"),
    "VoidAnalysisParameters": ("molecule_editor.crystal.analysis_suite", "VoidAnalysisParameters"),
    "MillerPlaneState": ("molecule_editor.crystal.analysis_suite", "MillerPlaneState"),
    "PolyhedraSelectionOptions": ("molecule_editor.crystal.analysis_suite", "PolyhedraSelectionOptions"),
    "PolyhedraTargetRecord": ("molecule_editor.crystal.analysis_suite", "PolyhedraTargetRecord"),
    "MorphologyOptions": ("molecule_editor.crystal.analysis_suite", "MorphologyOptions"),
    "MorphologyFaceRecord": ("molecule_editor.crystal.analysis_suite", "MorphologyFaceRecord"),
    "xrd_wavelength_presets": ("molecule_editor.crystal.analysis_suite", "xrd_wavelength_presets"),
    "label_xrd_peaks": ("molecule_editor.crystal.analysis_suite", "label_xrd_peaks"),
    "reference_pattern_overlay": ("molecule_editor.crystal.analysis_suite", "reference_pattern_overlay"),
    "build_void_parameter_state": ("molecule_editor.crystal.analysis_suite", "build_void_parameter_state"),
    "miller_plane_state_from_hkl": ("molecule_editor.crystal.analysis_suite", "miller_plane_state_from_hkl"),
    "plan_polyhedra_targets": ("molecule_editor.crystal.analysis_suite", "plan_polyhedra_targets"),
    "build_bfdh_morphology_faces": ("molecule_editor.crystal.analysis_suite", "build_bfdh_morphology_faces"),
    "build_crystal_analysis_suite_summary": ("molecule_editor.crystal.analysis_suite", "build_crystal_analysis_suite_summary"),
    "PackingComparisonResult": ("molecule_editor.crystal.packing_comparison", "PackingComparisonResult"),
    "compare_packing_shells": ("molecule_editor.crystal.packing_comparison", "compare_packing_shells"),
    "packing_comparison_text": ("molecule_editor.crystal.packing_comparison", "packing_comparison_text"),
    "PackingSimilarityOptions": ("molecule_editor.crystal.packing_similarity", "PackingSimilarityOptions"),
    "AdvancedPackingSimilarityResult": ("molecule_editor.crystal.packing_similarity", "PackingSimilarityResult"),
    "PackingShellDescriptor": ("molecule_editor.crystal.packing_similarity", "PackingShellDescriptor"),
    "compare_packing_similarity": ("molecule_editor.crystal.packing_similarity", "compare_packing_similarity"),
    "packing_similarity_report": ("molecule_editor.crystal.packing_similarity", "packing_similarity_report"),
    "contact_signature_difference": ("molecule_editor.crystal.packing_similarity", "contact_signature_difference"),
    "contact_network_jaccard": ("molecule_editor.crystal.packing_similarity", "contact_network_jaccard"),
    "packing_shell_descriptor": ("molecule_editor.crystal.packing_similarity", "packing_shell_descriptor"),
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    try:
        module_name, attr_name = _EXPORTS[name]
    except KeyError as exc:
        raise AttributeError(name) from exc
    from molecule_editor.utils.lazy_import import import_object

    value = import_object(module_name, attr_name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:  # pragma: no cover - shell convenience
    return sorted(set(globals()) | set(__all__))
