# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebuild GTK icon theme indexes with the native cache utility."""

import os
from pathlib import Path
import subprocess


SYSTEM_ROOT = Path("/usr/share/icons")


def cache_utility():
    for name in ("gtk-update-icon-cache", "gtk4-update-icon-cache"):
        path = Path("/usr/bin") / name
        if path.is_file() and os.access(path, os.X_OK):
            return path
    return None


def personal_icon_roots():
    data_home = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not data_home.is_absolute():
        data_home = Path.home() / ".local/share"
    return (data_home / "icons", Path.home() / ".icons")


def rebuild_icon_caches(utility, roots):
    updated = 0
    failures = []
    seen = set()
    for directory in roots:
        try:
            themes = sorted(directory.iterdir())
        except FileNotFoundError:
            continue
        except OSError:
            failures.append(str(directory))
            continue
        for theme in themes:
            if theme.is_symlink() or not theme.is_dir() or not (theme / "index.theme").is_file():
                continue
            try:
                location = theme.resolve(strict=True)
                if location in seen:
                    continue
                seen.add(location)
                subprocess.run(
                    [utility, "--force", "--index-only", "--quiet", str(location)],
                    capture_output=True, check=True, timeout=30,
                )
            except (OSError, RuntimeError, subprocess.SubprocessError):
                failures.append(theme.name)
            else:
                updated += 1
    return {"updated": updated, "failures": failures}
