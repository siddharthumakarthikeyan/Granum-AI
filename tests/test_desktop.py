"""Granum as an installed app: service and launcher files, and that data is never touched."""

import subprocess
import sys
from pathlib import Path

import pytest

from granum.cli import desktop
from granum.core.url import Url

SRC = str(Path(__file__).resolve().parents[1] / "src")
#: systemd units, freedesktop launchers and AppImages exist only on Linux.
linux_only = pytest.mark.skipif(sys.platform == "win32", reason="Linux app integration")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Point every per-user location at a temporary home."""
    for name, folder in (("XDG_CONFIG_HOME", ".config"), ("XDG_DATA_HOME", ".local/share"), ("XDG_STATE_HOME", ".local/state")):
        monkeypatch.setenv(name, str(tmp_path / folder))
    # Never reach the real user's service manager from a test.
    monkeypatch.setenv("GRANUM_NO_SYSTEMD", "1")
    monkeypatch.delenv("APPIMAGE", raising=False)
    monkeypatch.setattr(desktop, "is_up", lambda *_args, **_kwargs: False)
    return tmp_path


@linux_only
def test_unit_runs_this_python_on_a_fixed_root_and_port(tmp_path):
    root = tmp_path / "granum"
    text = desktop.unit_text(8123, root, tmp_path / "service.log")
    assert f"ExecStart={sys.executable} -m granum service --host 127.0.0.1 --port 8123" in text
    assert f"Environment=GRANUM_PROJECT_ROOT_URL={root}" in text
    assert f"WorkingDirectory={tmp_path / 'granum-training'}" in text
    assert "Restart=on-failure" in text and "WantedBy=default.target" in text


def test_launcher_install_and_uninstall_keep_project_data(home, monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    root = home / "granum"
    (root / "projects" / "aerial").mkdir(parents=True)
    (root / "projects" / "aerial" / "keep.txt").write_text("data")

    steps = desktop.install(8000, root, autostart=False, launcher=True)
    paths = desktop.AppPaths.for_user()
    assert paths.desktop.exists() and "-m granum open" in paths.desktop.read_text()
    assert paths.icon_svg.read_bytes().startswith(b"<svg") and paths.icon_png.stat().st_size > 1000
    assert (home / "granum-training").is_dir()
    assert any("launcher" in s for s in steps)

    # Installing again is an upgrade, not a reset.
    desktop.install(8000, root, autostart=False, launcher=True)
    desktop.uninstall()
    assert not paths.desktop.exists() and not paths.icon_svg.exists()
    assert (root / "projects" / "aerial" / "keep.txt").read_text() == "data"


def test_app_install_pins_the_project_root(home):
    import os

    # HOME stays real so user-installed packages still import; XDG folders isolate the app files.
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GRANUM_")}, "HOME": os.environ.get("HOME", ""),
           "GRANUM_NO_SYSTEMD": "1",
           "PYTHONPATH": SRC, "XDG_CONFIG_HOME": str(home / ".config"),
           "XDG_DATA_HOME": str(home / ".local/share"), "XDG_STATE_HOME": str(home / ".local/state")}
    root = home / "data" / "granum"
    done = subprocess.run(
        [sys.executable, "-m", "granum", "--project-root-url", str(root), "app", "install", "--no-autostart", "--no-launcher"],
        capture_output=True, text=True, env=env,
    )
    assert done.returncode == 0, done.stderr
    config = (home / ".config" / "granum" / "config.granum.yaml").read_text()
    assert f"project-root-url: {root}" in config
    # Without any flag, later commands now use the pinned root.
    shown = subprocess.run([sys.executable, "-m", "granum", "config", "project-root"], capture_output=True, text=True, env=env)
    assert shown.stdout.strip() == str(Url(root))
    status = subprocess.run([sys.executable, "-m", "granum", "app", "status"], capture_output=True, text=True, env=env)
    assert status.returncode == 0 and "not installed" in status.stdout and str(root) in status.stdout


@linux_only
def test_appimage_installs_a_copy_that_the_service_and_launcher_use(home, monkeypatch):
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    download = home / "Downloads" / "Granum-0.1.0-x86_64.AppImage"
    download.parent.mkdir()
    download.write_bytes(b"\x7fELF" + b"v1" * 1000)
    monkeypatch.setenv("APPIMAGE", str(download))

    assert desktop.needs_install(8000)
    desktop.install(8000, home / "granum", autostart=False, launcher=True)
    installed = desktop.installed_appimage()
    assert installed.read_bytes() == download.read_bytes() and installed.stat().st_mode & 0o111
    assert desktop.service_command(8000)[:2] == [str(installed), "service"]
    assert desktop.AppPaths.for_user().desktop.read_text().splitlines()[5] == f"Exec={installed}"
    assert not desktop.needs_install(8000)

    # The downloaded file can be deleted; a newer download replaces the installed copy.
    download.write_bytes(b"\x7fELF" + b"v2" * 1000)
    assert desktop.needs_install(8000) and desktop.install_appimage()
    assert installed.read_bytes().endswith(b"v2")


def test_training_addon_installs_into_its_own_folder(home, tmp_path, monkeypatch):
    import sys as system
    import zipfile

    from granum import addons

    # A tiny local wheel stands in for PyTorch, so the test needs no network.
    wheel = tmp_path / "granumprobe-1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("granumprobe/__init__.py", "VALUE = 42\n")
        archive.writestr("granumprobe-1.0.dist-info/METADATA", "Metadata-Version: 2.1\nName: granumprobe\nVersion: 1.0\n")
        archive.writestr("granumprobe-1.0.dist-info/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        archive.writestr("granumprobe-1.0.dist-info/RECORD", "")
    monkeypatch.setattr(addons, "TRAINING_PACKAGES", ["--no-index", str(wheel)])
    monkeypatch.setattr(system, "path", list(system.path))
    monkeypatch.setenv("PYTHONPATH", "")

    lines = []
    target = addons.install_training(lines.append)
    assert target == addons.training_dir() and (target / ".complete").exists()
    assert str(target).startswith(str(home)) and (target / "granumprobe" / "__init__.py").exists()
    assert addons.installed_dirs() == [target] and str(target) in system.path
    assert not target.with_name(target.name + ".partial").exists() and lines


def test_window_finds_the_display_when_a_launcher_does_not_pass_it(tmp_path, monkeypatch):
    """GNOME can start apps without WAYLAND_DISPLAY/DISPLAY; the window must still find the screen."""
    runtime = tmp_path / "run"
    runtime.mkdir()
    (runtime / "wayland-0").write_text("")
    (runtime / "wayland-0.lock").write_text("")
    for name in desktop.SESSION_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime))
    monkeypatch.setattr(desktop.sys, "platform", "linux")
    monkeypatch.setattr(desktop.shutil, "which", lambda _name: None)  # no systemd: use the sockets

    desktop.adopt_session_display()
    assert desktop.os.environ["WAYLAND_DISPLAY"] == "wayland-0"


@pytest.mark.parametrize("mode", ["desktop", "missing", "crashed", "browser", "headless", "conflict", "service_failed", "service_exception"])
def test_launch_modes_never_implicitly_open_a_browser(home, monkeypatch, mode):
    from unittest.mock import Mock

    from typer.testing import CliRunner

    from granum.cli import main

    opened = Mock(side_effect=RuntimeError("renderer failed") if mode == "crashed" else None)
    browser = Mock(return_value=True)
    running = Mock(return_value=mode != "service_failed", side_effect=OSError("Permission denied") if mode == "service_exception" else None)
    error = Mock()
    monkeypatch.setattr(main, "_local_project_root", lambda _: home / "projects")
    monkeypatch.setattr(desktop, "needs_install", lambda _: False)
    monkeypatch.setattr(desktop, "ensure_running", running)
    monkeypatch.setattr(desktop, "window_available", lambda: mode != "missing")
    monkeypatch.setattr(desktop, "installed_runner", lambda: None)
    monkeypatch.setattr(desktop, "open_window", opened)
    monkeypatch.setattr(desktop, "log_launch_environment", lambda: None)
    monkeypatch.setattr(desktop, "show_error", error)
    monkeypatch.setattr(desktop, "stop_if_idle", lambda _: True)
    monkeypatch.setattr("webbrowser.open", browser)
    flags = {"browser": ["--browser"], "headless": ["--no-window"], "conflict": ["--browser", "--no-window"]}
    result = CliRunner().invoke(main.app, ["--no-config-file", "open", *flags.get(mode, [])])
    assert result.exit_code == (2 if mode == "conflict" else 1 if mode in {"missing", "crashed", "service_failed", "service_exception"} else 0), result.output
    assert browser.call_count == int(mode == "browser")
    assert opened.call_count == int(mode in {"desktop", "crashed"})
    if mode in {"missing", "crashed"}:
        assert error.call_count == 1 and "launch.log" in result.output
        assert "--no-window" in result.output and "--browser" in result.output
    if mode == "conflict":
        running.assert_not_called()
    if mode == "service_exception":
        assert error.call_count == 1 and "Permission denied" in result.output


def test_installed_runtime_handover_preserves_root_and_port(home, monkeypatch):
    from unittest.mock import Mock

    from typer.testing import CliRunner

    from granum.cli import main

    monkeypatch.setenv("GRANUM_SERVICE_PORT", "9123")
    monkeypatch.setenv("GRANUM_HANDED_OVER", "")
    monkeypatch.setattr(main, "_local_project_root", lambda _: home / "chosen data")
    monkeypatch.setattr(desktop, "needs_install", lambda _: False)
    monkeypatch.setattr(desktop, "ensure_running", lambda *args, **kwargs: True)
    monkeypatch.setattr(desktop, "window_available", lambda: False)
    monkeypatch.setattr(desktop, "log_launch_environment", lambda: None)
    monkeypatch.setattr(desktop, "installed_runner", lambda: ["/installed/python", "-m", "granum"])
    monkeypatch.setattr(desktop, "show_error", Mock())
    handover = Mock(side_effect=OSError("Cannot execute installed runtime"))
    browser = Mock()
    monkeypatch.setattr(main.os, "execv", handover)
    monkeypatch.setattr("webbrowser.open", browser)
    result = CliRunner().invoke(main.app, ["--no-config-file", "open"])
    assert result.exit_code == 1 and "Cannot execute installed runtime" in result.output
    handover.assert_called_once_with("/installed/python", ["/installed/python", "-m", "granum", "--project-root-url", str(home / "chosen data"), "open"])
    assert main.os.environ["GRANUM_SERVICE_PORT"] == "9123"
    browser.assert_not_called()


def test_native_runtime_failure_is_reported_to_the_launcher(home, monkeypatch):
    commands = []
    monkeypatch.setattr(desktop, "desktop_command", lambda: ["/installed/Granum"])

    def aborted(command, **kwargs):
        commands.append(command)
        assert kwargs["env"]["GRANUM_SERVICE_PORT"] == "9123"
        kwargs["stderr"].write(b"native loader diagnostic\n")
        return subprocess.CompletedProcess(command, 7)

    monkeypatch.setattr(desktop.subprocess, "run", aborted)
    with pytest.raises(RuntimeError, match="exited with code 7"):
        desktop.open_window(9123)
    assert commands == [["/installed/Granum"]]
    assert "native loader diagnostic" in (desktop.AppPaths.for_user().state / "launch.log").read_text()


@pytest.mark.parametrize("operation", ["install", "uninstall", "stop"])
def test_installation_changes_refuse_to_interrupt_busy_work(home, monkeypatch, operation):
    from unittest.mock import Mock

    paths = desktop.AppPaths.for_user()
    paths.unit.parent.mkdir(parents=True)
    paths.unit.write_text("existing service --port 8000\n")
    monkeypatch.setattr(desktop, "is_up", lambda *_args: True)
    monkeypatch.setattr(desktop, "stop_if_idle", lambda *_args: False)
    monkeypatch.setattr(desktop, "has_systemd", lambda: True)
    systemctl = Mock()
    monkeypatch.setattr(desktop, "systemctl", systemctl)
    with pytest.raises(RuntimeError, match="No process was force-stopped"):
        if operation == "install":
            desktop.install(8000, home / "projects")
        elif operation == "uninstall":
            desktop.uninstall()
        else:
            desktop.stop_service(8000)
    assert paths.unit.read_text() == "existing service --port 8000\n"
    systemctl.assert_not_called()


def test_idle_stop_waits_for_shutdown_without_killing_a_process(home, monkeypatch):
    from unittest.mock import Mock

    is_up = Mock(side_effect=[True, True, False])
    stop = Mock(return_value=True)
    monkeypatch.setattr(desktop, "is_up", is_up)
    monkeypatch.setattr(desktop, "stop_if_idle", stop)
    monkeypatch.setattr(desktop.time, "sleep", lambda _: None)
    desktop.stop_service(9123)
    stop.assert_called_once_with(9123)


def test_idle_stop_timeout_leaves_installation_intact(home, monkeypatch):
    monkeypatch.setattr(desktop, "is_up", lambda *_args: True)
    monkeypatch.setattr(desktop, "stop_if_idle", lambda *_args: True)
    with pytest.raises(RuntimeError, match="still shutting down"):
        desktop.stop_service(8000, wait=0)


def test_unresponsive_managed_service_is_not_force_stopped(home, monkeypatch):
    paths = desktop.AppPaths.for_user()
    paths.unit.parent.mkdir(parents=True)
    paths.unit.write_text("existing service --port 8123\n")
    monkeypatch.setattr(desktop, "has_systemd", lambda: True)
    monkeypatch.setattr(desktop, "systemctl", lambda *args: subprocess.CompletedProcess(args, 0, "active\n", ""))
    with pytest.raises(RuntimeError, match="did not answer"):
        desktop.stop_service(8000)
    assert paths.unit.exists()


def test_terminal_stop_reports_busy_without_claiming_success(home, monkeypatch):
    from typer.testing import CliRunner

    from granum.cli import main

    monkeypatch.setattr(desktop, "stop_service", lambda _: (_ for _ in ()).throw(RuntimeError("Training is still running")))
    result = CliRunner().invoke(main.app, ["--no-config-file", "app", "stop"])
    assert result.exit_code == 1 and "Training is still running" in result.output
    assert "engine is stopped" not in result.output
