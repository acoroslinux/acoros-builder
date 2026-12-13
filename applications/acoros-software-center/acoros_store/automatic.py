# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in daily updates. System and personal installations never share policy."""

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, "/usr/lib/acoros-software-center")

from acoros_store.core import snapshots

SYSTEM = ("apt", "flatpak-system")
USER = "flatpak-user"
POLICY = Path("/etc/acoros/automatic-updates")
STATE = Path("/var/lib/acoros/automatic-updates")
STAMP = Path("/var/lib/apt/acoros-update-success-stamp")
DAY = 86400
FLATPAK = "/usr/bin/flatpak"


def allowed_session():
    if snapshots.is_live_session() or Path("/run/acoros-restore-pending").exists():
        return False
    try:
        return "acoros.recovery=1" not in Path("/proc/cmdline").read_text().split()
    except OSError:
        return False


def flag(scope):
    if scope == USER:
        return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "acoros/flatpak-auto"
    if scope not in SYSTEM:
        raise ValueError(scope)
    return POLICY / scope


def set_enabled(scope, enabled):
    path = flag(scope)
    if enabled:
        if not allowed_session():
            raise RuntimeError("Automatic updates require an installed system")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch(mode=0o644)
    else:
        path.unlink(missing_ok=True)


def state_dir(scope):
    if scope == USER:
        return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "acoros/automatic"
    return STATE


def last_attempt(scope):
    try:
        return json.loads((state_dir(scope) / scope).read_text())
    except FileNotFoundError:
        return {}


def save(scope, status):
    directory = state_dir(scope)
    with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as output:
        json.dump({"time": time.time(), "status": status}, output)
        if scope in SYSTEM:
            os.fchmod(output.fileno(), 0o644)
    os.replace(output.name, directory / scope)


def command(*args, read=False):
    # Never interrupt an installation in the middle of a package transaction.
    result = subprocess.run(args, check=True, stdin=subprocess.DEVNULL, text=True,
                            stdout=subprocess.PIPE if read else subprocess.DEVNULL,
                            timeout=900 if read else None)
    return result.stdout


def protect(paths):
    protected = {volume for path in paths if (volume := snapshots._btrfs_subvolume(path))
                 and snapshots.configured(volume)}
    for volume in sorted(protected):
        if os.geteuid() != 0:
            # Personal jobs cannot prompt for administrator access in the background.
            raise RuntimeError("Protected personal installation requires manual updates")
        name = snapshots._config_name(volume)
        command(str(snapshots.SNAPPER), "--no-dbus", "--config", name, "create",
                "--type", "single", "--read-only", "--cleanup-algorithm", "number",
                "--description", "Before automatic updates")
        command(str(snapshots.SNAPPER), "--no-dbus", "--config", name, "cleanup", "number")


def apt_plan():
    output = command("/usr/bin/apt-get", "--simulate", "--no-remove", "upgrade", read=True)
    return tuple(line for line in output.splitlines() if line.startswith(("Inst ", "Conf ", "Remv ")))


def install(scope):
    if scope == "apt":
        external = command("/usr/bin/apt-config", "shell", "ACTIVE",
                           "APT::Periodic::Unattended-Upgrade", read=True).strip()
        if external and external != "ACTIVE='0'":
            return "external-policy"
        command("/usr/bin/apt-get", "--error-on=any", "update", read=True)
        STAMP.touch(mode=0o644)
        plan = apt_plan()
        if not plan:
            return "current"
        if any(line.startswith("Remv ") for line in plan):
            return "deferred"
        protect(snapshots.APT_PATHS)
        if apt_plan() != plan:
            return "deferred"
        args = ("/usr/bin/apt-get", "-y", "--no-remove", "-o", "Dpkg::Options::=--force-confold", "upgrade")
    elif scope in ("flatpak-system", USER):
        target = "user" if scope == USER else "system"
        if not command(FLATPAK, "remote-ls", "--" + target, "--updates", "--columns=ref", read=True).strip():
            return "current"
        protect((snapshots.flatpak_path(target),))
        args = (FLATPAK, "update", "--" + target, "--noninteractive", "--assumeyes")
    else:
        raise ValueError(scope)
    if not flag(scope).is_file() or not allowed_session():
        return "deferred"
    command(*args)
    return "completed"


def tick(scopes):
    if scopes != (USER,) and scopes != SYSTEM:
        raise ValueError(scopes)
    if (scopes == SYSTEM) != (os.geteuid() == 0):
        raise PermissionError("Incorrect update identity")
    if not allowed_session() or not any(flag(s).is_file() for s in scopes):
        return
    directory = state_dir(scopes[0])
    directory.mkdir(mode=0o755, parents=True, exist_ok=True)
    with (directory / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        for scope in scopes:
            if not flag(scope).is_file():
                continue
            previous = last_attempt(scope)
            if previous.get("status") == "running":
                save(scope, "interrupted")
                continue
            if previous.get("status") == "interrupted":
                if flag(scope).stat().st_mtime <= previous["time"]:
                    continue
                previous = {}
            if 0 <= time.time() - previous.get("time", 0) < DAY:
                continue
            save(scope, "running")
            try:
                status = install(scope)
            except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
                print(f"{scope}: {error}", file=sys.stderr)
                status = "failed"
            save(scope, status)


def personal_session():
    if os.geteuid() == 0 or not flag(USER).is_file() or not allowed_session():
        return
    directory = state_dir(USER)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / "session.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        while flag(USER).is_file() and allowed_session():
            tick((USER,))
            time.sleep(3600)


def main():
    os.environ["LC_ALL"] = "C"
    if os.geteuid() == 0:
        if sys.argv[1:] != ["--system"] or not sys.flags.isolated:
            raise SystemExit(2)
        os.environ.clear()
        os.environ.update(PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", LC_ALL="C",
                          DEBIAN_FRONTEND="noninteractive", NEEDRESTART_MODE="l")
        os.chdir("/")
        tick(SYSTEM)


if __name__ == "__main__":
    main()
