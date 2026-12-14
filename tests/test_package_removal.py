from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def removal(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "applications/acoros-software-center"))
    monkeypatch.setattr("builtins._", str, raising=False)
    from acoros_store.core import removal

    return removal


def test_apt_hook_matches_architecture_and_rejects_extra_actions():
    path = ROOT / "applications/acoros-software-center/bin/acoros-apt-remove-plan"
    loader = SourceFileLoader("acoros_apt_remove_plan_test", str(path))
    helper = module_from_spec(spec_from_loader(loader.name, loader))
    loader.exec_module(helper)

    header = ["VERSION 3\n", "APT::Get::Assume-Yes=1\n", "\n"]
    remove = "example 1 amd64 none > - - none **REMOVE**\n"
    install = "demo 1 amd64 none < 2 amd64 none /tmp/demo.deb\n"
    mixed = header + [remove, install, install.replace("/tmp/demo.deb", "**CONFIGURE**")]
    assert helper.matches_plan(iter(mixed), {"example:amd64"}, upgrade=True)
    assert not helper.matches_plan(iter(mixed), {"example:amd64"})
    assert not helper.matches_plan(iter(mixed + [remove.replace("example ", "extra ")]),
                                   {"example:amd64"}, upgrade=True)
    assert helper.matches_plan(iter(header + [remove]), {"example:amd64"})
    assert not helper.matches_plan(iter(header + [remove]), {"example:i386"})
    assert not helper.matches_plan(iter(header + [remove, remove.replace("example ", "dependent ")]), {"example:amd64"})
    assert not helper.matches_plan(iter(header + [remove.replace("**REMOVE**", "**CONFIGURE**")]), {"example:amd64"})


def test_apt_plan_shows_dependents_and_protects_system_packages(removal, monkeypatch):
    monkeypatch.setattr(removal, "_read_command", lambda *args: (
        "amd64\n" if "--print-architecture" in args else "Remv example [1]\nRemv dependent [1]\n"
    ))
    dpkg = {"example:amd64": False, "dependent:all": False}
    monkeypatch.setattr(removal, "_dpkg_inventory", lambda: dpkg)
    assert removal._apt_removals(["example"]) == ("dependent:all", "example:amd64")
    dpkg["dependent:all"] = True
    with pytest.raises(RuntimeError, match="protected system package"):
        removal._apt_removals(["example"])


def test_updated_plan_is_rejected_before_snapshot_or_removal(removal, monkeypatch):
    approved = removal.RemovalPlan((("example", "apt"),), ("example",), ("example:amd64",), ())
    changed = removal.RemovalPlan(
        approved.selection, approved.apt_targets, ("dependent:amd64", "example:amd64"), (),
    )
    monkeypatch.setattr(removal, "plan_removal", lambda *args: changed)
    snapshot = Mock()
    monkeypatch.setattr(removal.snapshots, "before_package_change", snapshot)
    catalog = Mock(backends={"apt": Mock()})
    completed, error = removal.remove_selection(catalog, approved, Mock())
    assert completed == set()
    assert "plan changed" in str(error)
    snapshot.assert_not_called()
    assert not catalog.backends["apt"].remove_reviewed_packages.called


def test_apt_partial_removal_reconciles_approved_dependents(removal, monkeypatch):
    plan = removal.RemovalPlan(
        (("example", "apt"),), ("example",), ("dependent:amd64", "example:amd64"), (),
    )
    apt = Mock(last_operation_output="dpkg reported an error")
    apt.remove_reviewed_packages.return_value = False
    catalog = Mock(backends={"apt": apt})
    monkeypatch.setattr(removal, "plan_removal", lambda *args: plan)
    monkeypatch.setattr(removal, "_dpkg_inventory", lambda: {"example:amd64": False})
    monkeypatch.setattr(removal.snapshots, "before_package_change", Mock())
    completed, error = removal.remove_selection(catalog, plan, Mock())
    assert completed == set()
    assert "dpkg reported" in str(error)
    assert ("dependent", False, "apt") in [call.args for call in catalog.set_installed.call_args_list]
    assert not any(call.args[0] == "example" for call in catalog.set_installed.call_args_list)


def test_flatpak_removes_reviewed_refs_from_only_the_selected_scope(removal, monkeypatch):
    app_id = "org.example.App"
    refs = {f"app/{app_id}/x86_64/stable", f"app/{app_id}/x86_64/beta"}
    flatpak = Mock()
    flatpak.installed_app_refs.side_effect = [refs, refs, set()]
    flatpak.remove_app_refs.return_value = True
    installations = {("system", app_id): {"version": "1", "remote": "office"}}
    flatpak.installed_applications.return_value = installations
    catalog = Mock(backends={"flatpak": flatpak})
    catalog.package.return_value = SimpleNamespace(is_installed=True, custom_data={"installation": "user"})
    snapshot = Mock()
    monkeypatch.setattr(removal.snapshots, "before_package_change", snapshot)
    plan = removal.plan_removal(catalog, [(app_id, "flatpak")])
    assert plan.flatpak_groups == (("user", tuple(sorted(refs))),)
    progress = Mock()
    completed, error = removal.remove_selection(catalog, plan, progress)
    assert completed == {(app_id, "flatpak")} and error is None
    flatpak.remove_app_refs.assert_called_once_with(sorted(refs), scope="user", progress_callback=progress)
    catalog.reconcile_flatpak_removal.assert_called_once_with(app_id, installations)
    assert snapshot.call_args.args[0] == (removal.snapshots.flatpak_path("user"),)


def test_autoremove_empty_and_unexpected_actions(removal, monkeypatch):
    read = Mock(return_value="0 to remove")
    monkeypatch.setattr(removal, "_read_command", read)
    assert removal.plan_autoremove() == ()
    assert read.call_args.args[-1] == "autoremove"
    assert "--simulate" in read.call_args.args
    assert "--no-purge" in read.call_args.args
    assert "--no-auto-remove" not in read.call_args.args
    for action in ("Inst", "Purg", "Conf"):
        read.return_value = f"{action} other\nRemv unused [1]"
        with pytest.raises(RuntimeError, match="additional changes"):
            removal.plan_autoremove()


def test_autoremove_rechecks_before_snapshot_and_authorization(removal, monkeypatch):
    snapshot = Mock()
    monkeypatch.setattr(removal.snapshots, "is_live_session", lambda: False)
    monkeypatch.setattr(removal.snapshots, "before_package_change", snapshot)
    monkeypatch.setattr(removal, "plan_autoremove", lambda: ("other:amd64",))
    apt = Mock()
    catalog = Mock(backends={"apt": apt})
    with pytest.raises(RuntimeError, match="plan changed"):
        removal.autoremove(catalog, ("unused:amd64",), Mock())
    snapshot.assert_not_called()
    apt.remove_reviewed_packages.assert_not_called()


def test_autoremove_checks_exact_instances_and_snapshot(removal, monkeypatch):
    plan = ("libdemo:i386", "unused:all")
    monkeypatch.setattr(removal.snapshots, "is_live_session", lambda: False)
    monkeypatch.setattr(removal, "_read_command", lambda *args: (
        "amd64" if "--print-architecture" in args else "Remv unused [1]\nRemv libdemo:i386 [1]"
    ))
    inventory = {"libdemo:amd64": False, "libdemo:i386": False, "unused:all": True}
    monkeypatch.setattr(removal, "_dpkg_inventory", lambda: inventory.copy())
    with pytest.raises(RuntimeError, match="protected"):
        removal.plan_autoremove()
    inventory["unused:all"] = False
    assert removal.plan_autoremove() == plan
    snapshot = Mock(side_effect=RuntimeError("snapshot failed"))
    monkeypatch.setattr(removal.snapshots, "before_package_change", snapshot)
    apt = Mock()
    catalog = Mock(backends={"apt": apt})
    with pytest.raises(RuntimeError, match="snapshot failed"):
        removal.autoremove(catalog, plan, Mock())
    apt.remove_reviewed_packages.assert_not_called()
    snapshot.side_effect = None
    def apply(targets, approved, **kwargs):
        assert not targets and approved == plan and kwargs["autoremove"]
        for key in approved:
            del inventory[key]
        return True
    apt.remove_reviewed_packages.side_effect = apply
    removal.autoremove(catalog, plan, Mock())
    catalog.set_installed.assert_any_call("unused", False, "apt")
    assert not any(c.args[0] == "libdemo" for c in catalog.set_installed.call_args_list)


def test_native_autoremove_uses_transaction_verifier(removal, monkeypatch):
    from acoros_store.core import AptBackend
    backend = AptBackend()
    backend._run_privileged = Mock(return_value=(True, ""))
    monkeypatch.setattr(removal.os, "access", lambda *args: True)
    assert backend.remove_reviewed_packages((), ("example:all",), autoremove=True)
    args = backend._run_privileged.call_args.args
    assert args[-1] == "autoremove"
    assert "--no-purge" in args and "--no-auto-remove" not in args
    assert any("Pre-Install-Pkgs::=" in arg and arg.endswith(" example:all") for arg in args)
    assert backend.remove_reviewed_packages(("example",), ("example:all",))
    args = backend._run_privileged.call_args.args
    assert "--no-auto-remove" in args and args[-3:] == ("remove", "--", "example")


def test_dist_upgrade_removals_need_explicit_approval(removal, monkeypatch):
    from acoros_store.core import apt_backend

    def read(*args):
        if args[0] == "/usr/bin/dpkg":
            return "amd64"
        assert "--simulate" in args and "dist-upgrade" in args
        return "Inst new-codec (2.0)\nRemv old-codec [1.0]\nConf new-codec (2.0)"

    monkeypatch.setattr(removal, "_read_command", read)
    monkeypatch.setattr(removal, "_dpkg_inventory", lambda: {"old-codec:amd64": False})
    plan = removal.plan_dist_upgrade()
    assert plan == ("old-codec:amd64",)
    apt = apt_backend.AptBackend()
    apt._run_privileged = Mock(return_value=(True, ""))
    assert apt.update_all()
    assert "--no-remove" in apt._run_privileged.call_args.args
    monkeypatch.setattr(apt_backend.os, "access", lambda *args: True)
    assert apt.update_all(approved=plan)
    args = apt._run_privileged.call_args.args
    assert "dist-upgrade" in args and "--no-remove" not in args
    assert any(arg.endswith("--dist-upgrade old-codec:amd64") for arg in args)
    monkeypatch.setattr(removal, "_dpkg_inventory", lambda: {"old-codec:amd64": True})
    with pytest.raises(RuntimeError, match="protected"):
        removal.plan_dist_upgrade()
