from pathlib import Path

from PySide6 import QtWidgets

from molecule_editor.gui.action_registry import MainWindowActionRegistry, MainWindowActionSpec
from molecule_editor.gui.file_loader import StructureFileLoadWorker

ROOT = Path(__file__).resolve().parents[1]


def _app() -> QtWidgets.QApplication:
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


def test_action_registry_installs_action_into_existing_or_new_menu() -> None:
    app = _app()
    window = QtWidgets.QMainWindow()
    try:
        window.menuBar().addMenu("ツール")
        called = []

        registry = MainWindowActionRegistry()
        registry.register(
            MainWindowActionSpec(
                action_id="test.hello",
                text="Hello extension",
                menu_path=("ツール", "拡張"),
                callback=lambda w: called.append(w),
            )
        )

        installed = registry.install(window)
        installed["test.hello"].trigger()

        assert called == [window]
        assert "test.hello" in installed
    finally:
        window.close()
        app.processEvents()


def test_structure_file_load_worker_emits_document_results_synchronously() -> None:
    app = _app()
    worker = StructureFileLoadWorker()
    results = []
    finished = []
    worker.resultReady.connect(results.append)
    worker.finished.connect(lambda: finished.append(True))

    worker.load([str(ROOT / "tests" / "fixtures" / "structures" / "water.xyz")])

    assert finished == [True]
    assert len(results) == 1
    assert results[0].ok is True
    assert len(results[0].molecules) == 1
    app.processEvents()
