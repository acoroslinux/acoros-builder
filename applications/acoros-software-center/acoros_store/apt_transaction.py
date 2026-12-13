# SPDX-License-Identifier: GPL-3.0-or-later
"""Authorize snapshot protection and a selected APT transaction together."""

import os
from pathlib import Path
import re
import subprocess
import sys

if __name__ == "__main__":
    if not sys.flags.isolated or os.geteuid() != 0 or len(sys.argv) < 4:
        raise SystemExit(2)
    sys.path.insert(0, "/usr/lib/acoros-software-center")

from acoros_store import apt_resolution, local_deb
from acoros_store.core import snapshots
from acoros_store.core.privilege import run_privileged
from acoros_store.i18n import get_current_language, setup_gettext

HELPER = "/usr/lib/acoros-software-center/acoros_store/apt_transaction.py"
RESOLUTION = re.compile(r"(resolve|minimal):[0-9a-f]{64}")


def validate(action, names):
    if action == "local-deb":
        if (len(names) != 3 or not Path(names[0]).is_absolute() or Path(names[0]).suffix.lower() != ".deb"
                or not re.fullmatch(r"[a-f0-9]{64}", names[1]) or not RESOLUTION.fullmatch(names[2])):
            raise ValueError("Invalid local package request")
        return
    if action not in ("install", "update") and not RESOLUTION.fullmatch(action):
        raise ValueError("Invalid APT transaction")
    if not names or (action == "update" and len(names) != 1):
        raise ValueError("Invalid APT transaction")
    if any(not apt_resolution.PACKAGE.fullmatch(name) for name in names):
        raise ValueError("Invalid APT package name")


def request(action, names, progress):
    validate(action, names)
    ok, output = run_privileged(
        ["/usr/bin/python3", "-I", HELPER, get_current_language(), action, *names],
        timeout=0, output_callback=lambda line: progress(0.0, line),
    )
    if not ok:
        raise RuntimeError(output.strip() or _("The operation failed."))


def execute(action, names):
    validate(action, names)
    if action == "local-deb":
        return local_deb.install(Path(names[0]), names[1], names[2])
    options = ["--no-remove"]
    if RESOLUTION.fullmatch(action):
        minimal = action.startswith("minimal:")
        if minimal:
            options.append("--no-install-recommends")
        actions = apt_resolution.changes(apt_resolution.simulate(names, minimal))
        if not actions or apt_resolution.Plan(tuple(names), (), actions, minimal).action != action:
            raise RuntimeError(_("The APT plan changed. Review the packages again."))
    if action == "update":
        options.append("--only-upgrade")
        description = _("Before updating {name}").format(name=names[0])
    elif len(names) == 1:
        description = _("Before installing {name}").format(name=names[0])
    else:
        description = _("Before installing selected packages")
    snapshots.before_package_change(
        snapshots.APT_PATHS, description, lambda _, line: print(line, flush=True),
    )
    subprocess.run(["/usr/bin/apt-get", "install", "-y", *options, "--", *names], check=True)


if __name__ == "__main__":
    setup_gettext(sys.argv[1])
    try:
        execute(sys.argv[2], sys.argv[3:])
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
