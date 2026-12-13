from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / "applications/acoros-software-center"))
    from acoros_store import catalog

    monkeypatch.setattr(catalog.FlatpakBackend, "is_available", staticmethod(lambda: False))
    return catalog


def test_apt_only_needs_no_refresh(store):
    apt = Mock()
    apt.check_updates.return_value = []
    result, = store.update_service.check_updates(apt)
    assert (result.source, result.count, result.error) == ("apt", 0, None)
    apt.refresh_repositories.assert_not_called()
    apt.update_all.assert_not_called()


def test_independent_failures_and_empty_scope(store):
    apt = Mock()
    apt.check_updates.side_effect = RuntimeError("APT unavailable")
    flatpak = store.FlatpakBackend()

    def query(args, *, strict=False, **kwargs):
        assert strict
        if "--user" in args:
            return []
        if args[0] == "list":
            return ["org.example.App\tExample\t1\tflathub"]
        raise RuntimeError("offline")

    flatpak._query = query
    results = store.update_service.check_updates(apt, flatpak)
    assert [(r.source, r.count, r.error) for r in results] == [
        ("apt", None, "APT unavailable"),
        ("flatpak:system", None, "offline"),
        ("flatpak:user", 0, None),
    ]


def test_scopes_are_distinct_but_catalog_groups_apps(store, tmp_path):
    catalog = store.PackageCatalog(tmp_path / "packages.db")
    apt = Mock()
    apt.check_updates.return_value = [store.Package(name="example", backend_id="apt")]
    flatpak = store.FlatpakBackend()
    flatpak._query = lambda args, **kw: ["org.example.App\tExample\t1\tflathub"]
    catalog.backends = {"apt": apt, "flatpak": flatpak}
    results = store.update_service.check_updates(apt, flatpak)
    assert [r.packages[0].custom_data["installation"] for r in results[1:]] == ["system", "user"]
    assert catalog.check_updates() == 2
    flatpak._query = Mock(side_effect=RuntimeError("offline"))
    apt.check_updates.return_value = []
    with pytest.raises(RuntimeError, match="flatpak:user: offline"):
        catalog.check_updates()
    assert catalog.available_update_count() == 2


def test_history_is_bounded_private_and_counts_catalog_rows(store):
    from acoros_store.core import update_history as state

    result = store.update_service.UpdateResult
    package = store.Package(name="example", backend_id="apt")
    for _ in range(state.LIMIT + 1):
        state.record((result("apt", (package, package)),))
    state.record((result("apt", error="private remote URL"),))
    entries = state.history()
    assert len(entries) == state.LIMIT
    assert entries[1]["available"] == entries[1]["sources"]["apt"] == 1
    assert entries[0]["sources"] == {"apt": None}
    assert not entries[0]["complete"]
    assert "private remote" not in str(entries)
    assert not state.claim_notification(entries[0])


def test_notification_changes_and_reset(store, monkeypatch):
    from acoros_store.core import update_history as state

    monkeypatch.setattr(state, "apt_refresh_time", lambda: int(state.time.time()))
    result = store.update_service.UpdateResult

    def available(version):
        return state.record((result("apt", (store.Package(name="demo", version=version),)),))

    assert state.claim_notification(available("1"))
    assert not state.claim_notification(available("1"))
    assert state.claim_notification(available("2"))
    assert state.claim_notification(state.record((result("apt"),)))
    assert not state.claim_notification(state.record((result("apt"),)))
    assert state.claim_notification(available("2"))


def test_no_success_notification_on_stale_or_failed_checks(store, monkeypatch):
    from acoros_store.core import update_history as state

    result = store.update_service.UpdateResult
    for stamp in (None, state.time.time() - state.DAY, state.time.time() + 3600):
        monkeypatch.setattr(state, "apt_refresh_time", lambda: stamp)
        assert not state.claim_notification(state.record((result("apt"),)))
    monkeypatch.setattr(state, "apt_refresh_time", lambda: int(state.time.time()))
    assert not state.claim_notification(state.record((result("apt"), result("flatpak:user", error="offline"))))
    latest = state.record((result("apt"),))
    assert state.claim_notification(latest)
    state.retry_notification(latest)
    assert state.claim_notification(latest)


def test_local_recount_does_not_delay_scheduled_refresh(store, monkeypatch):
    from acoros_store.core import update_history as state

    monkeypatch.setattr(state, "apt_refresh_time", lambda: 100)
    monkeypatch.setattr(state.time, "time", lambda: 3700)
    result = store.update_service.UpdateResult
    assert state.due(state.record((result("apt"),)), 60)
    assert not state.due(state.record((result("apt", error="offline"),)), 60)


def test_daily_check_retry_and_apt_stamp(store, monkeypatch, tmp_path):
    from acoros_store.core import update_history as state

    stamp = tmp_path / "stamp"
    monkeypatch.setattr(state, "APT_STAMP", stamp)
    monkeypatch.setattr(state, "ACOROS_STAMP", tmp_path / "acoros-stamp")
    result = store.update_service.UpdateResult
    assert state.due(None)
    success = state.record((result("apt"),))
    failed = state.record((result("apt", error="offline"),))
    assert not state.due(success)
    stamp.touch()
    assert state.due(success)
    success = state.record((result("apt"),))
    assert not state.due(success)
    assert not state.due(failed)
    monkeypatch.setattr(state.time, "time", lambda: success["checked_at"] + state.RETRY)
    assert state.due(failed)
    assert not state.due(success)
    monkeypatch.setattr(state.time, "time", lambda: success["checked_at"] + state.DAY)
    assert state.due(success)
    assert not state.claim_notification(success)


def test_cli_status_never_runs_checks(store, monkeypatch, capsys):
    import json
    from acoros_store import update_agent

    monkeypatch.setattr(update_agent, "setup_gettext", lambda: None)
    monkeypatch.setattr(update_agent, "check_updates", Mock(side_effect=AssertionError))
    monkeypatch.setattr("sys.argv", ["acoros-updates", "--status"])
    assert update_agent.main() == 0
    assert json.loads(capsys.readouterr().out) == {"latest": None, "check_due": True, "interval_minutes": 1440}


@pytest.mark.parametrize("minutes", [30, 60, 180, 360, 720, 1440, 2880, 10080])
def test_configured_check_deadline(store, monkeypatch, minutes):
    import json
    from acoros_store.core import update_history as state

    path = state.settings_path()
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"version": 1, "values": {state.INTERVAL_KEY: minutes}}))
    monkeypatch.setattr(state, "apt_refresh_time", lambda: None)
    for complete, delay in [(True, minutes * 60), (False, min(minutes * 60, state.RETRY))]:
        report = {"complete": complete, "checked_at": 100}
        monkeypatch.setattr(state.time, "time", lambda: 99 + delay)
        assert not state.due(report)
        monkeypatch.setattr(state.time, "time", lambda: 100 + delay)
        assert state.due(report)


def test_disable_and_change_interval_without_restart(store, monkeypatch):
    import json
    from acoros_store.core import update_history as state

    path = state.settings_path()
    path.parent.mkdir(parents=True)
    monkeypatch.setattr(state, "apt_refresh_time", lambda: 10)
    monkeypatch.setattr(state.time, "time", lambda: 7200)
    report = {"complete": True, "checked_at": 100, "apt_refreshed_at": 10}
    assert not state.due(report)
    for minutes in (60, 0, 360):
        path.write_text(json.dumps({"version": 1, "values": {state.INTERVAL_KEY: minutes}}))
        assert state.due(report) == (minutes == 60)
        assert state.due(None) == bool(minutes)
    for bad in (False, -1, 123, "60", None):
        path.write_text(json.dumps({"version": 1, "values": {state.INTERVAL_KEY: bad}}))
        assert state.check_interval() == 1440
    path.write_text("{")
    assert state.check_interval() == 1440
