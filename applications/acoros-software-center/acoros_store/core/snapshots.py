# SPDX-License-Identifier: GPL-3.0-or-later
"""Discover package storage and manage its Btrfs snapshots with Snapper."""

from __future__ import annotations

import builtins
import csv
from functools import lru_cache
import hashlib
import io
import json
import os
import subprocess
from pathlib import Path

from .privilege import run_privileged


SNAPPER = Path("/usr/bin/snapper")
CONFIGS = Path("/etc/snapper/configs")
RECOVERY_HELPER = Path("/usr/libexec/acoros-snapshot-recovery")
APT_PATHS = (Path("/usr"), Path("/etc"), Path("/boot"), Path("/var/lib/dpkg"))


def _(text: str) -> str:
    return getattr(builtins, "_", str)(text)


def is_live_session() -> bool:
    if Path("/run/live/medium").exists():
        return True
    try:
        return "boot=live" in Path("/proc/cmdline").read_text().split()
    except OSError:
        return False


@lru_cache(maxsize=1)
def installed_on_btrfs() -> bool:
    if is_live_session():
        return False
    try:
        result = subprocess.run(
            ["/usr/bin/findmnt", "-n", "-o", "FSTYPE", "--mountpoint", "/"],
            text=True, capture_output=True, timeout=2, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.stdout.strip() == "btrfs"


def flatpak_path(scope: str) -> Path:
    if scope == "user":
        data_home = Path(os.environ.get("XDG_DATA_HOME", ""))
        if not data_home.is_absolute():
            data_home = Path.home() / ".local/share"
        return data_home / "flatpak"
    return Path("/var/lib/flatpak")


def package_paths() -> tuple[Path, ...]:
    return (*APT_PATHS, flatpak_path("system"), flatpak_path("user"))


def _btrfs_subvolume(path: Path) -> Path | None:
    current = path.resolve()
    while not current.exists() and current != current.parent:
        current = current.parent
    result = subprocess.run(
        ["/usr/bin/findmnt", "--json", "--target", str(current), "--output", "FSTYPE,TARGET"],
        text=True, capture_output=True, timeout=5, check=True,
    )
    mount = json.loads(result.stdout)["filesystems"][0]
    if mount["fstype"] != "btrfs":
        return None
    # Btrfs assigns inode 256 to subvolume roots. Stop at the mount boundary
    # so a bind mount does not get mistaken for a subvolume of its parent.
    boundary = Path(mount["target"])
    for candidate in (current, *current.parents):
        if candidate.stat().st_ino == 256:
            return candidate
        if candidate == boundary:
            break
    return None


def _config_name(subvolume: Path) -> str:
    digest = hashlib.sha256(os.fsencode(subvolume)).hexdigest()[:20]
    return f"acoros-{digest}"


def configured(subvolume: Path) -> bool:
    return (CONFIGS / _config_name(subvolume)).is_file()


def discover_subvolumes() -> list[Path]:
    return sorted({volume for path in package_paths() if (volume := _btrfs_subvolume(path)) is not None})


def _snapper(subvolume: Path, *arguments: str) -> str:
    ok, output = run_privileged(
        [str(SNAPPER), "--no-dbus", "--config", _config_name(subvolume), *arguments], timeout=120
    )
    if not ok:
        raise RuntimeError(output.strip() or _("Snapper could not complete the request."))
    return output


def enable(subvolume: Path) -> None:
    if subvolume not in discover_subvolumes():
        raise ValueError(_("The selected Btrfs subvolume is no longer available."))
    _snapper(subvolume, "create-config", "--fstype", "btrfs", "--template", "acoros", str(subvolume))


def create(subvolume: Path, description: str, *, automatic: bool = False) -> str:
    cleanup = ("--cleanup-algorithm", "number") if automatic else ()
    return _snapper(
        subvolume, "create", "--type", "single", "--read-only", "--print-number",
        "--description", description, *cleanup,
    ).strip()


def list_snapshots(subvolume: Path) -> list[tuple[int, str, str]]:
    output = _snapper(
        subvolume, "--csvout", "--no-headers", "list",
        "--disable-used-space", "--columns", "number,date,description",
    )
    rows = []
    for fields in csv.reader(io.StringIO(output)):
        if len(fields) != 3:
            continue
        number, date, description = fields
        number = number.strip().rstrip("+-*")
        if number.isascii() and number.isdigit() and int(number) > 0:
            rows.append((int(number), date, description))
    return sorted(rows, reverse=True)


def delete(subvolume: Path, number: int) -> None:
    if type(number) is not int or number <= 0:
        raise ValueError(_("Select a saved snapshot."))
    _snapper(subvolume, "delete", str(number))


def recover_system(action: str, number: int) -> str:
    if action not in {"boot", "restore"} or type(number) is not int or number <= 0:
        raise ValueError(_("Select a saved system snapshot."))
    return recovery_command(action, str(number))


def recovery_command(*arguments: str) -> str:
    from ..i18n import get_current_language

    ok, output = run_privileged(
        [str(RECOVERY_HELPER), f"--language={get_current_language()}", *arguments], timeout=900,
    )
    if not ok:
        raise RuntimeError(output.strip() or _("Could not prepare system recovery."))
    return output.strip()


def maintain(subvolume: Path) -> str:
    return recovery_command("maintain", str(subvolume))


def before_package_change(paths: tuple[Path, ...], description: str, progress) -> None:
    if Path("/run/acoros-restore-pending").exists():
        raise RuntimeError(_("Restart to finish the pending system restore before changing packages."))
    if "acoros.recovery=1" in Path("/proc/cmdline").read_text().split():
        raise RuntimeError(_("Restart into the main system before changing packages."))
    if not installed_on_btrfs():
        return
    protected = set()
    uncovered = []
    if SNAPPER.is_file():
        for path in paths:
            volume = _btrfs_subvolume(path)
            if volume is None or not configured(volume):
                uncovered.append(str(path))
            else:
                protected.add(volume)
    if not protected:
        progress(0.0, _("Snapshot protection is unavailable for this operation."))
        return
    if uncovered:
        progress(0.0, _("Paths without snapshot protection: {paths}").format(paths=", ".join(uncovered)))
    for volume in sorted(protected):
        progress(0.0, _("Creating a snapshot of {volume}…").format(volume=volume))
        number = create(volume, description, automatic=True)
        progress(0.0, _("Created snapshot {number} for {volume}.").format(number=number, volume=volume))
        if RECOVERY_HELPER.is_file():
            try:
                progress(0.0, maintain(volume))
            except RuntimeError as error:
                progress(0.0, _("Snapshot maintenance did not complete: {error}").format(error=error))
