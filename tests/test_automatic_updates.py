from pathlib import Path
from unittest.mock import Mock
import subprocess

import pytest


@pytest.fixture
def auto(tmp_path, monkeypatch):
    app = Path(__file__).resolve().parents[1] / "applications/acoros-software-center"
    monkeypatch.syspath_prepend(str(app))
    from acoros_store import automatic as auto
    for name in ("POLICY", "STATE", "STAMP"):
        monkeypatch.setattr(auto, name, tmp_path / name)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(auto.os, "geteuid", lambda: 0)
    monkeypatch.setattr(auto, "allowed_session", lambda: True)
    monkeypatch.setattr(auto, "command", Mock(side_effect=AssertionError("Unexpected package command")))
    return auto


def test_no_updates_without_explicit_opt_in(auto):
    auto.tick(auto.SYSTEM)
    assert not auto.STATE.exists()
    assert not any(auto.flag(scope).exists() for scope in (*auto.SYSTEM, auto.USER))


def test_live_session_and_disable(auto, monkeypatch):
    auto.set_enabled("apt", True)
    monkeypatch.setattr(auto, "allowed_session", lambda: False)
    auto.tick(auto.SYSTEM)
    with pytest.raises(RuntimeError):
        auto.set_enabled("flatpak-system", True)
    auto.set_enabled("apt", False)
    assert not auto.flag("apt").exists()


def test_daily_cadence_and_scope_isolation(auto, monkeypatch):
    install = Mock(return_value="completed")
    monkeypatch.setattr(auto, "install", install)
    auto.set_enabled("apt", True)
    auto.tick(auto.SYSTEM)
    auto.tick(auto.SYSTEM)
    install.assert_called_once_with("apt")
    now = auto.last_attempt("apt")["time"]
    monkeypatch.setattr(auto.time, "time", lambda: now + auto.DAY)
    auto.tick(auto.SYSTEM)
    assert install.call_count == 2
    auto.set_enabled("apt", False)
    monkeypatch.setattr(auto.time, "time", lambda: now + auto.DAY * 2)
    auto.tick(auto.SYSTEM)
    assert install.call_count == 2


def test_interrupted_job_never_replayed(auto):
    auto.set_enabled("apt", True)
    auto.STATE.mkdir()
    auto.save("apt", "running")
    auto.tick(auto.SYSTEM)
    assert auto.last_attempt("apt")["status"] == "interrupted"
    auto.tick(auto.SYSTEM)


@pytest.mark.parametrize("reason", ["changed", "removal", "disabled", "snapshot", "external", "success"])
def test_apt_safeguards(auto, monkeypatch, reason):
    auto.set_enabled("apt", True)
    plan = "Remv desktop" if reason == "removal" else "Inst demo [1] (2 example)"
    auto.command.side_effect = ["ACTIVE='1'" if reason == "external" else "", "", plan,
                                "Inst different" if reason == "changed" else plan, ""]
    def protect(paths):
        assert paths == auto.snapshots.APT_PATHS
        if reason == "snapshot":
            raise subprocess.CalledProcessError(1, "snapper")
        if reason == "disabled":
            auto.set_enabled("apt", False)
    monkeypatch.setattr(auto, "protect", protect)
    auto.tick(auto.SYSTEM)
    writes = [c.args for c in auto.command.call_args_list if "-y" in c.args]
    if reason == "success":
        assert len(writes) == 1 and "--no-remove" in writes[0]
        assert auto.last_attempt("apt")["status"] == "completed"
    else:
        assert not writes
        assert auto.last_attempt("apt")["status"] in ("failed", "deferred", "external-policy")


@pytest.mark.parametrize("personal", [True, False])
def test_flatpak_identity(auto, monkeypatch, personal):
    scope = auto.USER if personal else "flatpak-system"
    monkeypatch.setattr(auto, "protect", Mock())
    auto.command.side_effect = ["app/org.example.App/x86_64/stable", ""]
    auto.set_enabled(scope, True)
    monkeypatch.setattr(auto.os, "geteuid", lambda: 1000 if personal else 0)
    with pytest.raises(PermissionError):
        auto.tick(auto.SYSTEM if personal else (auto.USER,))
    auto.tick((auto.USER,) if personal else auto.SYSTEM)
    assert auto.command.call_args.args == (
        auto.FLATPAK, "update", "--user" if personal else "--system", "--noninteractive", "--assumeyes"
    )


def test_policy_requires_separate_authorization(auto):
    pytest.importorskip("gi.repository.Gio")
    from acoros_store import update_service
    service = update_service.Service()
    bus = Mock()
    invocation = Mock()
    for allowed in (False, True):
        service.handle(bus, ":1.5", update_service.PATH, update_service.NAME, "SetAutomatic",
                       update_service.GLib.Variant("(sb)", ("apt", True)), invocation)
        args = bus.call.call_args.args
        assert args[4].unpack()[1] == "org.acoros.updates.configure"
        bus.call_finish.return_value = update_service.GLib.Variant("((bba{ss}))", ((allowed, False, {}),))
        args[-2](bus, None, args[-1])
        assert auto.flag("apt").exists() == allowed
    service.handle(bus, ":1.5", update_service.PATH, update_service.NAME, "SetAutomatic",
                   update_service.GLib.Variant("(sb)", (auto.USER, True)), invocation)
    assert invocation.return_dbus_error.call_args.args[0].endswith(".Invalid")
    assert not auto.flag(auto.USER).exists()
