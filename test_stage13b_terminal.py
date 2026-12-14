"""
Stage 13B Tests: Embedded JARVIS Terminal Integration, Security Gateway Routing,
Operating Mode Permissions, Full-Screen Expansion, and Async Execution.
"""

import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication, QLabel

from ai_core import ModeManager, OperatingMode
from gui.dashboard import Dashboard
from gui.health_bar import SystemHealthBar
from gui.terminal_widget import JarvisTerminalWidget
from system_monitor import MetricsCollector, SystemHealthMonitor
from system_tools import (
    ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
    CommandExecutionResult,
    CommandExecutor,
    CommandRequest,
    LocalToolGateway,
    TerminalSessionService,
    ToolAuditLogger,
    ToolOperation,
    ToolRequest,
    ToolStatus,
    WorkspacePolicy,
    parse_terminal_command,
    register_default_foundation_tools,
    register_terminal_tools,
)
from utils import Logger


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def wait_until(qapp, predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


def _make_isolated_terminal_env(tmp_path, runner=None, initial_mode=OperatingMode.THINK):
    auth_root = tmp_path / "jarvis"
    project_dir = auth_root / "jarvis_ai_system"
    sub_dir = project_dir / "gui"
    ro_dir = tmp_path / "Downloads"
    backup_dir = ro_dir / "jarvis_ai_system"
    outside_dir = tmp_path / "outside"
    for d in (project_dir, sub_dir, ro_dir, backup_dir, outside_dir):
        d.mkdir(parents=True, exist_ok=True)

    (project_dir / "sample.txt").write_text("alpha\nbeta\ngamma\n")
    (ro_dir / "download_note.txt").write_text("read-only downloads content\n")
    (backup_dir / "main.py").write_text("protected backup content\n")
    (outside_dir / "secret.txt").write_text("forbidden\n")

    policy = WorkspacePolicy(
        authorized_workspaces=[str(auth_root)],
        read_only_workspaces=[str(ro_dir)],
        protected_paths=[str(backup_dir)],
    )
    audit = ToolAuditLogger(logger=Logger("Stage13BTerminalTest"))
    executor = CommandExecutor(
        workspace_policy=policy,
        allow_live_execution=True,
        allowed_executables=ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
        runner=runner,
    )
    gateway = register_default_foundation_tools(
        LocalToolGateway(workspace_policy=policy, audit_logger=audit, command_executor=executor)
    )
    mode_mgr = ModeManager(
        tool_gateway=gateway,
        default_mode=initial_mode,
        logger=Logger("Stage13BModeMgr"),
    )
    service = TerminalSessionService(
        gateway=gateway,
        mode_manager=mode_mgr,
        initial_cwd=str(project_dir),
        command_executor=executor,
    )
    return service, gateway, mode_mgr, {
        "auth_root": auth_root,
        "project_dir": project_dir,
        "sub_dir": sub_dir,
        "ro_dir": ro_dir,
        "backup_dir": backup_dir,
        "outside_dir": outside_dir,
    }


def test_1_2_3_terminal_ui_rendering_input_output_and_scroll(qapp, tmp_path):
    runner = lambda req, env: CommandExecutionResult(
        success=True,
        returncode=0,
        stdout="\n".join(f"line-{i}" for i in range(40)),
        stderr="",
        dry_run=False,
    )
    service, _, _, _ = _make_isolated_terminal_env(tmp_path, runner=runner, initial_mode=OperatingMode.THINK)
    widget = JarvisTerminalWidget(terminal_service=service)
    widget.show()
    qapp.processEvents()

    assert widget.objectName() == "jarvisTerminalPanel"
    assert widget._output_view.isReadOnly() is True
    assert widget._input_edit is not None
    assert widget._btn_execute.text() == "Execute"
    assert widget._btn_clear.text() == "Clear"
    assert widget._btn_expand.text() == "Full Screen"
    assert widget._status_badge.text() == "READY"
    assert "[THINK]" in widget._prompt_label.text()

    assert widget.submit_command("ls") is True
    assert wait_until(qapp, lambda: not widget.is_running_command and widget._status_badge.text() == "COMPLETED")
    out_text = widget._output_view.toPlainText()
    assert "line-0" in out_text
    assert "line-39" in out_text
    assert widget.command_history == ["ls"]
    assert widget._output_view.verticalScrollBar() is not None

    widget.clear_output()
    assert widget._output_view.toPlainText() == ""
    widget.stop()
    widget.close()


def test_4_fullscreen_expansion_and_restore_preserves_single_session(qapp, tmp_path):
    runner = lambda req, env: CommandExecutionResult(
        success=True, returncode=0, stdout=f"ran {req.executable}", stderr="", dry_run=False
    )
    service, gateway, mode_mgr, dirs = _make_isolated_terminal_env(tmp_path, runner=runner, initial_mode=OperatingMode.THINK)

    dashboard = Dashboard(terminal_service=service)
    dashboard.show()
    qapp.processEvents()

    term = dashboard._terminal_widget
    backend_id_before = id(term.service)

    assert term.submit_command("cd gui") is True
    assert wait_until(qapp, lambda: not term.is_running_command)
    assert term.submit_command("ls") is True
    assert wait_until(qapp, lambda: not term.is_running_command)
    cwd_before = term.service.cwd
    history_before = term.command_history
    output_before = term._output_view.toPlainText()
    assert cwd_before == str(dirs["sub_dir"].resolve())
    assert history_before == ["cd gui", "ls"]

    # Expand to full screen
    term._btn_expand.click()
    qapp.processEvents()
    assert term.is_expanded is True
    assert term._btn_expand.text() == "Exit Full Screen"
    assert dashboard._terminal_fullscreen_container.isVisible() is True
    assert dashboard._health_bar.isHidden() is True
    assert dashboard._main_splitter.isHidden() is True
    assert id(dashboard._terminal_widget.service) == backend_id_before
    assert dashboard._terminal_widget.service.cwd == cwd_before
    assert dashboard._terminal_widget.command_history == history_before
    assert dashboard._terminal_widget._output_view.toPlainText() == output_before

    # Execute another command while expanded
    assert term.submit_command("pwd") is True
    assert wait_until(qapp, lambda: not term.is_running_command)
    assert len(term.command_history) == 3

    # Return to normal dashboard without losing state
    term._btn_expand.click()
    qapp.processEvents()
    assert term.is_expanded is False
    assert term._btn_expand.text() == "Full Screen"
    assert dashboard._terminal_fullscreen_container.isVisible() is False
    assert dashboard._health_bar.isVisible() is True
    assert dashboard._main_splitter.isVisible() is True
    assert dashboard._terminal_widget.parentWidget() is dashboard._right_panel
    assert dashboard._terminal_widget.service.cwd == cwd_before
    assert len(dashboard._terminal_widget.command_history) == 3
    assert "ran pwd" in dashboard._terminal_widget._output_view.toPlainText()

    dashboard.stop()
    dashboard.close()


def test_5_6_7_8_working_directory_and_mode_permissions(qapp, tmp_path):
    runner = lambda req, env: CommandExecutionResult(
        success=True, returncode=0, stdout=f"ok:{req.executable}:{','.join(req.args)}", stderr="", dry_run=False
    )
    service, gateway, mode_mgr, dirs = _make_isolated_terminal_env(tmp_path, runner=runner, initial_mode=OperatingMode.CHAT)

    # CHAT mode rejects all terminal execution
    chat_res = service.run_command("ls")
    assert chat_res.status == ToolStatus.REJECTED
    assert "CHAT" in (chat_res.error or "")
    assert service.run_command("cd gui").status == ToolStatus.REJECTED

    # THINK mode automatically approves READ_ONLY commands & controlled cd, rejects sensitive terminal_exec
    mode_mgr.set_mode(OperatingMode.THINK)
    think_ls = service.run_command("ls")
    assert think_ls.status == ToolStatus.COMPLETED
    assert "ok:ls" in think_ls.stdout

    cd_res = service.run_command("cd gui")
    assert cd_res.status == ToolStatus.COMPLETED
    assert service.cwd == str(dirs["sub_dir"].resolve())

    think_mkdir = service.run_command("mkdir new_folder")
    assert think_mkdir.status == ToolStatus.REJECTED

    # AGENT mode requires explicit approval for sensitive operations (terminal_exec)
    mode_mgr.set_mode(OperatingMode.AGENT)
    widget = JarvisTerminalWidget(terminal_service=service)
    widget.show()
    qapp.processEvents()

    assert widget.submit_command("git status") is True
    assert wait_until(qapp, lambda: not widget.is_running_command)
    assert widget._status_badge.text() == "AWAITING APPROVAL"
    assert widget._approval_banner.isVisible() is True
    banner_txt = widget._approval_details.text()
    assert "git status" in banner_txt
    assert str(dirs["sub_dir"].resolve()) in banner_txt

    widget.approve_pending_command()
    assert wait_until(qapp, lambda: not widget.is_running_command and widget._status_badge.text() == "COMPLETED")
    assert "ok:git:status" in widget._output_view.toPlainText()

    # Cancel flow in AGENT mode
    assert widget.submit_command("touch test_created.txt") is True
    assert wait_until(qapp, lambda: not widget.is_running_command and widget._approval_banner.isVisible())
    widget.cancel_pending_command()
    assert widget._status_badge.text() == "CANCELLED"
    assert widget._approval_banner.isVisible() is False

    widget.stop()
    widget.close()


def test_9_fingerprint_bound_approval_invalidation(tmp_path):
    runner = lambda req, env: CommandExecutionResult(success=True, returncode=0, stdout="ok", stderr="", dry_run=False)
    service, gateway, _, _ = _make_isolated_terminal_env(tmp_path, runner=runner, initial_mode=OperatingMode.AGENT)

    awaiting = service.run_command("git status")
    assert awaiting.status == ToolStatus.AWAITING_PERMISSION
    ref = awaiting.approval_reference
    gateway.permissions.approve(ref, decided_by="user")

    # Mutate command arguments after approval -> GatewayPermissionPolicy MUST reject
    tampered = ToolRequest(
        tool_name="terminal_exec",
        arguments={
            "executable": "git",
            "args": ["log"],
            "working_dir": service.cwd,
        },
        operating_mode="agent",
        requested_resource=service.cwd,
        operation=ToolOperation.EXECUTE,
        approval_reference=ref,
    )
    res = gateway.execute(tampered)
    assert res.status == ToolStatus.REJECTED
    assert "invalidated" in (res.error or "").lower()


def test_10_11_12_13_14_security_restrictions(tmp_path):
    runner = lambda req, env: CommandExecutionResult(success=True, returncode=0, stdout="ok", stderr="", dry_run=False)
    service, gateway, mode_mgr, dirs = _make_isolated_terminal_env(tmp_path, runner=runner, initial_mode=OperatingMode.AGENT)

    # 10. Unknown / prohibited executables rejected
    for forbidden in ("sudo ls", "bash -c echo", "sh", "zsh", "osascript -e '1+1'", "python3 -c 'print(1)'", "curl http://x", "rm -rf ."):
        r = service.run_command(forbidden)
        assert r.status == ToolStatus.REJECTED

    # 11. Shell metacharacters rejected
    for shell_cmd in ("ls; whoami", "ls && pwd", "ls | grep x", "ls > out.txt", "cat $(which ls)", "ls `pwd`"):
        r = service.run_command(shell_cmd)
        assert r.status == ToolStatus.REJECTED

    # 12. Path traversal & symlink escape rejected
    escape_link = dirs["project_dir"] / "escape_out"
    escape_link.symlink_to(dirs["outside_dir"] / "secret.txt")
    for trav in ("cd ..", "cat ../../etc/passwd", f"cat {escape_link}", f"ls {dirs['outside_dir']}"):
        r = service.run_command(trav)
        assert r.status == ToolStatus.REJECTED

    # 13. Downloads read-only enforcement
    dl_file = dirs["ro_dir"] / "download_note.txt"
    mode_mgr.set_mode(OperatingMode.THINK)
    read_dl = service.run_command(f"cat {dl_file}")
    assert read_dl.status == ToolStatus.COMPLETED  # Read-only allowed
    mode_mgr.set_mode(OperatingMode.AGENT)
    assert service.run_command(f"touch {dirs['ro_dir'] / 'new.txt'}").status == ToolStatus.REJECTED
    assert service.run_command(f"mkdir {dirs['ro_dir'] / 'newdir'}").status == ToolStatus.REJECTED
    assert service.run_command(f"cd {dirs['ro_dir']}").status == ToolStatus.REJECTED

    # 14. Protected backup (/Users/sohal/Downloads/jarvis_ai_system) strictly blocked
    bak_file = dirs["backup_dir"] / "main.py"
    for bak_cmd in (f"cat {bak_file}", f"ls {dirs['backup_dir']}", f"touch {bak_file}", f"cd {dirs['backup_dir']}"):
        assert service.run_command(bak_cmd).status == ToolStatus.REJECTED


def test_15_16_17_timeout_output_limits_and_process_cleanup(tmp_path, monkeypatch):
    monkeypatch.setenv("OMNIROUTE_API_KEY", "secret-key-do-not-leak")
    auth_root = tmp_path / "jarvis"
    project_dir = auth_root / "jarvis_ai_system"
    project_dir.mkdir(parents=True)
    policy = WorkspacePolicy(authorized_workspaces=[str(auth_root)])

    # Live real non-shell execution of quick read-only `pwd` + output truncation
    executor = CommandExecutor(
        workspace_policy=policy,
        allow_live_execution=True,
        allowed_executables=ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
    )
    live_res = executor.execute(
        CommandRequest(executable="pwd", args=[], working_dir=str(project_dir), timeout_seconds=5.0, dry_run=False)
    )
    assert live_res.success is True
    assert str(project_dir.resolve()) in live_res.stdout
    assert "OMNIROUTE_API_KEY" not in executor.build_sanitized_env(("PATH", "OMNIROUTE_API_KEY"))

    # Truncation check via mocked runner
    trunc_exec = CommandExecutor(
        workspace_policy=policy,
        allow_live_execution=True,
        allowed_executables=ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
        runner=lambda req, env: CommandExecutionResult(success=True, returncode=0, stdout="Z" * 1000, stderr="", dry_run=False),
    )
    trunc_res = trunc_exec.execute(
        CommandRequest(executable="ls", args=[], working_dir=str(project_dir), max_output_bytes=80, dry_run=False)
    )
    assert trunc_res.truncated is True
    assert "[OUTPUT TRUNCATED]" in trunc_res.stdout

    # Timeout check via mocked runner
    to_exec = CommandExecutor(
        workspace_policy=policy,
        allow_live_execution=True,
        allowed_executables=ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
        runner=lambda req, env: (_ for _ in ()).throw(TimeoutError("deadline exceeded")),
    )
    to_res = to_exec.execute(
        CommandRequest(executable="find", args=[str(project_dir)], working_dir=str(project_dir), timeout_seconds=0.5, dry_run=False)
    )
    assert to_res.success is False
    assert to_res.timed_out is True

    # Process cleanup helper terminates alive mock subprocess cleanly
    fake_proc = MagicMock(spec=subprocess.Popen)
    fake_proc.poll.return_value = None
    fake_proc.pid = 999999
    CommandExecutor.cleanup_process(fake_proc)
    assert fake_proc.terminate.called or fake_proc.kill.called


def test_18_19_20_gui_responsiveness_audit_logging_and_dashboard_integration(qapp, tmp_path):
    worker_threads = []
    main_thread = threading.main_thread()

    def slow_runner(req, env):
        worker_threads.append(threading.current_thread())
        time.sleep(0.15)
        return CommandExecutionResult(success=True, returncode=0, stdout="async output\nsecret Bearer sk-abc123", stderr="", dry_run=False)

    service, gateway, mode_mgr, dirs = _make_isolated_terminal_env(tmp_path, runner=slow_runner, initial_mode=OperatingMode.THINK)

    # Health monitor + minimal jarvis_system integration check
    mock_ps = MagicMock()
    mock_ps.cpu_percent.return_value = 18.0
    mock_ps.cpu_count.return_value = 8
    mock_ps.virtual_memory.return_value = SimpleNamespace(total=16*(1024**3), used=8*(1024**3), available=8*(1024**3), percent=50.0)
    mock_ps.disk_usage.return_value = SimpleNamespace(total=500*(1024**3), used=200*(1024**3), free=300*(1024**3), percent=40.0)
    mock_ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=100, bytes_recv=200)
    mock_ps.net_if_stats.return_value = {"en0": SimpleNamespace(isup=True)}
    monitor = SystemHealthMonitor(collector=MetricsCollector(psutil_module=mock_ps), refresh_interval_seconds=0.25)

    jarvis_stub = SimpleNamespace(
        running=True,
        voice_enabled=True,
        hand_tracking_enabled=False,
        gesture_recognition_enabled=False,
        cursor_control_enabled=False,
        scroll_control_enabled=False,
        tool_gateway=gateway,
        mode_manager=mode_mgr,
        ai_chat=None,
        _ai_chat_lock=threading.RLock(),
    )

    dashboard = Dashboard(jarvis_system=jarvis_stub, health_monitor=monitor, terminal_service=service)
    dashboard.start()
    dashboard.show()
    try:
        # Confirm preserved right-panel components + embedded terminal + top health bar
        assert isinstance(dashboard._health_bar, SystemHealthBar)
        assert isinstance(dashboard._terminal_widget, JarvisTerminalWidget)
        right_labels = {lbl.text() for lbl in dashboard._right_panel.findChildren(QLabel)}
        assert "CAMERA & TELEMETRY" in right_labels
        assert "NOTIFICATIONS" in right_labels
        assert "CORE CONTROLS" in right_labels
        assert "JARVIS TERMINAL" in right_labels

        assert wait_until(qapp, lambda: dashboard._health_bar.cpu_card.primary_label.text() == "18.0%")

        # Execute command asynchronously: main GUI thread remains responsive while running
        assert dashboard._terminal_widget.submit_command("ls") is True
        assert dashboard._terminal_widget.is_running_command is True
        qapp.processEvents()
        assert wait_until(qapp, lambda: not dashboard._terminal_widget.is_running_command, timeout=3.0)
        assert all(t is not main_thread for t in worker_threads)
        assert "async output" in dashboard._terminal_widget._output_view.toPlainText()

        # Verify audit logger recorded operation cleanly and never exposed Bearer token
        events = gateway.audit_logger.events
        assert any(
            ev.tool_name == "terminal_read"
            and ev.active_mode == "think"
            and ev.permission_decision == "APPROVED"
            and ev.execution_result == "COMPLETED"
            for ev in events
        )
        for ev in events:
            assert "sk-abc123" not in f"{ev.execution_result} {ev.failure_reason} {ev.target_resource}"
    finally:
        dashboard.stop()
        dashboard.close()
        qapp.processEvents()
