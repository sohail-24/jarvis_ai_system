"""
JARVIS 2.0 — Embedded Terminal UI Widget (Stage 13B)
====================================================
macOS-Terminal-inspired dark interface backed strictly by TerminalSessionService
and LocalToolGateway. Executes commands asynchronously off the Qt main thread
and preserves session state across normal and full-screen modes.
"""

import html
import os
import threading
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from system_tools import (
    TerminalRunResult,
    TerminalSessionService,
    ToolRequest,
    ToolStatus,
)


_TERMINAL_STATUS_STYLES: Dict[str, str] = {
    "READY": "color: #00ffbf; background-color: #092c2a; border: 1px solid #00d8a8; border-radius: 4px; padding: 1px 7px;",
    "RUNNING": "color: #00e5ff; background-color: #092638; border: 1px solid #00c4dc; border-radius: 4px; padding: 1px 7px;",
    "AWAITING APPROVAL": "color: #ffd166; background-color: #29210c; border: 1px solid #b88b28; border-radius: 4px; padding: 1px 7px;",
    "COMPLETED": "color: #00ffbf; background-color: #092c2a; border: 1px solid #00d8a8; border-radius: 4px; padding: 1px 7px;",
    "ERROR": "color: #ff6b85; background-color: #2b121c; border: 1px solid #d9435e; border-radius: 4px; padding: 1px 7px;",
    "REJECTED": "color: #ff6b85; background-color: #2b121c; border: 1px solid #d9435e; border-radius: 4px; padding: 1px 7px;",
    "TIMEOUT": "color: #ffd166; background-color: #29210c; border: 1px solid #b88b28; border-radius: 4px; padding: 1px 7px;",
    "CANCELLED": "color: #9bb1c7; background-color: #101926; border: 1px solid #2b4259; border-radius: 4px; padding: 1px 7px;",
}


class TerminalCommandInput(QLineEdit):
    """Single-line terminal input supporting Up/Down command history and Return execution."""

    up_history_requested = Signal()
    down_history_requested = Signal()
    escape_requested = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Up:
            event.accept()
            self.up_history_requested.emit()
            return
        if event.key() == Qt.Key_Down:
            event.accept()
            self.down_history_requested.emit()
            return
        if event.key() == Qt.Key_Escape:
            self.escape_requested.emit()
        super().keyPressEvent(event)


class JarvisTerminalWidget(QFrame):
    """
    Embedded JARVIS Terminal widget hosted in the right-side System Operations panel
    with single-session full-screen expansion support.
    """

    expand_toggled = Signal(bool)
    _execution_finished = Signal(object)  # TerminalRunResult

    def __init__(
        self,
        terminal_service: Optional[TerminalSessionService] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("jarvisTerminalPanel")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumHeight(210)
        self.setStyleSheet("""
            QFrame#jarvisTerminalPanel {
                background-color: #060b14;
                border: 1px solid #18344e;
                border-radius: 8px;
            }
        """)

        self._service = terminal_service or TerminalSessionService()
        self._command_history: List[str] = []
        self._history_index: int = 0
        self._is_expanded: bool = False
        self._is_running_command: bool = False
        self._worker_thread: Optional[threading.Thread] = None
        self._pending_request: Optional[ToolRequest] = None
        self._pending_raw_command: str = ""
        self._pending_approval_ref: Optional[str] = None
        self._lock = threading.RLock()

        self._setup_ui()
        self._execution_finished.connect(self._on_execution_finished, Qt.QueuedConnection)
        self._refresh_prompt()
        self._append_line("JARVIS Terminal ready (gateway-secured, non-shell).", "#6bc6e6")

    @property
    def service(self) -> TerminalSessionService:
        return self._service

    @property
    def command_history(self) -> List[str]:
        return list(self._command_history)

    @property
    def is_expanded(self) -> bool:
        return self._is_expanded

    @property
    def is_running_command(self) -> bool:
        return self._is_running_command

    def set_backends(self, gateway=None, mode_manager=None) -> None:
        self._service.attach_backends(gateway=gateway, mode_manager=mode_manager)
        self._refresh_prompt()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Header row: title + status pill + expand/exit full-screen + clear
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        dot = QLabel("●")
        dot.setStyleSheet("color: #00ff99; font-size: 10px; border: none; background: transparent;")

        title = QLabel("JARVIS TERMINAL")
        title.setFont(QFont("Helvetica", 8, QFont.Bold))
        title.setStyleSheet("color: #00e5ff; letter-spacing: 0.8px; border: none; background: transparent;")

        self._status_badge = QLabel("READY")
        self._status_badge.setObjectName("terminalStatusBadge")
        self._status_badge.setFont(QFont("Helvetica", 7, QFont.Bold))
        self._status_badge.setStyleSheet(_TERMINAL_STATUS_STYLES["READY"])

        self._btn_clear = QPushButton("Clear")
        self._btn_clear.setObjectName("terminalClearButton")
        self._btn_clear.setCursor(Qt.PointingHandCursor)
        self._btn_clear.setFixedHeight(22)
        self._btn_clear.setStyleSheet(
            "QPushButton { min-width: 44px; min-height: 20px; padding: 2px 8px; font-size: 9px; }"
        )
        self._btn_clear.clicked.connect(self.clear_output)

        self._btn_expand = QPushButton("Full Screen")
        self._btn_expand.setObjectName("terminalExpandButton")
        self._btn_expand.setCheckable(True)
        self._btn_expand.setCursor(Qt.PointingHandCursor)
        self._btn_expand.setFixedHeight(22)
        self._btn_expand.setStyleSheet(
            "QPushButton { min-width: 72px; min-height: 20px; padding: 2px 8px; font-size: 9px; }"
        )
        self._btn_expand.toggled.connect(self._on_expand_button_toggled)

        header.addWidget(dot)
        header.addWidget(title)
        header.addWidget(self._status_badge)
        header.addStretch()
        header.addWidget(self._btn_clear)
        header.addWidget(self._btn_expand)
        layout.addLayout(header)

        # Prompt / CWD bar
        self._prompt_label = QLabel()
        self._prompt_label.setObjectName("terminalPromptLabel")
        self._prompt_label.setFont(QFont("Menlo", 9, QFont.Bold))
        self._prompt_label.setStyleSheet("color: #00ffbf; border: none; background: transparent;")
        layout.addWidget(self._prompt_label)

        # Scrollable monospaced output console
        self._output_view = QPlainTextEdit(self)
        self._output_view.setObjectName("terminalOutputView")
        self._output_view.setReadOnly(True)
        self._output_view.setMaximumBlockCount(2000)
        self._output_view.setFont(QFont("Menlo", 10))
        self._output_view.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self._output_view.setStyleSheet("""
            QPlainTextEdit#terminalOutputView {
                background-color: #03070f;
                color: #7effb2;
                border: 1px solid #152d44;
                border-radius: 6px;
                padding: 6px;
                font-family: Menlo, Monaco, 'Courier New', monospace;
                font-size: 10px;
                selection-background-color: #005b8f;
            }
        """)
        layout.addWidget(self._output_view, 1)

        # Inline AGENT approval bar (hidden unless AWAITING_PERMISSION)
        self._approval_banner = QFrame(self)
        self._approval_banner.setObjectName("terminalApprovalBanner")
        self._approval_banner.setVisible(False)
        self._approval_banner.setStyleSheet("""
            QFrame#terminalApprovalBanner {
                background-color: #1c180c;
                border: 1px solid #b88b28;
                border-radius: 6px;
            }
        """)
        app_layout = QVBoxLayout(self._approval_banner)
        app_layout.setContentsMargins(8, 6, 8, 6)
        app_layout.setSpacing(4)

        self._approval_details = QLabel("")
        self._approval_details.setObjectName("terminalApprovalDetails")
        self._approval_details.setWordWrap(True)
        self._approval_details.setFont(QFont("Menlo", 8))
        self._approval_details.setStyleSheet("color: #ffe399; border: none; background: transparent;")
        app_layout.addWidget(self._approval_details)

        app_btn_row = QHBoxLayout()
        app_btn_row.setContentsMargins(0, 0, 0, 0)
        app_btn_row.setSpacing(6)

        self._btn_approve = QPushButton("Approve & Run")
        self._btn_approve.setObjectName("terminalApproveButton")
        self._btn_approve.setCursor(Qt.PointingHandCursor)
        self._btn_approve.setStyleSheet(
            "QPushButton { background-color: #0a3529; border: 1px solid #00d8a8; color: #00ffbf; min-height: 22px; padding: 2px 10px; font-size: 9px; }"
        )
        self._btn_approve.clicked.connect(self.approve_pending_command)

        self._btn_cancel_approval = QPushButton("Cancel Request")
        self._btn_cancel_approval.setObjectName("terminalCancelApprovalButton")
        self._btn_cancel_approval.setCursor(Qt.PointingHandCursor)
        self._btn_cancel_approval.setStyleSheet(
            "QPushButton { background-color: #2b121c; border: 1px solid #d9435e; color: #ff9eb5; min-height: 22px; padding: 2px 10px; font-size: 9px; }"
        )
        self._btn_cancel_approval.clicked.connect(self.cancel_pending_command)

        app_btn_row.addStretch()
        app_btn_row.addWidget(self._btn_approve)
        app_btn_row.addWidget(self._btn_cancel_approval)
        app_layout.addLayout(app_btn_row)
        layout.addWidget(self._approval_banner)

        # Command input bar
        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(5)

        self._input_edit = TerminalCommandInput(self)
        self._input_edit.setObjectName("terminalCommandInput")
        self._input_edit.setPlaceholderText("Enter allowlisted command (e.g. ls, pwd, git status)...")
        self._input_edit.setFont(QFont("Menlo", 10))
        self._input_edit.setStyleSheet("""
            QLineEdit#terminalCommandInput {
                background-color: #070e1b;
                color: #dff7ff;
                border: 1px solid #1d3d5c;
                border-radius: 6px;
                padding: 5px 8px;
                font-family: Menlo, Monaco, 'Courier New', monospace;
                font-size: 10px;
            }
            QLineEdit#terminalCommandInput:focus {
                border: 1px solid #00e5ff;
            }
        """)
        self._input_edit.returnPressed.connect(self.submit_command)
        self._input_edit.up_history_requested.connect(self._history_prev)
        self._input_edit.down_history_requested.connect(self._history_next)
        self._input_edit.escape_requested.connect(self._exit_fullscreen_on_escape)

        self._btn_execute = QPushButton("Execute")
        self._btn_execute.setObjectName("terminalExecuteButton")
        self._btn_execute.setCursor(Qt.PointingHandCursor)
        self._btn_execute.setStyleSheet(
            "QPushButton { min-width: 58px; min-height: 24px; padding: 3px 10px; font-size: 9px; }"
        )
        self._btn_execute.clicked.connect(self.submit_command)

        self._btn_stop_cmd = QPushButton("Stop")
        self._btn_stop_cmd.setObjectName("terminalStopButton")
        self._btn_stop_cmd.setEnabled(False)
        self._btn_stop_cmd.setCursor(Qt.PointingHandCursor)
        self._btn_stop_cmd.setStyleSheet(
            "QPushButton { min-width: 44px; min-height: 24px; padding: 3px 8px; font-size: 9px; }"
        )
        self._btn_stop_cmd.clicked.connect(self.cancel_running_command)

        input_row.addWidget(self._input_edit, 1)
        input_row.addWidget(self._btn_execute)
        input_row.addWidget(self._btn_stop_cmd)
        layout.addLayout(input_row)

    def _set_status(self, label: str) -> None:
        self._status_badge.setText(label)
        self._status_badge.setStyleSheet(_TERMINAL_STATUS_STYLES.get(label, _TERMINAL_STATUS_STYLES["READY"]))

    def _refresh_prompt(self) -> None:
        cwd = self._service.cwd
        home = os.path.expanduser("~")
        display_cwd = cwd.replace(home, "~", 1) if cwd.startswith(home) else cwd
        mode = self._service.active_mode.upper()
        self._prompt_label.setText(f"[{mode}] {display_cwd} $")
        self._prompt_label.setToolTip(cwd)

    def _append_line(self, text: str, color: str = "#7effb2") -> None:
        if text is None or text == "":
            return
        for line in text.splitlines():
            escaped = html.escape(line)
            self._output_view.appendHtml(
                f'<span style="color:{color}; font-family:Menlo,monospace; white-space:pre-wrap;">{escaped}</span>'
            )
        sb = self._output_view.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    def clear_output(self) -> None:
        self._output_view.clear()
        self._refresh_prompt()

    def _on_expand_button_toggled(self, checked: bool) -> None:
        self._is_expanded = bool(checked)
        self._btn_expand.setText("Exit Full Screen" if self._is_expanded else "Full Screen")
        self.expand_toggled.emit(self._is_expanded)

    def set_expanded_state(self, expanded: bool) -> None:
        expanded = bool(expanded)
        self._is_expanded = expanded
        self._btn_expand.blockSignals(True)
        self._btn_expand.setChecked(expanded)
        self._btn_expand.setText("Exit Full Screen" if expanded else "Full Screen")
        self._btn_expand.blockSignals(False)

    def _exit_fullscreen_on_escape(self) -> None:
        if self._is_expanded:
            self._btn_expand.setChecked(False)

    def _history_prev(self) -> None:
        if not self._command_history:
            return
        self._history_index = max(0, self._history_index - 1)
        self._input_edit.setText(self._command_history[self._history_index])

    def _history_next(self) -> None:
        if not self._command_history:
            return
        if self._history_index < len(self._command_history) - 1:
            self._history_index += 1
            self._input_edit.setText(self._command_history[self._history_index])
        else:
            self._history_index = len(self._command_history)
            self._input_edit.clear()

    def submit_command(self, raw_text: Optional[str] = None) -> bool:
        """Validate and dispatch command asynchronously onto a background worker thread."""
        if self._is_running_command:
            self._append_line("A command is already running; wait or click Stop.", "#ffd166")
            return False

        text = (self._input_edit.text() if raw_text is None else raw_text).strip()
        if not text:
            return False

        self._command_history.append(text)
        self._history_index = len(self._command_history)
        if raw_text is None:
            self._input_edit.clear()

        self._approval_banner.setVisible(False)
        self._pending_request = None
        self._pending_approval_ref = None
        self._pending_raw_command = ""

        self._append_line(f"{self._prompt_label.text()} {text}", "#00e5ff")
        self._launch_worker(lambda: self._service.run_command(text))
        return True

    def approve_pending_command(self) -> bool:
        """Approve the pending AGENT request via GatewayPermissionPolicy and run asynchronously."""
        if self._is_running_command or self._pending_request is None or not self._pending_approval_ref:
            return False
        req = self._pending_request
        ref = self._pending_approval_ref
        raw_cmd = self._pending_raw_command
        self._approval_banner.setVisible(False)
        self._pending_request = None
        self._pending_approval_ref = None
        self._pending_raw_command = ""
        self._append_line(f"[APPROVED ref={ref}] Running: {raw_cmd}", "#00ffbf")
        self._launch_worker(lambda: self._service.approve_and_execute(req, ref, raw_command=raw_cmd))
        return True

    def cancel_pending_command(self) -> None:
        """Cancel the pending AGENT approval request cleanly."""
        if self._pending_approval_ref:
            try:
                self._service.cancel_pending(self._pending_approval_ref)
            except Exception:
                pass
            self._append_line(f"[CANCELLED ref={self._pending_approval_ref}] Request cancelled.", "#9bb1c7")
        self._approval_banner.setVisible(False)
        self._pending_request = None
        self._pending_approval_ref = None
        self._pending_raw_command = ""
        self._set_status("CANCELLED")

    def cancel_running_command(self) -> None:
        self._service.cancel_active()
        self._btn_stop_cmd.setEnabled(False)

    def _launch_worker(self, fn) -> None:
        with self._lock:
            self._is_running_command = True
        self._set_status("RUNNING")
        self._btn_execute.setEnabled(False)
        self._btn_stop_cmd.setEnabled(True)

        def _worker():
            try:
                result = fn()
            except Exception as exc:
                result = TerminalRunResult(
                    request_id="error",
                    status=ToolStatus.FAILED,
                    command="",
                    cwd=self._service.cwd,
                    stderr=str(exc),
                    returncode=-1,
                    error=str(exc),
                )
            try:
                self._execution_finished.emit(result)
            except RuntimeError:
                pass

        self._worker_thread = threading.Thread(
            target=_worker,
            name="jarvis-terminal-worker",
            daemon=True,
        )
        self._worker_thread.start()

    def _on_execution_finished(self, result: TerminalRunResult) -> None:
        with self._lock:
            self._is_running_command = False
        self._btn_execute.setEnabled(True)
        self._btn_stop_cmd.setEnabled(False)
        self._refresh_prompt()

        if result.status == ToolStatus.AWAITING_PERMISSION:
            summary = result.pending_summary or {}
            self._pending_request = result.pending_tool_request
            self._pending_approval_ref = result.approval_reference
            self._pending_raw_command = result.command
            self._approval_details.setText(
                f"AGENT APPROVAL REQUIRED (ref={result.approval_reference})\n"
                f"Cmd: {summary.get('executable')} {' '.join(summary.get('args', []))}\n"
                f"CWD: {summary.get('working_dir')} | Resource: {summary.get('requested_resource')}"
            )
            self._approval_banner.setVisible(True)
            self._set_status("AWAITING APPROVAL")
            self._append_line(
                f"[AWAITING APPROVAL ref={result.approval_reference}] Review command details below.",
                "#ffd166",
            )
            return

        if result.stdout:
            self._append_line(result.stdout, "#7effb2")
        if result.stderr:
            self._append_line(result.stderr, "#ff6b85")
        if result.error and not result.stderr:
            self._append_line(result.error, "#ff6b85")
        if result.truncated:
            self._append_line("[Output clipped at configured limit]", "#ffd166")

        if result.timed_out:
            self._set_status("TIMEOUT")
        elif result.cancelled or result.status == ToolStatus.CANCELLED:
            self._set_status("CANCELLED")
        elif result.status == ToolStatus.REJECTED:
            self._set_status("REJECTED")
        elif result.status == ToolStatus.COMPLETED:
            self._set_status("COMPLETED")
        else:
            self._set_status("ERROR")

    def stop(self, timeout: float = 1.5) -> None:
        """Stop any running command and cleanly join the worker thread on shutdown."""
        self._service.cancel_active()
        worker = self._worker_thread
        self._worker_thread = None
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=max(0.1, float(timeout)))
