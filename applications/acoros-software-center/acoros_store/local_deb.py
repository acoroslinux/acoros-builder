# SPDX-License-Identifier: GPL-3.0-or-later
"""Review and install a single local Debian archive through APT."""

import builtins
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import tempfile

from . import apt_resolution
from .core import snapshots


def _(text):
    return getattr(builtins, "_", str)(text)


@dataclass(frozen=True)
class Review:
    path: Path
    digest: str
    plan: apt_resolution.Plan

    def describe(self):
        return "\n\n".join((
            _("Only install files from sources you trust. This package can run scripts as administrator."),
            str(self.path), "SHA256\n" + self.digest, apt_resolution.describe(self.plan, mixed=False),
        ))


@contextmanager
def staged(path):
    if not path.is_absolute() or path.suffix.lower() != ".deb":
        raise ValueError(_("Select a local .deb file."))
    # Use a fixed basename so APT never interprets user-provided filenames.
    with tempfile.TemporaryDirectory(prefix="acoros-deb-", dir="/var/tmp" if os.geteuid() == 0 else None) as folder:
        archive = Path(folder) / "package.deb"
        digest = hashlib.sha256()
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as source, archive.open("xb") as target:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError(_("Select a regular file."))
            remaining = info.st_size
            while remaining:
                chunk = source.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise RuntimeError(_("The package changed. Review it again."))
                remaining -= len(chunk)
                digest.update(chunk)
                target.write(chunk)
            after = os.fstat(fd)
            if (info.st_size, info.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise RuntimeError(_("The package changed. Review it again."))
        yield archive, digest.hexdigest()


def plan_for(archive):
    result = apt_resolution.simulate([str(archive)])
    actions = apt_resolution.changes(result)
    if not actions:
        raise RuntimeError(_("No installation without removals or downgrades is available.") + "\n" + result.stdout)
    local = [line.split()[1] for line in actions if line.startswith("Inst ") and " local-deb " in line]
    if len(local) != 1 or not apt_resolution.PACKAGE.fullmatch(local[0]):
        raise RuntimeError(_("APT did not select the local package. Check the installed version."))
    return apt_resolution.Plan(tuple(local), (), actions, False)


def review(path):
    with staged(path) as (archive, digest):
        return Review(path, digest, plan_for(archive))


def install(path, digest, action):
    with staged(path) as (archive, actual):
        if actual != digest:
            raise RuntimeError(_("The package changed. Review it again."))
        plan = plan_for(archive)
        if plan.action != action:
            raise RuntimeError(_("The APT plan changed. Review the packages again."))
        snapshots.before_package_change(
            snapshots.APT_PATHS, _("Before installing {name}").format(name=plan.targets[0]),
            lambda _, line: print(line, flush=True),
        )
        subprocess.run(["/usr/bin/apt-get", "install", "-y", "--no-remove", "--", str(archive)], check=True)
