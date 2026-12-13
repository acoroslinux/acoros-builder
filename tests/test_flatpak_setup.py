from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "applications/acoros-software-center"))
    monkeypatch.setattr("builtins._", str, raising=False)
    from acoros_store import flatpak_setup

    return flatpak_setup


def test_single_authorization_with_snapshot_maintenance(setup, monkeypatch, tmp_path):
    from acoros_store.core import privilege

    snapshots = setup.snapshots
    monkeypatch.setattr(snapshots, "installed_on_btrfs", lambda: True)
    monkeypatch.setattr(snapshots, "_btrfs_subvolume", lambda path: Path("/"))
    monkeypatch.setattr(snapshots, "configured", lambda volume: True)
    for name in ("SNAPPER", "RECOVERY_HELPER"):
        executable = tmp_path / getattr(snapshots, name).name
        executable.touch()
        monkeypatch.setattr(snapshots, name, executable)
    monkeypatch.setattr(privilege.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(privilege.os, "geteuid", lambda: 1000)
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if command[0] == "/usr/bin/pkexec":
            with monkeypatch.context() as root:
                root.setattr(privilege.os, "geteuid", lambda: 0)
                setup.install()
        return True, "12"

    monkeypatch.setattr(privilege, "run_process", run)
    monkeypatch.setattr(setup.subprocess, "run", run)
    catalog = Mock(backends={"flatpak": Mock()})
    setup.request_setup(catalog, Mock())
    assert [Path(cmd[0]).name for cmd in commands] == [
        "pkexec", "snapper", "acoros-snapshot-recovery", "apt-get", "flatpak",
    ]
    assert "create" in commands[1] and "maintain" in commands[2]
    assert commands[3][-2:] == ["--no-remove", "flatpak"]
    assert commands[4][1:4] == ["remote-add", "--system", "--if-not-exists"]
    catalog.refresh_flatpak.assert_called_once_with()


def test_failed_snapshot_stops_install(setup, monkeypatch):
    monkeypatch.setattr(setup.snapshots, "before_package_change", Mock(side_effect=RuntimeError("snapshot failed")))
    run = Mock()
    monkeypatch.setattr(setup.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="snapshot failed"):
        setup.install()
    run.assert_not_called()


def test_setup_failure_rescans_backend_without_retry(setup, monkeypatch):
    authorize = Mock(return_value=(False, "remote unavailable"))
    monkeypatch.setattr(setup, "run_privileged", authorize)
    catalog = Mock()
    with pytest.raises(RuntimeError, match="remote unavailable"):
        setup.request_setup(catalog, Mock())
    authorize.assert_called_once()
    catalog.sync_backends.assert_called_once_with()
    catalog.refresh_flatpak.assert_not_called()
