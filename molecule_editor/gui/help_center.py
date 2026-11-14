from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.help_topics import (
    docs_root,
    help_categories,
    help_topics_in_navigation_order,
    read_help_topic,
    resolve_help_topic,
    search_help_topics,
    topic_id_for_relative_path,
)
from molecule_editor.gui.app_icon import apply_app_icon

_TOPIC_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 1
_SEARCH_RESULT_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 2


class HelpCenterDialog(QtWidgets.QDialog):
    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("helpCenterDialog")
        self.setWindowTitle("Molevia ヘルプ")
        self.setModal(False)
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.resize(980, 700)
        apply_app_icon(self)
        self._history: list[str] = []
        self._history_index = -1
        self._current_topic_id = ""

        root = QtWidgets.QVBoxLayout(self)
        controls = QtWidgets.QHBoxLayout()
        self.back_button = QtWidgets.QToolButton(self)
        self.back_button.setObjectName("helpBackButton")
        self.back_button.setText("←")
        self.back_button.setToolTip("戻る")
        self.forward_button = QtWidgets.QToolButton(self)
        self.forward_button.setObjectName("helpForwardButton")
        self.forward_button.setText("→")
        self.forward_button.setToolTip("進む")
        self.search_edit = QtWidgets.QLineEdit(self)
        self.search_edit.setObjectName("helpSearchEdit")
        self.search_edit.setPlaceholderText("ヘルプを検索")
        self.search_edit.setClearButtonEnabled(True)
        controls.addWidget(self.back_button)
        controls.addWidget(self.forward_button)
        controls.addSpacing(8)
        controls.addWidget(self.search_edit, 1)
        root.addLayout(controls)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)
        self.topic_tree = QtWidgets.QTreeWidget(splitter)
        self.topic_tree.setObjectName("helpTopicTree")
        self.topic_tree.setHeaderHidden(True)
        self.topic_tree.setMinimumWidth(235)
        self.browser = QtWidgets.QTextBrowser(splitter)
        self.browser.setObjectName("helpContentBrowser")
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        self.browser.setReadOnly(True)
        splitter.addWidget(self.topic_tree)
        splitter.addWidget(self.browser)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([260, 720])
        root.addWidget(splitter, 1)

        self.back_button.clicked.connect(self.go_back)
        self.forward_button.clicked.connect(self.go_forward)
        self.search_edit.textChanged.connect(self._on_search_changed)
        self.topic_tree.currentItemChanged.connect(self._on_tree_current_item_changed)
        self.browser.anchorClicked.connect(self._on_anchor_clicked)
        self._populate_topic_tree()
        self._update_history_buttons()

    def _populate_topic_tree(self) -> None:
        self.topic_tree.blockSignals(True)
        self.topic_tree.clear()
        category_items: dict[str, QtWidgets.QTreeWidgetItem] = {}
        for category in help_categories():
            item = QtWidgets.QTreeWidgetItem([category])
            item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsSelectable)
            self.topic_tree.addTopLevelItem(item)
            category_items[category] = item
        for topic in help_topics_in_navigation_order():
            item = QtWidgets.QTreeWidgetItem([topic.display_title])
            item.setData(0, _TOPIC_ROLE, topic.topic_id)
            category_items[topic.category].addChild(item)
        self.topic_tree.expandAll()
        self.topic_tree.blockSignals(False)

    def _populate_search_results(self, query: str) -> None:
        results = search_help_topics(query)
        self.topic_tree.blockSignals(True)
        self.topic_tree.clear()
        root = QtWidgets.QTreeWidgetItem([f'検索結果: "{query}" ({len(results)})'])
        root.setFlags(root.flags() & ~QtCore.Qt.ItemFlag.ItemIsSelectable)
        self.topic_tree.addTopLevelItem(root)
        for result in results:
            item = QtWidgets.QTreeWidgetItem([f"{result.title}  —  {result.category}"])
            item.setData(0, _TOPIC_ROLE, result.topic_id)
            item.setData(0, _SEARCH_RESULT_ROLE, True)
            if result.excerpt:
                item.setToolTip(0, result.excerpt)
            root.addChild(item)
        root.setExpanded(True)
        self.topic_tree.blockSignals(False)

    def _on_search_changed(self, text: str) -> None:
        query = str(text).strip()
        if not query:
            self._populate_topic_tree()
            self._select_topic_item(self._current_topic_id)
            return
        self._populate_search_results(query)

    def _select_topic_item(self, topic_id: str) -> None:
        if not topic_id:
            return
        iterator = QtWidgets.QTreeWidgetItemIterator(self.topic_tree)
        while iterator.value():
            item = iterator.value()
            if item.data(0, _TOPIC_ROLE) == topic_id:
                self.topic_tree.blockSignals(True)
                self.topic_tree.setCurrentItem(item)
                self.topic_tree.blockSignals(False)
                return
            iterator += 1

    def _on_tree_current_item_changed(self, current, previous) -> None:  # noqa: ANN001
        del previous
        if current is None:
            return
        topic_id = current.data(0, _TOPIC_ROLE)
        if topic_id:
            self.show_topic(str(topic_id))

    def show_topic(self, topic_id: str, *, anchor: str | None = None, add_history: bool = True) -> None:
        topic = resolve_help_topic(topic_id)
        markdown = read_help_topic(topic.topic_id)
        self._current_topic_id = topic.topic_id
        self.browser.document().setBaseUrl(QtCore.QUrl.fromLocalFile(str((docs_root() / topic.relative_path).parent) + "/"))
        self.browser.setMarkdown(markdown)
        self.setWindowTitle(f"{topic.display_title} — Molevia ヘルプ")
        self._select_topic_item(topic.topic_id)
        if anchor:
            QtCore.QTimer.singleShot(0, lambda value=str(anchor): self.browser.scrollToAnchor(value))
        else:
            self.browser.moveCursor(QtGui.QTextCursor.MoveOperation.Start)
        if add_history:
            if self._history_index >= 0 and self._history[self._history_index] == topic.topic_id:
                self._update_history_buttons()
                return
            del self._history[self._history_index + 1 :]
            self._history.append(topic.topic_id)
            self._history_index = len(self._history) - 1
        self._update_history_buttons()

    def go_back(self) -> None:
        if self._history_index <= 0:
            return
        self._history_index -= 1
        self.show_topic(self._history[self._history_index], add_history=False)

    def go_forward(self) -> None:
        if self._history_index + 1 >= len(self._history):
            return
        self._history_index += 1
        self.show_topic(self._history[self._history_index], add_history=False)

    def _update_history_buttons(self) -> None:
        self.back_button.setEnabled(self._history_index > 0)
        self.forward_button.setEnabled(0 <= self._history_index < len(self._history) - 1)

    @staticmethod
    def _topic_from_help_url(url: QtCore.QUrl) -> tuple[str | None, str | None]:
        if url.scheme().lower() != "help":
            return None, None
        if url.host().lower() == "topic":
            topic_id = url.path().strip("/")
        else:
            topic_id = (url.host() or url.path()).strip("/")
        return (topic_id or None), (url.fragment() or None)

    def _on_anchor_clicked(self, url: QtCore.QUrl) -> None:
        scheme = url.scheme().lower()
        if scheme == "help":
            topic_id, anchor = self._topic_from_help_url(url)
            if topic_id:
                try:
                    self.show_topic(topic_id, anchor=anchor)
                except KeyError:
                    pass
            return
        if scheme in {"http", "https", "mailto"}:
            QtGui.QDesktopServices.openUrl(url)
            return
        if not scheme and not url.path() and url.fragment():
            self.browser.scrollToAnchor(url.fragment())
            return
        local_path = url.toLocalFile() if url.isLocalFile() else url.path()
        if local_path:
            try:
                relative = Path(local_path).resolve().relative_to(docs_root().resolve()).as_posix()
            except (OSError, ValueError):
                relative = str(local_path).replace("\\", "/")
            topic_id = topic_id_for_relative_path(relative)
            if topic_id:
                self.show_topic(topic_id, anchor=url.fragment() or None)
