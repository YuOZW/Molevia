from __future__ import annotations

import pytest
from PySide6 import QtWidgets

from molecule_editor.core.documents import DocumentKind, annotate_document_kind
from molecule_editor.core.models import Atom, Molecule
from molecule_editor.gui.main_window_constants import FREQUENCY_ROLE, TREE_KIND_ROLE
from tests.qt_test_utils import make_qt_app
from tests.test_tree_summary_lazy_1_1_103 import _DummyWindow, qapp  # noqa: F401

@pytest.fixture(scope="module")
def qt_app():
    yield make_qt_app(require_vtk=True, disable_vtk_render=True)


def _simple_mol(name: str, *, path: str, source_format: str) -> Molecule:
    return Molecule(
        name=name,
        path=path,
        atoms=[Atom("O", 0.0, 0.0, 0.0), Atom("H", 0.0, 0.0, 0.96)],
        source_format=source_format,
    )


def _visible_tool_texts(win) -> list[str]:  # noqa: ANN001
    texts: list[str] = []
    widgets = list(win.tool_area_widget.findChildren(QtWidgets.QToolButton))
    widgets.extend(win.tool_area_widget.findChildren(QtWidgets.QLabel))
    for widget in widgets:
        try:
            text = widget.text() if hasattr(widget, "text") else ""
        except RuntimeError:
            continue
        if text:
            texts.append(str(text))
    return texts


def _workflow_marker(win, key: str):  # noqa: ANN001
    return win.tool_area_widget.findChild(QtWidgets.QWidget, f"toolSection_workflow.{key}")


def test_workflow_identity_headers_are_hidden_but_markers_remain(qt_app) -> None:  # noqa: ANN001
    from molecule_editor.gui.main_window import MainWindow

    win = MainWindow()
    try:
        win._add_molecule(_simple_mol("builder", path="builder.xyz", source_format="xyz"), activate=True)
        qt_app.processEvents()
        builder_marker = _workflow_marker(win, "builder")
        assert builder_marker is not None
        assert builder_marker.isHidden()
        assert builder_marker.property("molevia_tool_section_marker") is True
        assert "Builder tools" not in _visible_tool_texts(win)

        crystal = annotate_document_kind(_simple_mol("crystal", path="crystal.cif", source_format="cif"), DocumentKind.CRYSTAL)
        win._add_molecule(crystal, activate=True)
        qt_app.processEvents()
        crystal_marker = _workflow_marker(win, "crystal_viewer")
        assert crystal_marker is not None
        assert crystal_marker.isHidden()
        assert crystal_marker.property("molevia_tool_section_marker") is True
        assert "Crystal viewer tools" not in _visible_tool_texts(win)

        calc = annotate_document_kind(_simple_mol("calc", path="calc.log", source_format="gaussian_log"), DocumentKind.CALCULATION)
        win._add_molecule(calc, activate=True)
        qt_app.processEvents()
        result_marker = _workflow_marker(win, "result_viewer")
        assert result_marker is not None
        assert result_marker.isHidden()
        assert result_marker.property("molevia_tool_section_marker") is True
        assert "Result viewer tools" not in _visible_tool_texts(win)
    finally:
        win.close()


class _ExplodingLazyList(list):
    molevia_lazy_list = True
    is_resolved = False

    def __bool__(self):  # noqa: ANN204
        raise AssertionError("lazy data must not be resolved during tree build")

    def __iter__(self):  # noqa: ANN204
        raise AssertionError("lazy data must not be iterated during tree build")

    def __len__(self):  # noqa: ANN204
        raise AssertionError("lazy data must not be sized during tree build")


def test_gaussian_frequency_and_td_tree_cleanup_contract(qapp) -> None:  # noqa: ANN001
    window = _DummyWindow()
    frequency_preview = [
        {"index": 1, "frequency": 100.0, "displacements": [(0.1, 0.0, 0.0)]},
        {"index": 2, "frequency": 200.0, "displacements": [(0.0, 0.1, 0.0)]},
        {"index": 3, "frequency": 300.0, "displacements": [(0.0, 0.0, 0.1)]},
    ]
    mol = Molecule(
        name="freq_td",
        path="freq_td.log",
        atoms=[Atom("H", 0.0, 0.0, 0.0)],
        source_format="gaussian_log",
        metadata={
            "job_index": 1,
            "job_type": "振動数計算",
            "tree_kind": "gaussian_job_final",
            "frequencies": _ExplodingLazyList(),
            "frequency_preview_modes": frequency_preview,
            "frequency_preview_limit": 3,
            "frequency_preview_truncated": True,
            "td_states": _ExplodingLazyList(),
        },
    )

    window._add_file_group("freq_td.log", [mol], activate=False)

    job_item = window.tree.topLevelItem(0).child(0)
    labels = [job_item.child(i).text(0) for i in range(job_item.childCount())]
    assert labels.count("TD-DFT励起状態") == 1
    assert not any("残りの振動モード" in label for label in labels)
    assert not any("詳細表示で読み込み" in label for label in labels)
    assert [label for label in labels if label.startswith("Freq.")] == [
        "Freq.1: 100.0000",
        "Freq.2: 200.0000",
        "Freq.3: 300.0000",
    ]

    preview_items = [job_item.child(i) for i in range(job_item.childCount()) if job_item.child(i).data(0, FREQUENCY_ROLE)]
    assert [item.data(0, FREQUENCY_ROLE)["index"] for item in preview_items] == [1, 2, 3]
    assert all(item.data(0, TREE_KIND_ROLE) == "gaussian_frequency_preview" for item in preview_items)


