from pathlib import Path
from unittest.mock import Mock
import json
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def service(monkeypatch, tmp_path):
    pytest.importorskip("gi.repository.Gio")
    monkeypatch.syspath_prepend(str(ROOT / "applications/acoros-software-center"))
    from acoros_store import update_service
    monkeypatch.setattr(update_service, "STAMP", tmp_path / "stamp")
    return update_service


def test_policy_and_activation_files():
    files = json.loads((ROOT / "configs/base_customizations.json").read_text())["custom_files"]
    paths = {Path(f["destination"]).suffix: ROOT / f["source"] for f in files
             if "/dbus-1/" in f["source"] or "/polkit-1/" in f["source"]}
    action = ET.parse(paths[".policy"]).find("action")
    assert action.get("id") == "org.acoros.updates.refresh"
    assert action.findtext("defaults/allow_active") == "auth_admin"
    assert action.findtext("defaults/allow_inactive") == "no"
    assert action.findtext("defaults/allow_any") == "no"
    assert ET.parse(paths[".conf"]).find("policy[@user='root']/allow").get("own") == "org.acoros.Updates1"
    assert "Exec=/usr/bin/python3 -I /usr/lib/acoros-software-center/acoros_store/update_service.py" in paths[".service"].read_text()


def test_only_success_sets_stamp(service, monkeypatch):
    run = Mock(return_value=(False, "failed"))
    monkeypatch.setattr(service, "run_process", run)
    assert service.refresh() == "failed"
    assert not service.STAMP.exists()
    run.side_effect = OSError("apt-get")
    assert service.refresh() == "failed"
    assert not service.STAMP.exists()
    run.side_effect = None
    run.return_value = (True, "")
    assert service.refresh() == "succeeded"
    assert service.STAMP.exists()
    assert run.call_args.args[0] == ["/usr/bin/apt-get", "--error-on=any", "update"]
    assert "APT_CONFIG" not in run.call_args.kwargs["env"]


def test_authorization_and_join(service, monkeypatch):
    daemon = service.Service()
    thread = Mock()
    monkeypatch.setattr(service.threading, "Thread", thread)
    bus = Mock()

    def request(sender, allow):
        invocation = Mock()
        daemon.handle(bus, sender, service.PATH, service.NAME, "RequestRefresh", None, invocation)
        args = bus.call.call_args.args
        assert args[4].unpack() == (("system-bus-name", {"name": sender}), "org.acoros.updates.refresh", {}, 1, "")
        bus.call_finish.return_value = service.GLib.Variant("((bba{ss}))", ((allow, False, {}),))
        args[-2](bus, None, args[-1])
        return invocation

    request(":1.2", False).return_dbus_error.assert_called_once()
    thread.assert_not_called()
    first = request(":1.3", True).return_value.call_args.args[0].unpack()
    second = request(":1.4", True).return_value.call_args.args[0].unpack()
    assert first == second == (daemon.current,)
    thread.return_value.start.assert_called_once()
    request(":1.5", False).return_dbus_error.assert_called_once()
    daemon.logs[first[0]].extend(["first", "second"])
    for sender in (":1.3", ":1.5"):
        invocation = Mock()
        daemon.handle(bus, sender, service.PATH, service.NAME, "GetOutput",
                      service.GLib.Variant("(su)", (first[0], 1)), invocation)
        if sender == ":1.3":
            assert invocation.return_value.call_args.args[0].unpack() == (["second"],)
        else:
            invocation.return_dbus_error.assert_called_once()
    daemon.finished("failed")
    assert daemon.jobs[first[0]] == "failed"
    assert request(":1.3", True).return_value.call_args.args[0].unpack() != first


def test_cli_denied_does_not_run_check(service, monkeypatch, capsys):
    from acoros_store import update_agent
    from acoros_store.core import refresh_client
    monkeypatch.setattr(update_agent, "setup_gettext", lambda: None)
    monkeypatch.setattr(refresh_client, "request_refresh", lambda: "denied")
    monkeypatch.setattr(update_agent, "check_updates", Mock(side_effect=AssertionError))
    monkeypatch.setattr("sys.argv", ["acoros-updates", "--refresh"])
    assert update_agent.main() == 2
    assert json.loads(capsys.readouterr().out) == {"refresh": "denied"}


@pytest.mark.parametrize("state", ["denied", "unavailable", "failed", "succeeded"])
def test_store_never_falls_back_after_service_request(service, monkeypatch, state):
    from acoros_store.core import apt_backend, refresh_client
    backend = apt_backend.AptBackend()
    backend._run_privileged = Mock(side_effect=AssertionError)
    backend.refresh_cache = Mock()
    monkeypatch.setattr(apt_backend.os.path, "isfile", lambda path: True)
    monkeypatch.setattr(refresh_client, "request_refresh", lambda: state)
    assert backend.refresh_repositories() == (state == "succeeded")
    assert backend.refresh_cache.called == (state == "succeeded")
    backend._run_privileged.assert_not_called()


def test_scheduled_refresh_policy_is_local_and_noninteractive(service, monkeypatch):
    path = ROOT / "applications/acoros-software-center/share/polkit-1/actions/org.acoros.updates.policy"
    action = ET.parse(path).find("action[@id='org.acoros.updates.scheduled-refresh']")
    assert action.findtext("defaults/allow_active") == "yes"
    assert action.findtext("defaults/allow_any") == action.findtext("defaults/allow_inactive") == "no"
    daemon = service.Service()
    bus = Mock()
    thread = Mock()
    monkeypatch.setattr(service.threading, "Thread", thread)
    for sender, allowed in ((":1.2", False), (":1.3", True), (":1.4", True)):
        invocation = Mock()
        daemon.handle(bus, sender, service.PATH, service.NAME, "ScheduledRefresh", None, invocation)
        args = bus.call.call_args.args
        assert args[4].unpack() == (("system-bus-name", {"name": sender}), action.get("id"), {}, 0, "")
        bus.call_finish.return_value = service.GLib.Variant("((bba{ss}))", ((allowed, False, {}),))
        args[-2](bus, None, args[-1])
        if allowed:
            assert invocation.return_value.call_args.args[0].unpack() == (daemon.current,)
        else:
            thread.assert_not_called()
            invocation.return_dbus_error.assert_called_once()
    thread.return_value.start.assert_called_once()
    assert thread.call_args.kwargs["args"] == (True,)
    read = Mock()
    daemon.handle(bus, sender, service.PATH, service.NAME, "GetOutput",
                  service.GLib.Variant("(su)", (daemon.current, 0)), read)
    read.return_dbus_error.assert_called_once()


def test_background_offline_backoff_and_reuse(service, monkeypatch, tmp_path):
    monkeypatch.setattr(service, "ATTEMPT", tmp_path / "attempt")
    monitor = Mock()
    monkeypatch.setattr(service.Gio.NetworkMonitor, "get_default", lambda: monitor)
    monitor.get_network_available.return_value = False
    run = Mock(return_value=(True, ""))
    monkeypatch.setattr(service, "run_process", run)
    assert service.scheduled_refresh() == "offline"
    assert not service.STAMP.exists()
    monitor.get_network_available.return_value = True
    assert service.scheduled_refresh() == "deferred"
    run.assert_not_called()
    service.ATTEMPT.unlink()
    assert service.scheduled_refresh() == "succeeded"
    assert service.scheduled_refresh() == "succeeded"
    run.assert_called_once()
    assert run.call_args.args[0] == ["/usr/bin/apt-get", "--error-on=any", "update"]


@pytest.mark.parametrize("outcome", ["succeeded", "denied", "failed", "offline", "unavailable", "disabled"])
def test_scheduled_agent(service, monkeypatch, tmp_path, outcome):
    from acoros_store import update_agent as agent
    from acoros_store.core import refresh_client, update_history
    from acoros_store.core.updates import UpdateResult

    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setattr(agent, "setup_gettext", lambda: None)
    monkeypatch.setattr(agent, "check_interval", lambda: 0 if outcome == "disabled" else 60)
    monkeypatch.setattr("sys.argv", ["acoros-updates", "--scheduled"])
    calls = []
    def request(*, scheduled):
        assert scheduled
        calls.append("refresh")
        return outcome
    monkeypatch.setattr(refresh_client, "request_refresh", request)
    monkeypatch.setattr(agent, "AptBackend", Mock())
    monkeypatch.setattr(agent, "FlatpakBackend", Mock())
    def check(apt, flatpak):
        assert apt is not None and flatpak is not None
        calls.append("check")
        return (UpdateResult("apt"), UpdateResult("flatpak:user"))
    monkeypatch.setattr(agent, "check_updates", check)
    code = agent.main()
    if outcome == "disabled":
        assert code == 0 and not calls and not update_history.history()
    elif outcome == "succeeded":
        assert code == 0 and calls == ["refresh", "check"]
        assert update_history.history()[0]["complete"]
    else:
        latest = update_history.history()[0]
        assert code == 1 and calls == ["refresh"]
        assert latest["refresh_error"] == outcome and latest["sources"]["apt"] is None
        assert not update_history.claim_notification(latest)
        assert not update_history.due(latest, 60)


def test_startup_refresh_uses_background_authorization(service, monkeypatch, tmp_path):
    from acoros_store.catalog import PackageCatalog
    from acoros_store.core import apt_backend, refresh_client

    catalog = PackageCatalog(tmp_path / "catalog.sqlite")
    apt = catalog.backends["apt"]
    apt.refresh_cache = Mock()
    apt._run_privileged = Mock(side_effect=AssertionError)
    flatpak = Mock()
    catalog.backends["flatpak"] = flatpak
    monkeypatch.setattr(apt_backend.os.path, "isfile", lambda path: True)
    request = Mock(return_value="succeeded")
    monkeypatch.setattr(refresh_client, "request_refresh", request)
    catalog.refresh_sources(background=True, reindex=False)
    request.assert_called_once_with(scheduled=True)
    flatpak.refresh_sources.assert_called_once()
    request.reset_mock()
    catalog.refresh_sources(reindex=False)
    request.assert_called_once_with()


def test_manual_check_forwards_apt_output_before_failure(service, monkeypatch):
    from acoros_store.core import apt_backend, refresh_client

    backend = apt_backend.AptBackend()
    monkeypatch.setattr(apt_backend.os.path, "isfile", lambda path: True)
    def refresh(*, output_callback):
        output_callback("Hit:1 example")
        output_callback("Failed to fetch index")
        return "failed"

    monkeypatch.setattr(refresh_client, "request_refresh", refresh)
    lines = []
    assert not backend.refresh_repositories(lambda _, line: lines.append(line))
    assert lines[:3] == ["$ apt-get --error-on=any update", "Hit:1 example", "Failed to fetch index"]
