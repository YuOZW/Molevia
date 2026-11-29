from __future__ import annotations

"""Lazy dispatcher for structure file readers."""

from pathlib import Path
from typing import Any, Sequence

from molecule_editor.core.document_options import DocumentLoadOptions, coerce_load_options
from molecule_editor.core.bond_order_inference import apply_auto_bond_order_inference_if_needed
from molecule_editor.core.documents import apply_loaded_file_editability_policy
from molecule_editor.core.models import Molecule
from molecule_editor.io.reader_registry import ReaderSpec, reader_spec_for_path
from molecule_editor.utils.lazy_import import import_object
from molecule_editor.core.startup_trace import startup_span


def _call_reader(spec: ReaderSpec, path: str, options: DocumentLoadOptions) -> Any:
    with startup_span("file_dispatcher.import_reader", module=spec.module, function=spec.function):
        fn = import_object(spec.module, spec.function)
    # Most Molevia reader functions accept either path only or path+options.
    try:
        with startup_span("file_dispatcher.reader_call", path=path, module=spec.module, function=spec.function):
            return fn(path, options)
    except TypeError as exc:
        msg = str(exc)
        if "positional" not in msg and "argument" not in msg:
            raise
        with startup_span("file_dispatcher.reader_call_legacy", path=path, module=spec.module, function=spec.function):
            return fn(path)


def read_molecules_for_path(path: str | Path, options: DocumentLoadOptions | None = None) -> list[Molecule]:
    opts = coerce_load_options(options)
    path_text = str(path)
    with startup_span("file_dispatcher.resolve_reader", path=path_text):
        spec = reader_spec_for_path(path_text)
    if spec is None:
        raise ValueError(f"未対応の拡張子です: {Path(path_text).suffix.lower()}")
    result = _call_reader(spec, path_text, opts)
    if result is None:
        mols: list[Molecule] = []
    elif isinstance(result, Molecule):
        mols = [result]
    else:
        mols = list(result)
    if spec.function in {"read_crystal_scene", "read_cif_all"}:
        # The readers establish crystal display connectivity and may also
        # return lazy CIF blocks. Generic multi-record inference would replace
        # reported bonds or eagerly process a placeholder.
        if spec.function == "read_cif_all":
            for mol in mols:
                apply_auto_bond_order_inference_if_needed(mol, mode=opts.auto_bond_order_inference)
        return apply_loaded_file_editability_policy(path_text, mols)
    if len(mols) > 1:
        # Result trajectories and multi-record coordinate files must not retain
        # the first frame's connectivity merely because atom order is stable.
        # Preserve file-provided bond orders (MOL/SDF/MOL2), but derive a fresh
        # distance-based graph for every non-explicit structure.
        from molecule_editor.core.bonds import infer_bonds
        from molecule_editor.core.bond_order_inference import (
            has_explicit_bond_order_information,
            mark_inferred_bond_connectivity,
        )

        for mol in mols:
            # XYZ trajectories retain lazy shared-topology frames until a
            # frame is actually materialized/displayed.  Their compatibility
            # assessment is already coordinate-aware and must not be defeated
            # by eager dispatcher post-processing.
            if getattr(mol, "_shared_topology", None) is not None:
                continue
            if has_explicit_bond_order_information(mol) or mol.metadata.get("bond_connectivity_inferred_per_structure"):
                continue
            infer_bonds(mol)
            mark_inferred_bond_connectivity(mol, source="distance_per_structure")
            mol.metadata["bond_connectivity_inferred_per_structure"] = True
    if Path(path_text).suffix.lower() in {".log", ".out", ".dump", ".lammpstrj"} and not opts.read_intermediate_geometries and len(mols) > 1:
        mols = [mols[-1]]
    with startup_span("file_dispatcher.postprocess", path=path_text, molecule_count=len(mols)):
        from molecule_editor.core.calculation_input_import import attach_calculation_setup_if_available

        for mol in mols:
            attach_calculation_setup_if_available(mol)
            apply_auto_bond_order_inference_if_needed(mol, mode=opts.auto_bond_order_inference)
        return apply_loaded_file_editability_policy(path_text, mols)


# Backward-compatible name for documentation/tests.
read_structure_file_dispatch = read_molecules_for_path
