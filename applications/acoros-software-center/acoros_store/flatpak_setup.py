# SPDX-License-Identifier: GPL-3.0-or-later
"""Install system Flatpak support and the official remote under one authorization."""

import os
import subprocess
import sys

if __name__ == "__main__":
    if not sys.flags.isolated or os.geteuid() != 0 or len(sys.argv) != 2:
        raise SystemExit(2)
    sys.path.insert(0, "/usr/lib/acoros-software-center")

from acoros_store.core import snapshots
from acoros_store.core.flatpak_backend import FLATHUB_ADD
from acoros_store.core.privilege import run_privileged
from acoros_store.i18n import get_current_language, setup_gettext


def request_setup(catalog, progress):
    try:
        ok, output = run_privileged(
            ["/usr/bin/python3", "-I", "/usr/lib/acoros-software-center/acoros_store/flatpak_setup.py",
             get_current_language()],
            timeout=0, output_callback=lambda line: progress(0.0, line),
        )
    finally:
        # APT may have succeeded even if adding the remote failed.
        catalog.sync_backends()
    if not ok:
        raise RuntimeError(output.strip() or _("Could not install Flatpak."))
    if "flatpak" not in catalog.backends:
        raise RuntimeError(_("Flatpak is not installed."))
    catalog.refresh_flatpak()


def install():
    snapshots.before_package_change(
        (*snapshots.APT_PATHS, snapshots.flatpak_path("system")),
        _("Before installing Flatpak support"), lambda _, line: print(line, flush=True),
    )
    subprocess.run(["/usr/bin/apt-get", "install", "-y", "--no-remove", "flatpak"], check=True)
    subprocess.run(["/usr/bin/flatpak", "remote-add", "--system", *FLATHUB_ADD], check=True, timeout=600)


if __name__ == "__main__":
    setup_gettext(sys.argv[1])
    try:
        install()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
