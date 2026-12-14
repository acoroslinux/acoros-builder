# SPDX-License-Identifier: GPL-3.0-or-later
"""Review, validate and apply package removals."""

import builtins
from collections import defaultdict
from dataclasses import dataclass
import os
import re
import subprocess

from . import snapshots


PACKAGE_ARGUMENT = re.compile(r"[a-z0-9][a-z0-9+.-]+(?::[a-z0-9][a-z0-9-]*)?")
APT_AUTOREMOVE_OPTIONS = (
    "--no-purge", "-o", "APT::Get::allow-remove-essential=false",
    "-o", "APT::Get::allow-change-held-packages=false",
)
APT_REMOVE_OPTIONS = ("--no-auto-remove", *APT_AUTOREMOVE_OPTIONS)
ENV = {**os.environ, "LC_ALL": "C"}


def _(text):
    return builtins._(text)


@dataclass(frozen=True)
class RemovalPlan:
    selection: tuple[tuple[str, str], ...]
    apt_targets: tuple[str, ...]
    apt_removals: tuple[str, ...]
    flatpak_groups: tuple[tuple[str, tuple[str, ...]], ...]


def _read_command(*args):
    result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60, env=ENV)
    if result.returncode:
        raise RuntimeError(result.stdout.strip() or _("Could not read the package manager state."))
    return result.stdout


def _dpkg_inventory():
    fields = "${Package}\t${Architecture}\t${db:Status-Status}\t${Essential}\t${Protected}\n"
    records = {}
    for line in _read_command("/usr/bin/dpkg-query", "-W", f"-f={fields}").splitlines():
        name, arch, status, essential, protected = line.split("\t")
        if status not in {"not-installed", "config-files"}:
            records[f"{name}:{arch}"] = (essential == "yes" or protected == "yes")
    return records


def _apt_removals(names):
    if not names:
        return ()
    if any(not PACKAGE_ARGUMENT.fullmatch(name) for name in names):
        raise ValueError(_("Select valid installed APT packages."))
    output = _read_command("/usr/bin/apt-get", "--simulate", "-y", *APT_REMOVE_OPTIONS, "remove", "--", *names)
    removals = _parse_removals(output)
    if not removals:
        raise RuntimeError(_("APT found no packages to remove. Refresh the catalog and try again."))
    return removals


def plan_autoremove():
    output = _read_command("/usr/bin/apt-get", "--simulate", "-y", *APT_AUTOREMOVE_OPTIONS, "autoremove")
    return _parse_removals(output)


def plan_dist_upgrade():
    output = _read_command("/usr/bin/apt-get", "--simulate", "-y", *APT_REMOVE_OPTIONS, "dist-upgrade")
    if re.search(r"(?m)^Purg |DOWNGRADED|held packages will be changed", output):
        raise RuntimeError(_("The APT removal plan is invalid.") + "\n" + output)
    return _removal_instances(output)


def _parse_removals(output):
    if re.search(r"(?m)^(?:Inst|Conf|Purg) ", output):
        raise RuntimeError(_("APT proposed additional changes beyond removal. No packages were changed.") + "\n" + output)
    return _removal_instances(output)


def _removal_instances(output):
    names = re.findall(r"(?m)^Remv (\S+)", output)
    if not names:
        return ()
    inventory = _dpkg_inventory()
    native_arch = _read_command("/usr/bin/dpkg", "--print-architecture").strip()
    removals = set()
    for name in names:
        choices = (name,) if ":" in name else (f"{name}:{native_arch}", f"{name}:all")
        instance = next((choice for choice in choices if choice in inventory), None)
        if instance is None:
            matches = [key for key in inventory if key.startswith(f"{name}:")]
            if len(matches) != 1:
                raise RuntimeError(_("Could not identify the exact APT package to remove: {name}").format(name=name))
            instance = matches[0]
        if inventory[instance]:
            raise RuntimeError(_("APT would remove a protected system package: {name}").format(name=instance))
        removals.add(instance)
    return tuple(sorted(removals))


def plan_removal(catalog, selection):
    apt_targets, flatpak_names = [], defaultdict(set)
    selection = tuple(dict.fromkeys(selection))
    for name, backend in selection:
        package = catalog.package(name, backend)
        if package is None or not package.is_installed or backend not in catalog.backends:
            raise RuntimeError(_("{name} is no longer listed as installed. Review your selection.").format(name=name))
        if backend == "apt":
            apt_targets.append(name)
        elif backend == "flatpak":
            scope = package.custom_data.get("installation", "system")
            if scope not in {"system", "user"}:
                raise RuntimeError(_("The Flatpak installation for {name} is unsupported.").format(name=name))
            flatpak_names[scope].add(name)

    groups = []
    for scope, names in sorted(flatpak_names.items()):
        refs = catalog.backends["flatpak"].installed_app_refs(scope)
        selected = tuple(sorted(ref for ref in refs if ref.split("/")[1] in names))
        if {ref.split("/")[1] for ref in selected} != names:
            raise RuntimeError(_("Some selected Flatpaks are no longer installed in the listed location. Refresh the catalog."))
        groups.append((scope, selected))
    return RemovalPlan(selection, tuple(apt_targets), _apt_removals(apt_targets), tuple(groups))


def autoremove(catalog, approved, progress):
    if not approved or snapshots.is_live_session() or plan_autoremove() != approved:
        raise RuntimeError(_("The removal plan changed. Review it again before removing packages."))
    snapshots.before_package_change(snapshots.APT_PATHS, _("Before removing selected packages"), progress)
    success, _names = _remove_apt(catalog, (), approved, progress, autoremove=True)
    if not success:
        raise RuntimeError(catalog.backends["apt"].last_operation_output or _("APT did not remove all reviewed packages."))


def _remove_apt(catalog, targets, approved, progress, *, autoremove=False):
    apt = catalog.backends["apt"]
    success = apt.remove_reviewed_packages(targets, approved, progress_callback=progress, autoremove=autoremove)
    remaining = _dpkg_inventory()
    removed = set(approved) - remaining.keys()
    names_remaining = {name.split(":", 1)[0] for name in remaining}
    catalog_names = removed | {
        name for item in removed if (name := item.split(":", 1)[0]) not in names_remaining
    }
    for name in catalog_names:
        catalog.set_installed(name, False, "apt")
    return success and removed == set(approved), catalog_names


def remove_selection(catalog, plan, progress):
    completed = set()
    try:
        if plan_removal(catalog, plan.selection) != plan:
            raise RuntimeError(_("The removal plan changed. Review it again before removing packages."))
        paths = list(snapshots.APT_PATHS if plan.apt_targets else ())
        paths.extend(snapshots.flatpak_path(scope) for scope, refs in plan.flatpak_groups)
        snapshots.before_package_change(tuple(paths), _("Before removing selected packages"), progress)
        if plan.apt_targets:
            success, catalog_names = _remove_apt(catalog, plan.apt_targets, plan.apt_removals, progress)
            completed.update((name, "apt") for name in plan.apt_targets if name in catalog_names)
            if not success:
                raise RuntimeError(catalog.backends["apt"].last_operation_output or _("APT did not remove all reviewed packages."))

        for scope, refs in plan.flatpak_groups:
            flatpak = catalog.backends["flatpak"]
            progress(0, _("Removing personal Flatpaks…") if scope == "user" else _("Removing system Flatpaks…"))
            success = flatpak.remove_app_refs(list(refs), scope=scope, progress_callback=progress)
            remaining = flatpak.installed_app_refs(scope)
            removed_names = {ref.split("/")[1] for ref in set(refs) - remaining}
            if removed_names:
                installations = flatpak.installed_applications()
                remaining_names = {ref.split("/")[1] for ref in remaining}
                for name in removed_names:
                    catalog.reconcile_flatpak_removal(name, installations)
                    if name not in remaining_names:
                        completed.add((name, "flatpak"))
            if not success or remaining.intersection(refs):
                raise RuntimeError(flatpak.last_operation_output or _("Flatpak did not remove all reviewed applications."))
    except Exception as error:
        return completed, error
    return completed, None
