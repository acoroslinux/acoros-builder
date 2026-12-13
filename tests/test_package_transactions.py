from pathlib import Path
import shutil
import subprocess
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def transactions(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "applications/acoros-software-center"))
    monkeypatch.setattr("builtins._", str, raising=False)
    from acoros_store import apt_transaction

    return apt_transaction


@pytest.mark.parametrize("names", [[], ["--allow-downgrades"], ["./app.deb"], ["app=1"], ["app", "-o"]])
def test_invalid_apt_targets_fail_before_authorization(transactions, monkeypatch, names):
    authorize = Mock()
    monkeypatch.setattr(transactions, "run_privileged", authorize)
    with pytest.raises(ValueError):
        transactions.request("install", names, Mock())
    authorize.assert_not_called()


def test_selection_has_one_authorization_and_snapshot_phase(transactions, monkeypatch):
    from acoros_store import batch_install

    events = []

    def authorize(args, **kwargs):
        events.append("authorize")
        transactions.execute(args[4], args[5:])
        return True, ""

    monkeypatch.setattr(transactions, "run_privileged", authorize)
    monkeypatch.setattr(transactions.snapshots, "before_package_change", lambda *args: events.append("protect"))
    monkeypatch.setattr(transactions.subprocess, "run", lambda command, **kw: events.append(command))
    monkeypatch.setattr(batch_install, "simulate_install", lambda names: [])
    catalog = Mock(backends={"apt": Mock()})
    catalog.package.return_value.is_installed = False
    selection = (("bash", "apt"), ("zip", "apt"))
    assert batch_install.install_selection(catalog, selection, Mock()) == (set(selection), None)
    assert events == ["authorize", "protect", ["/usr/bin/apt-get", "install", "-y", "--no-remove", "--", "bash", "zip"]]


def test_snapshot_failure_blocks_apt(transactions, monkeypatch):
    monkeypatch.setattr(transactions.snapshots, "before_package_change", Mock(side_effect=RuntimeError("snapshot")))
    run = Mock()
    monkeypatch.setattr(transactions.subprocess, "run", run)
    with pytest.raises(RuntimeError, match="snapshot"):
        transactions.execute("update", ["bash"])
    run.assert_not_called()


def test_flatpak_cleanup_only_removes_reviewed_unused_runtime(transactions, tmp_path, monkeypatch):
    if not shutil.which("flatpak"):
        pytest.skip("Flatpak CLI unavailable")
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Flatpak", "1.0")
    except ValueError:
        pytest.skip("Flatpak introspection unavailable")
    # Keep libflatpak's cached user installation isolated from the test runner.
    import os
    import sys
    env = dict(os.environ, HOME=str(tmp_path), XDG_DATA_HOME=str(tmp_path / "data"),
               XDG_CONFIG_HOME=str(tmp_path / "config"), FLATPAK_USER_DIR=str(tmp_path / "data/flatpak"),
               PYTHONPATH=str(ROOT / "applications/acoros-software-center"))

    def flatpak(*args):
        subprocess.run(["flatpak", *args], env=env, cwd=tmp_path, check=True)

    (tmp_path / "fixture/usr").mkdir(parents=True)
    (tmp_path / "fixture/usr/example").write_text("test")
    for name in ("Unused", "Pinned"):
        (tmp_path / "fixture/metadata").write_text(f"[Runtime]\nname=org.acoros.{name}\n")
        flatpak("build-export", "--runtime", "--files=usr", "repo", "fixture", "stable")
    flatpak("remote-add", "--user", "--no-gpg-verify", "local", str(tmp_path / "repo"))
    flatpak("install", "--noninteractive", "--user", "--no-auto-pin", "local", "org.acoros.Unused")
    flatpak("install", "--noninteractive", "--user", "local", "org.acoros.Pinned")
    subprocess.run([sys.executable, "-c", """
from acoros_store.core import flatpak_cleanup as cleanup
from acoros_store.i18n import setup_gettext
setup_gettext('en')
cleanup.snapshots.is_live_session = lambda: False
protected = []
cleanup.snapshots.before_package_change = lambda paths, *args: protected.extend(paths)
plan = cleanup.plan("user")
assert len(plan) == 1 and plan[0].startswith("runtime/org.acoros.Unused/")
try:
    cleanup.remove("user", plan + ("runtime/org.acoros.Other/x86_64/stable",), print)
except RuntimeError:
    assert not protected
else:
    raise AssertionError("Stale plan accepted")
cleanup.remove("user", plan, print)
assert protected == [cleanup.snapshots.flatpak_path("user")]
assert not cleanup.plan("user")
assert [ref.get_name() for ref in cleanup.installation("user").list_installed_refs()] == ["org.acoros.Pinned"]
"""], env=env, cwd=tmp_path, check=True)
