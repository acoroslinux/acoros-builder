# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional APT packages for multimedia, archives, and detected hardware."""

import builtins
import os
import re
import subprocess

from . import apt_resolution
from .hardware_detection import scan_hardware


FEATURES = ("codecs", "archives", "hardware")
CODECS = (
    "ffmpeg", "gstreamer1.0-plugins-base", "gstreamer1.0-plugins-good",
    "gstreamer1.0-plugins-bad", "gstreamer1.0-plugins-ugly", "gstreamer1.0-libav",
)
ARCHIVES = ("zip", "unzip", "unrar-free", "xz-utils", "zstd", "7zip", "p7zip-full")
APT_ENV = {**os.environ, "LC_ALL": "C"}


def _(text):
    return getattr(builtins, "_", str)(text)


def _package_status(names):
    if not names:
        return {}
    result = subprocess.run(
        ["/usr/bin/apt-cache", "policy", *names], capture_output=True, text=True,
        timeout=30, env=APT_ENV, check=True,
    )
    status = {}
    entries = re.split(r"(?m)^(\S+):\n", result.stdout)
    for entry, details in zip(entries[1::2], entries[2::2]):
        status[entry] = dict(re.findall(r"(?m)^\s+(Installed|Candidate): (\S+)$", details))
    return {
        name: (
            "installed" if status.get(name, {}).get("Installed", "(none)") != "(none)"
            else "available" if status.get(name, {}).get("Candidate", "(none)") != "(none)"
            else "unavailable"
        )
        for name in names
    }


def feature_choices(feature):
    hardware = scan_hardware() if feature == "hardware" else None
    if hardware is not None:
        names = hardware.packages()
    else:
        names = CODECS if feature == "codecs" else ARCHIVES
    status = _package_status(names)
    if feature == "archives":
        if status["p7zip-full"] == "installed" or status["7zip"] == "unavailable":
            del status["7zip"]
        else:
            del status["p7zip-full"]
    return list(status.items()), hardware


def simulate_install(names):
    if not names or any(not apt_resolution.PACKAGE.fullmatch(name) for name in names):
        raise ValueError("Invalid APT package name")
    result = apt_resolution.simulate(names)
    if result.returncode or re.search(r"^Remv ", result.stdout, re.MULTILINE):
        details = result.stdout.strip() or _('APT exited with status {status}.').format(status=result.returncode)
        if apt_resolution.CONFLICT.search(details):
            plans = apt_resolution.alternatives(names)
            if plans:
                raise apt_resolution.Conflict(details, plans)
            details += "\n\n" + _("No alternative without removals or downgrades was found.")
        raise RuntimeError(details)
    return result.stdout.splitlines()
