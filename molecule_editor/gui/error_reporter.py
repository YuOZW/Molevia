from __future__ import annotations

"""User-visible handling for otherwise unhandled Python exceptions."""

import logging
import re
import sys
import time
import traceback
import weakref
from dataclasses import dataclass
from types import TracebackType
from typing import Type

from PySide6 import QtCore, QtGui, QtWidgets

from molecule_editor.core.performance import perf_event, perf_record_duration, ux_event_threshold_ms, ux_operation, ux_trace_enabled
from molecule_editor.core.ux_responsiveness import (
    UxInputContext,
    current_ux_input,
    ux_input_accepted,
    ux_input_begin,
    ux_input_context,
    ux_input_exclude_latency,
    ux_input_first_feedback,
    ux_input_settled,
    ux_input_state_commit,
    ux_input_transaction,
    ux_input_user_wait_end,
    ux_input_user_wait_start,
)

_LOG = logging.getLogger(__name__)
_SHOWING_DIALOG = False


@dataclass
class _ActiveUserWaitInterval:
    key: str
    input_type: str
    reason: str
    context: UxInputContext
    parent_context: UxInputContext | None = None


_ACTIVE_USER_WAIT_INTERVALS: dict[str, _ActiveUserWaitInterval] = {}

_SEMANTIC_TRACE_INSTALLED_PROPERTY = "_molevia_ux_semantic_trace_hooks_installed"
_SEMANTIC_CHANGE_SUBTYPES = {"currentChanged", "currentIndexChanged", "toggled"}


def _semantic_receiver_label(receiver: QtCore.QObject) -> str:
    name = _qt_receiver_name(receiver)
    if name:
        return name
    if isinstance(receiver, QtWidgets.QTabBar):
        try:
            index = receiver.currentIndex()
            if index >= 0:
                return receiver.tabText(index) or "tab_switch"
        except Exception:
            return "tab_switch"
        return "tab_switch"
    if isinstance(receiver, QtWidgets.QComboBox):
        try:
            return receiver.currentText() or "combo_change"
        except Exception:
            return "combo_change"
    if isinstance(receiver, QtWidgets.QCheckBox):
        try:
            return receiver.text() or "toggle_change"
        except Exception:
            return "toggle_change"
    return type(receiver).__name__


def _semantic_signal_transaction_type(receiver: QtCore.QObject, signal_name: str) -> str:
    """Map a semantic Qt signal to the UX transaction type used in 1.1.138."""

    if isinstance(receiver, QtWidgets.QTabBar) and signal_name == "currentChanged":
        return "tab_switch"
    if isinstance(receiver, QtWidgets.QComboBox) and signal_name == "currentIndexChanged":
        return "tool_combo_change"
    if isinstance(receiver, QtWidgets.QCheckBox) and signal_name == "toggled":
        receiver_name = _qt_receiver_name(receiver)
        if "crystal_overlay" in receiver_name:
            return "crystal_overlay_toggle_change"
        return "tool_toggle_change"
    return ""


def _semantic_signal_metadata(receiver: QtCore.QObject, signal_name: str, value: object) -> dict[str, object]:
    receiver_class = type(receiver).__name__
    receiver_name = _qt_receiver_name(receiver)
    metadata: dict[str, object] = {
        "receiver_class": receiver_class,
        "receiver_name": receiver_name,
        "input_subtype": signal_name,
        "semantic_signal": signal_name,
        "source": "MoleviaApplication.notify.semantic_signal",
    }
    if isinstance(receiver, QtWidgets.QTabBar):
        try:
            index = int(value)  # type: ignore[arg-type]
        except Exception:
            index = int(receiver.currentIndex())
        metadata["index"] = index
        try:
            metadata["text"] = receiver.tabText(index) if index >= 0 else ""
        except Exception:
            metadata["text"] = ""
    elif isinstance(receiver, QtWidgets.QComboBox):
        try:
            index = int(value)  # type: ignore[arg-type]
        except Exception:
            index = int(receiver.currentIndex())
        metadata["index"] = index
        try:
            metadata["text"] = receiver.itemText(index) if index >= 0 else ""
            data = receiver.itemData(index) if index >= 0 else None
            if data is not None:
                metadata["data"] = data
        except Exception:
            metadata["text"] = ""
    elif isinstance(receiver, QtWidgets.QCheckBox):
        metadata["checked"] = bool(value)
        try:
            metadata["text"] = receiver.text()
        except Exception:
            metadata["text"] = ""
    return metadata


def _record_semantic_change_transaction(receiver: QtCore.QObject, signal_name: str, value: object) -> None:
    """Record a state-change transaction keyed to semantic Qt signals.

    This intentionally records only when the value changed signal fires.  Raw
    MousePress/MouseRelease events are kept out of responsiveness summaries so
    tab/combo/toggle rows line up with user-visible state changes rather than
    physical pointer events or popup dwell time.
    """

    if not ux_trace_enabled():
        return
    input_type = _semantic_signal_transaction_type(receiver, signal_name)
    if not input_type:
        return
    input_name = _semantic_receiver_label(receiver)
    metadata = _semantic_signal_metadata(receiver, signal_name, value)
    with ux_input_transaction(input_type, input_name=input_name, input_category="discrete", **metadata):
        ux_input_accepted(surface="qt_semantic_signal")
        ux_input_first_feedback(surface="qt_semantic_signal")
        ux_input_state_commit(surface="qt_semantic_signal")
        ux_input_settled(surface="qt_semantic_signal")


def _install_semantic_trace_hooks(receiver: QtCore.QObject) -> None:
    """Install lightweight semantic signal trace hooks on known widgets.

    The function is called only while UX tracing is enabled.  It uses a QObject
    dynamic property so repeated Qt events do not attach duplicate slots.
    """

    if not ux_trace_enabled():
        return
    try:
        if bool(receiver.property(_SEMANTIC_TRACE_INSTALLED_PROPERTY)):
            return
    except Exception:
        return
    receiver_ref = weakref.ref(receiver)

    def _receiver() -> QtCore.QObject | None:
        try:
            return receiver_ref()
        except Exception:
            return None

    installed = False
    if isinstance(receiver, QtWidgets.QTabBar):
        def _on_current_changed(index: int) -> None:
            obj = _receiver()
            if obj is not None:
                _record_semantic_change_transaction(obj, "currentChanged", int(index))
        receiver.currentChanged.connect(_on_current_changed)
        installed = True
    elif isinstance(receiver, QtWidgets.QComboBox):
        def _on_current_index_changed(index: int) -> None:
            obj = _receiver()
            if obj is not None:
                _record_semantic_change_transaction(obj, "currentIndexChanged", int(index))
        receiver.currentIndexChanged.connect(_on_current_index_changed)
        installed = True
    elif isinstance(receiver, QtWidgets.QCheckBox):
        def _on_toggled(checked: bool) -> None:
            obj = _receiver()
            if obj is not None:
                _record_semantic_change_transaction(obj, "toggled", bool(checked))
        receiver.toggled.connect(_on_toggled)
        installed = True
    if installed:
        try:
            receiver.setProperty(_SEMANTIC_TRACE_INSTALLED_PROPERTY, True)
        except Exception:
            pass


@dataclass(frozen=True)
class ExceptionReport:
    title: str
    summary: str
    details: str


def build_exception_report(
    exc_type: Type[BaseException] | None,
    exc: BaseException,
    tb: TracebackType | None,
    *,
    context: str = "",
) -> ExceptionReport:
    """Create Japanese text for an exception dialog and tests."""

    name = exc_type.__name__ if exc_type is not None else type(exc).__name__
    where = f"\n発生箇所: {context}" if context else ""
    summary = f"予期しないエラーが発生しました。\n種類: {name}\n内容: {exc}{where}"
    details = "".join(traceback.format_exception(exc_type or type(exc), exc, tb))
    if not details.strip():
        details = f"{name}: {exc}"
    return ExceptionReport(title="Molevia エラー", summary=summary, details=details)


def show_exception_dialog(
    exc_type: Type[BaseException] | None,
    exc: BaseException,
    tb: TracebackType | None,
    *,
    context: str = "",
) -> None:
    """Show a best-effort modal dialog containing full traceback details."""

    global _SHOWING_DIALOG
    if _SHOWING_DIALOG:
        return
    report = build_exception_report(exc_type, exc, tb, context=context)
    app = QtWidgets.QApplication.instance()
    if app is None:
        print(report.summary, file=sys.stderr)
        print(report.details, file=sys.stderr)
        return

    _SHOWING_DIALOG = True
    try:
        dialog = QtWidgets.QDialog(app.activeWindow())
        dialog.setWindowTitle(report.title)
        dialog.resize(760, 520)
        layout = QtWidgets.QVBoxLayout(dialog)

        label = QtWidgets.QLabel(report.summary, dialog)
        label.setWordWrap(True)
        layout.addWidget(label)

        details = QtWidgets.QPlainTextEdit(dialog)
        details.setReadOnly(True)
        details.setPlainText(report.details)
        details.setMinimumHeight(300)
        layout.addWidget(details, 1)

        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Close, dialog)
        buttons.rejected.connect(dialog.reject)
        buttons.accepted.connect(dialog.accept)
        layout.addWidget(buttons)
        dialog.exec()
    except Exception:
        _LOG.exception("Failed to show exception dialog")
        print(report.summary, file=sys.stderr)
        print(report.details, file=sys.stderr)
    finally:
        _SHOWING_DIALOG = False


def excepthook(exc_type: Type[BaseException], exc: BaseException, tb: TracebackType | None) -> None:
    _LOG.exception("Unhandled Python exception", exc_info=(exc_type, exc, tb))
    show_exception_dialog(exc_type, exc, tb)


def _qt_event_name(event: QtCore.QEvent) -> str:
    try:
        return QtCore.QEvent.Type(event.type()).name
    except Exception:
        return str(int(event.type()))


def _qt_receiver_name(receiver: QtCore.QObject) -> str:
    try:
        name = receiver.objectName()
    except Exception:
        name = ""
    return str(name or "")


def _qt_button_text(receiver: QtCore.QObject) -> str:
    text_fn = getattr(receiver, "text", None)
    if callable(text_fn):
        try:
            return str(text_fn() or "").replace("&", "").split("\t", 1)[0].strip()
        except Exception:
            return ""
    return ""


def _qt_default_action_text(receiver: QtCore.QObject) -> str:
    action_fn = getattr(receiver, "defaultAction", None)
    if not callable(action_fn):
        return ""
    try:
        action = action_fn()
    except Exception:
        action = None
    if action is None:
        return ""
    try:
        text = str(action.text() or "").replace("&", "").split("\t", 1)[0].strip()
    except Exception:
        text = ""
    return text


def _qt_parent_object_name(receiver: QtCore.QObject) -> str:
    try:
        parent = receiver.parent()
    except Exception:
        parent = None
    if parent is None:
        return ""
    return _qt_receiver_name(parent)


def _qt_top_level_object_name(receiver: QtCore.QObject) -> str:
    if isinstance(receiver, QtWidgets.QWidget):
        try:
            top = receiver.window()
        except Exception:
            top = None
        if top is not None:
            return _qt_receiver_name(top)
    return ""


def _qt_receiver_parent_chain(receiver: QtCore.QObject, *, limit: int = 8) -> list[str]:
    names: list[str] = []
    current: QtCore.QObject | None = receiver
    for _ in range(max(1, int(limit))):
        try:
            current = current.parent() if current is not None else None
        except Exception:
            current = None
        if current is None:
            break
        name = _qt_receiver_name(current)
        if name:
            names.append(name)
    return names


def _qt_action_name(receiver: QtCore.QObject) -> str:
    for property_name in ("molevia_action_name", "molevia_action_attr", "molevia_trace_action_name"):
        try:
            value = receiver.property(property_name)
        except Exception:
            value = None
        if value:
            return str(value)
    default_action = _qt_default_action_text(receiver)
    if default_action:
        return default_action
    object_name = _qt_receiver_name(receiver)
    if object_name:
        return object_name
    for attr_name in ("accessibleName", "toolTip", "statusTip"):
        attr = getattr(receiver, attr_name, None)
        if callable(attr):
            try:
                value = str(attr() or "").strip()
            except Exception:
                value = ""
            if value:
                return value.replace("&", "").split("\t", 1)[0].strip()
    return _qt_button_text(receiver) or type(receiver).__name__


def _qt_action_text(receiver: QtCore.QObject) -> str:
    return _qt_button_text(receiver) or _qt_default_action_text(receiver) or _qt_action_name(receiver)


def _qt_is_workflow_tool_button(receiver: QtCore.QObject) -> bool:
    try:
        if bool(receiver.property("molevia_workflow_tool_button")):
            return True
    except Exception:
        pass
    parent_names = _qt_receiver_parent_chain(receiver)
    return any(name == "workflow_tools_container" for name in parent_names)


def _qt_is_retired_workflow_receiver(receiver: QtCore.QObject) -> bool:
    names = [_qt_receiver_name(receiver), _qt_parent_object_name(receiver), _qt_top_level_object_name(receiver)]
    names.extend(_qt_receiver_parent_chain(receiver))
    return any(str(name).startswith("retired_workflow_tools_container") or str(name).startswith("retired_qt_scrollarea_viewport") for name in names if name)


def _qt_button_opens_modal_candidate(receiver: QtCore.QObject, event: QtCore.QEvent | None = None) -> bool:
    del event
    try:
        value = receiver.property("molevia_modal_launch_candidate")
    except Exception:
        value = None
    if value is not None:
        return bool(value)
    action_name = _qt_action_name(receiver).lower()
    text = _qt_action_text(receiver)
    if text.endswith("...") or text.endswith("…"):
        return True
    modal_tokens = ("dialog", "window", "setup", "settings", "table", "diagram", "spectrum", "report", "manager")
    return any(token in action_name for token in modal_tokens)


def _qt_tool_button_trace_metadata(receiver: QtCore.QObject, event: QtCore.QEvent) -> dict[str, object]:
    parent_names = _qt_receiver_parent_chain(receiver)
    metadata: dict[str, object] = {
        "action_name": _qt_action_name(receiver),
        "action_text": _qt_action_text(receiver),
        "receiver_parent_name": _qt_parent_object_name(receiver),
        "receiver_parent_chain": parent_names,
        "top_level_object_name": _qt_top_level_object_name(receiver),
        "workflow_tool_button": _qt_is_workflow_tool_button(receiver),
        "modal_launch_candidate": _qt_button_opens_modal_candidate(receiver, event),
        "retired_workflow_receiver": _qt_is_retired_workflow_receiver(receiver),
    }
    try:
        state = receiver.property("workflow_state")
    except Exception:
        state = None
    if state:
        metadata["workflow_state"] = str(state)
    try:
        action_attr = receiver.property("molevia_action_attr")
    except Exception:
        action_attr = None
    if action_attr:
        metadata["action_attr"] = str(action_attr)
    return metadata


def _qt_button_feedback_should_wait_for_modal(receiver: QtCore.QObject, event: QtCore.QEvent, input_type: str) -> bool:
    return input_type == "tool_button_click" and _qt_button_opens_modal_candidate(receiver, event)


def _qt_operation_name(receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    receiver_class = type(receiver).__name__
    event_name = _qt_event_name(event)
    if receiver_class == "QTreeWidget" and event_name in {"KeyPress", "KeyRelease"}:
        return "tree_navigation"
    if event_name in {"MouseButtonPress", "MouseButtonRelease", "MouseButtonDblClick"}:
        receiver_name = _qt_receiver_name(receiver)
        if "crystal_overlay" in receiver_name:
            return "crystal_overlay_update"
        if receiver_class in {"QToolButton", "QPushButton", "QCheckBox", "QComboBox", "QMenu"}:
            return f"qt_widget.{receiver_class}.{event_name}"
    if receiver_class == "QTabBar" and event_name == "MouseButtonRelease":
        return "semantic.tab_switch_change"
    if receiver_class == "QComboBox" and event_name in {"MouseButtonRelease", "Wheel"}:
        return "semantic.combo_change"
    if receiver_class == "QCheckBox" and event_name == "MouseButtonRelease":
        return "semantic.toggle_change"
    if event_name in {"WindowBlocked", "WindowUnblocked"}:
        return "qt_user_wait.modal_window"
    if event_name in {"ContextMenu", "Show", "Hide"} and receiver_class in {"QMenu"}:
        return "qt_user_wait.context_menu"
    if event_name in {"Paint", "UpdateRequest"}:
        return "qt_paint_update"
    return f"qt_event.{receiver_class}.{event_name}"




def _qt_input_transaction_type(receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    receiver_class = type(receiver).__name__
    receiver_name = _qt_receiver_name(receiver)
    event_name = _qt_event_name(event)
    if receiver_class == "QTreeWidget" and event_name in {"KeyPress", "KeyRelease"}:
        # Tree navigation is handled by MainWindowTreeSelectionMixin so
        # auto-repeat key bursts can be measured as a single UX input.
        # Wrapping every KeyPress/KeyRelease here would create duplicate
        # transactions and would make KeyRelease look like a separate slow UX
        # action even when it only flushes the already-selected final item.
        if event_name == "KeyRelease":
            return ""
        if isinstance(event, QtGui.QKeyEvent) and event.isAutoRepeat():
            return ""
        return "tree_navigation"
    if event_name == "WindowBlocked":
        # WindowBlocked/WindowUnblocked are measured as a retained interval so
        # the user wait spans until the modal is dismissed.
        return ""
    if event_name == "ContextMenu":
        return "context_menu_user_wait"
    if receiver_class == "QMenu" and event_name in {"Show", "Hide"}:
        return ""
    if "QComboBoxPrivateContainer" in receiver_class and event_name in {"Show", "Hide"}:
        return ""
    if receiver_class in {"QTabBar"} and event_name in {"MouseButtonPress", "MouseButtonRelease", "KeyPress", "KeyRelease"}:
        # Since 1.1.138, tab switches are measured from QTabBar.currentChanged.
        return ""
    if receiver_class in {"QCheckBox"} and event_name in {"MouseButtonPress", "MouseButtonRelease", "KeyPress", "KeyRelease"}:
        # Since 1.1.138, toggles are measured from QCheckBox.toggled.
        return ""
    if receiver_class in {"QComboBox"} and event_name in {"MouseButtonPress", "MouseButtonRelease", "KeyPress", "KeyRelease", "Wheel"}:
        # Since 1.1.138, combo changes are measured from currentIndexChanged,
        # while popup dwell time is measured separately as user_wait.
        return ""
    if receiver_class in {"QPushButton"} and event_name == "MouseButtonRelease":
        return "tool_button_click"
    # QToolButton releases often include native file-dialog user wait when the
    # Open action is triggered from a toolbar.  File-open responsiveness is
    # measured after paths are confirmed in MainWindowFileActionsMixin instead.
    if receiver_class == "QToolButton" and event_name == "MouseButtonRelease" and receiver_name:
        return "tool_button_click"
    if receiver_class in {"QVTKRenderWindowInteractor"} and event_name in {
        "MouseButtonPress",
        "MouseButtonRelease",
        "MouseMove",
        "Wheel",
    }:
        # Viewport drag/wheel interactions are retained by VTKMoleculeView so
        # a drag gesture is summarized as one UX input instead of one row per
        # Qt MouseMove.
        return ""
    return ""


def _qt_input_category_for_transaction(input_type: str, receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    del receiver
    event_name = _qt_event_name(event)
    if input_type in {"modal_dialog_wait", "context_menu_user_wait", "menu_popup_user_wait"} or event_name in {"WindowBlocked", "ContextMenu"}:
        return "user_wait"
    if input_type == "tree_navigation":
        return "continuous"
    return "discrete"


def _qt_semantic_subtype(receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    receiver_class = type(receiver).__name__
    event_name = _qt_event_name(event)
    if receiver_class == "QTabBar":
        return "currentChanged"
    if receiver_class == "QComboBox":
        return "currentIndexChanged" if event_name != "Wheel" else "wheel_currentIndexChanged"
    if receiver_class == "QCheckBox":
        return "toggled"
    return event_name



def _qt_user_wait_input_type(receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    receiver_class = type(receiver).__name__
    event_name = _qt_event_name(event)
    if event_name in {"WindowBlocked", "WindowUnblocked"}:
        return "modal_dialog_wait"
    if event_name == "ContextMenu":
        return "context_menu_user_wait"
    if receiver_class == "QMenu" and event_name in {"Show", "Hide"}:
        return "context_menu_user_wait"
    if "QComboBoxPrivateContainer" in receiver_class and event_name in {"Show", "Hide"}:
        return "menu_popup_user_wait"
    return ""


def _qt_user_wait_reason(input_type: str, receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    receiver_class = type(receiver).__name__
    event_name = _qt_event_name(event)
    if input_type == "modal_dialog_wait":
        return "qt_window_blocked_modal"
    if input_type == "menu_popup_user_wait":
        return "qt_combo_menu_popup"
    if receiver_class == "QMenu":
        return "qt_menu_popup"
    if event_name == "ContextMenu":
        return "qt_context_menu_event"
    return input_type or "qt_user_wait"


def _qt_user_wait_key(input_type: str, receiver: QtCore.QObject, event: QtCore.QEvent) -> str:
    del event
    # Modal blocking is effectively application-global; QMenu/popup lifetime is
    # tied to the popup object.  Keeping the keys stable lets Show/Hide and
    # WindowBlocked/WindowUnblocked form one interval instead of two tiny events.
    if input_type == "modal_dialog_wait":
        return "modal_dialog_wait:application"
    return f"{input_type}:{id(receiver)}"


def _begin_qt_user_wait_interval(receiver: QtCore.QObject, event: QtCore.QEvent) -> None:
    if not ux_trace_enabled():
        return
    input_type = _qt_user_wait_input_type(receiver, event)
    if not input_type:
        return
    key = _qt_user_wait_key(input_type, receiver, event)
    if key in _ACTIVE_USER_WAIT_INTERVALS:
        return
    receiver_class = type(receiver).__name__
    receiver_name = _qt_receiver_name(receiver)
    event_name = _qt_event_name(event)
    reason = _qt_user_wait_reason(input_type, receiver, event)
    parent_context = current_ux_input()
    if parent_context is not None and parent_context.input_category != "user_wait" and not parent_context.settled:
        # For modal-launching tool buttons, the first visible feedback is the
        # moment the dialog/menu starts blocking or showing, not the MouseRelease
        # dispatch itself.  This keeps heavy pre-dialog initialization visible in
        # first-feedback latency while user dwell time is still excluded.
        if current_ux_input() is parent_context:
            if "first_feedback" not in parent_context.phase_times:
                ux_input_first_feedback(surface="qt_user_wait_start", reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
            ux_input_user_wait_start(reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
        else:
            with ux_input_context(parent_context):
                if "first_feedback" not in parent_context.phase_times:
                    ux_input_first_feedback(surface="qt_user_wait_start", reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
                ux_input_user_wait_start(reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
    context = ux_input_begin(
        input_type,
        input_name=event_name,
        input_category="user_wait",
        input_subtype=event_name,
        interaction_id=key,
        parent_input_id=parent_context.input_id if parent_context is not None else "",
        receiver_class=receiver_class,
        receiver_name=receiver_name,
        event_type=int(event.type()),
        event_name=event_name,
        reason=reason,
        source="MoleviaApplication.notify.user_wait_interval",
    )
    _ACTIVE_USER_WAIT_INTERVALS[key] = _ActiveUserWaitInterval(
        key=key,
        input_type=input_type,
        reason=reason,
        context=context,
        parent_context=parent_context,
    )
    with ux_input_context(context):
        ux_input_accepted(surface="qt_user_wait_start")
        ux_input_first_feedback(surface="qt_user_wait_start")
        ux_input_exclude_latency(reason=reason, surface="qt_user_wait")
        ux_input_user_wait_start(reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)


def _end_qt_user_wait_interval(receiver: QtCore.QObject, event: QtCore.QEvent) -> None:
    if not ux_trace_enabled():
        return
    input_type = _qt_user_wait_input_type(receiver, event)
    if not input_type:
        return
    key = _qt_user_wait_key(input_type, receiver, event)
    active = _ACTIVE_USER_WAIT_INTERVALS.pop(key, None)
    receiver_class = type(receiver).__name__
    receiver_name = _qt_receiver_name(receiver)
    event_name = _qt_event_name(event)
    reason = _qt_user_wait_reason(input_type, receiver, event)
    if active is None:
        return
    parent = active.parent_context
    if parent is not None and parent.input_category != "user_wait" and not parent.settled:
        if current_ux_input() is parent:
            ux_input_user_wait_end(reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
        else:
            with ux_input_context(parent):
                ux_input_user_wait_end(reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
    with ux_input_context(active.context):
        ux_input_user_wait_end(reason=reason, receiver_class=receiver_class, receiver_name=receiver_name, event_name=event_name)
        ux_input_state_commit(surface="qt_user_wait_end")
        ux_input_settled(reason=reason, surface="qt_user_wait_end")


def _active_qt_user_wait_count_for_tests() -> int:
    return len(_ACTIVE_USER_WAIT_INTERVALS)


class MoleviaApplication(QtWidgets.QApplication):
    """QApplication that reports Python exceptions raised from Qt callbacks."""

    def notify(self, receiver: QtCore.QObject, event: QtCore.QEvent) -> bool:  # type: ignore[override]
        if not ux_trace_enabled():
            try:
                return super().notify(receiver, event)
            except Exception as exc:  # pragma: no cover - exercised with real Qt callbacks
                _LOG.exception("Unhandled exception in Qt event handler")
                show_exception_dialog(type(exc), exc, exc.__traceback__, context=type(receiver).__name__)
                return False

        receiver_class = type(receiver).__name__
        receiver_name = _qt_receiver_name(receiver)
        event_type = int(event.type())
        event_name = _qt_event_name(event)
        operation_name = _qt_operation_name(receiver, event)
        input_type = _qt_input_transaction_type(receiver, event)
        _install_semantic_trace_hooks(receiver)
        current_context = current_ux_input()
        if event_name in {"WindowBlocked", "Show"}:
            _begin_qt_user_wait_interval(receiver, event)
        elif event_name in {"WindowUnblocked", "Hide"}:
            _end_qt_user_wait_interval(receiver, event)
        with ux_operation(
            operation_name,
            receiver_class=receiver_class,
            receiver_name=receiver_name,
            event_type=event_type,
            event_name=event_name,
            source="MoleviaApplication.notify",
            _record_events=False,
        ):
            start = time.perf_counter()
            exception_type = ""
            try:
                viewport_owner = None
                try:
                    parent = receiver.parent() if hasattr(receiver, "parent") else None
                    if parent is not None and hasattr(parent, "_viewport_responsiveness_context_for_qt_event"):
                        viewport_owner = parent
                except Exception:
                    viewport_owner = None
                if viewport_owner is not None:
                    context = viewport_owner._viewport_responsiveness_context_for_qt_event(event)
                    if context is not None:
                        with ux_input_context(context):
                            viewport_owner._viewport_before_qt_event(event)
                            try:
                                result = super().notify(receiver, event)
                            except Exception:
                                viewport_owner._viewport_after_qt_event(event, exception=True)
                                raise
                            viewport_owner._viewport_after_qt_event(event)
                            return result
                if input_type:
                    trace_metadata = _qt_tool_button_trace_metadata(receiver, event) if input_type == "tool_button_click" else {}
                    wait_for_modal_feedback = _qt_button_feedback_should_wait_for_modal(receiver, event, input_type)
                    with ux_input_transaction(
                        input_type,
                        input_name=str(trace_metadata.get("action_name") or event_name),
                        input_category=_qt_input_category_for_transaction(input_type, receiver, event),
                        input_subtype=_qt_semantic_subtype(receiver, event),
                        receiver_class=receiver_class,
                        receiver_name=receiver_name,
                        event_type=event_type,
                        source="MoleviaApplication.notify",
                        **trace_metadata,
                    ) as input_context:
                        ux_input_accepted(surface="qt_notify")
                        if not wait_for_modal_feedback:
                            ux_input_first_feedback(surface="qt_dispatch_start")
                        if input_type in {"modal_dialog_wait", "context_menu_user_wait", "menu_popup_user_wait"}:
                            ux_input_exclude_latency(reason=input_type, surface="qt_user_wait")
                            ux_input_user_wait_start(reason=input_type, receiver_class=receiver_class, receiver_name=receiver_name)
                        result = super().notify(receiver, event)
                        if wait_for_modal_feedback and "first_feedback" not in input_context.phase_times:
                            ux_input_first_feedback(surface="qt_button_handler_returned", modal_feedback_missing=True)
                        if input_type in {"modal_dialog_wait", "context_menu_user_wait", "menu_popup_user_wait"}:
                            ux_input_user_wait_end(reason=input_type, receiver_class=receiver_class, receiver_name=receiver_name)
                        ux_input_state_commit(surface="qt_event_handler")
                        return result
                return super().notify(receiver, event)
            except Exception as exc:  # pragma: no cover - exercised with real Qt callbacks
                exception_type = type(exc).__name__
                _LOG.exception("Unhandled exception in Qt event handler")
                show_exception_dialog(type(exc), exc, exc.__traceback__, context=receiver_class)
                return False
            finally:
                duration_ms = (time.perf_counter() - start) * 1000.0
                threshold = ux_event_threshold_ms()
                if duration_ms >= threshold:
                    metadata = {
                        "receiver_class": receiver_class,
                        "receiver_name": receiver_name,
                        "event_type": event_type,
                        "event_name": event_name,
                        "slow_threshold_ms": threshold,
                    }
                    if exception_type:
                        metadata["exception_type"] = exception_type
                    perf_record_duration("gui.qt.notify", duration_ms, **metadata)


def record_ux_probe_started() -> None:
    if ux_trace_enabled():
        perf_event(
            "gui.ux_probe.started",
            slow_event_threshold_ms=ux_event_threshold_ms(),
            source="MoleviaApplication.notify",
        )


def install_exception_hook() -> None:
    sys.excepthook = excepthook
