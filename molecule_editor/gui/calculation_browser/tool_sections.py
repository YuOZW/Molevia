from __future__ import annotations

from PySide6 import QtCore, QtWidgets


class ToolSection(QtWidgets.QWidget):
    """Small collapsible section used by the left-bottom tool area."""

    toggled = QtCore.Signal(str, bool)

    def __init__(
        self,
        title: str,
        section_key: str,
        *,
        expanded: bool = True,
        parent: QtWidgets.QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.section_key = str(section_key)
        self.setObjectName(f"toolSection_{self.section_key}")
        self.setProperty("molevia_tool_section", self.section_key)

        root = QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(2)

        self.header_button = QtWidgets.QToolButton(self)
        self.header_button.setObjectName(f"toolSectionHeader_{self.section_key}")
        self.header_button.setText(title)
        self.header_button.setCheckable(True)
        self.header_button.setChecked(bool(expanded))
        self.header_button.setAutoRaise(True)
        self.header_button.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.header_button.setSizePolicy(QtWidgets.QSizePolicy.Policy.Expanding, QtWidgets.QSizePolicy.Policy.Fixed)
        root.addWidget(self.header_button)

        self.content_widget = QtWidgets.QWidget(self)
        self.content_widget.setObjectName(f"toolSectionContent_{self.section_key}")
        self.content_layout = QtWidgets.QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(12, 2, 0, 6)
        self.content_layout.setSpacing(4)
        root.addWidget(self.content_widget)

        self.header_button.toggled.connect(self._apply_expanded)
        self._apply_expanded(bool(expanded))

    def _apply_expanded(self, expanded: bool) -> None:
        expanded = bool(expanded)
        self.content_widget.setVisible(expanded)
        self.header_button.setArrowType(
            QtCore.Qt.ArrowType.DownArrow if expanded else QtCore.Qt.ArrowType.RightArrow
        )
        self.toggled.emit(self.section_key, expanded)
