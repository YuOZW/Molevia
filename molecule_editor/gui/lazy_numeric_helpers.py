from __future__ import annotations

"""Lazy proxies for numeric edit helpers used by MainWindow."""


def distance(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import distance as _impl
    return _impl(*args, **kwargs)


def angle_deg(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import angle_deg as _impl
    return _impl(*args, **kwargs)


def dihedral_deg(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import dihedral_deg as _impl
    return _impl(*args, **kwargs)


def set_distance_ex(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import set_distance_ex as _impl
    return _impl(*args, **kwargs)


def set_distance(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import set_distance as _impl
    return _impl(*args, **kwargs)


def set_angle_ex(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import set_angle_ex as _impl
    return _impl(*args, **kwargs)


def set_angle(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import set_angle as _impl
    return _impl(*args, **kwargs)


def set_dihedral_ex(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import set_dihedral_ex as _impl
    return _impl(*args, **kwargs)


def set_dihedral(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.measurements import set_dihedral as _impl
    return _impl(*args, **kwargs)


def component_containing_selection(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.structure_editing import component_containing_selection as _impl
    return _impl(*args, **kwargs)


def rotate_atom_indices(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.structure_editing import rotate_atoms as _impl
    return _impl(*args, **kwargs)


def rotate_bond_axis_side(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.structure_editing import rotate_bond_axis_side as _impl
    return _impl(*args, **kwargs)


def translate_atom_indices(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.structure_editing import translate_atoms as _impl
    return _impl(*args, **kwargs)


def valid_atom_indices(*args, **kwargs):  # noqa: ANN001
    from molecule_editor.core.structure_editing import valid_atom_indices as _impl
    return _impl(*args, **kwargs)
