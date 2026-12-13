# SPDX-License-Identifier: GPL-3.0-or-later
"""Install a catalog selection while retaining the outcome of each transaction."""

import builtins

from . import apt_transaction
from .core import snapshots
from .feature_packages import simulate_install


def _(text):
    return builtins._(text)


def install_selection(catalog, selection, progress):
    completed = set()
    apt_names = []
    flatpak_groups = {}

    def record(names, backend_id):
        for name in names:
            completed.add((name, backend_id))
            catalog.set_installed(name, True, backend_id)

    try:
        for name, backend_id in selection:
            package = catalog.package(name, backend_id)
            if package is None or backend_id not in catalog.backends:
                raise RuntimeError(_("{name} is no longer available. Review your selection.").format(name=name))
            if package.is_installed:
                completed.add((name, backend_id))
            elif backend_id == "apt":
                apt_names.append(name)
            else:
                scope = package.custom_data.get("installation", "system")
                remote = package.custom_data.get("remote")
                if not remote:
                    raise RuntimeError(_("No Flatpak remote is configured for {name}.").format(name=name))
                flatpak_groups.setdefault((scope, remote), []).append(name)

        paths = list(snapshots.APT_PATHS) if apt_names else []
        paths.extend(snapshots.flatpak_path(scope) for scope, remote in flatpak_groups)
        if apt_names:
            for line in simulate_install(apt_names):
                progress(0, line)
        # Mixed selections keep one snapshot per volume across both backends.
        if flatpak_groups:
            snapshots.before_package_change(
                tuple(dict.fromkeys(paths)), _("Before installing selected packages"), progress,
            )

        if apt_names:
            apt = catalog.backends["apt"]
            try:
                if not flatpak_groups:
                    apt_transaction.request("install", apt_names, progress)
                elif not apt.install_packages(apt_names, no_remove=True, progress_callback=progress):
                    raise RuntimeError(apt.last_operation_output or _("APT could not install the selected packages."))
            except RuntimeError:
                installed = apt.configured_package_names()
                record((name for name in apt_names if name in installed), "apt")
                raise
            record(apt_names, "apt")

        for (scope, remote), names in flatpak_groups.items():
            flatpak = catalog.backends["flatpak"]
            progress(0, _("Installing Flatpak applications from {remote}…").format(remote=remote))
            if not flatpak.install_packages(names, scope=scope, remote=remote, progress_callback=progress):
                details = flatpak.last_operation_output or _("Flatpak could not install the selected applications.")
                installed = flatpak.installed_app_ids(scope)
                record((name for name in names if name in installed), "flatpak")
                raise RuntimeError(details)
            record(names, "flatpak")
    except Exception as error:
        return completed, error
    return completed, None
