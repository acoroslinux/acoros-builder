# SPDX-License-Identifier: GPL-3.0-or-later
"""Read update candidates without refreshing APT or applying changes."""

from dataclasses import dataclass

from .apt_backend import AptBackend
from .backend import Package
from .flatpak_backend import FlatpakBackend


@dataclass(frozen=True)
class UpdateResult:
    source: str
    packages: tuple[Package, ...] = ()
    error: str | None = None

    @property
    def count(self) -> int | None:
        return len(self.packages) if self.error is None else None


def check_updates(apt: AptBackend, flatpak: FlatpakBackend | None = None) -> tuple[UpdateResult, ...]:
    """Run in the user's session. Flatpak may contact configured remotes."""
    probes = [("apt", apt.check_updates)]
    if flatpak is not None:
        probes.extend([
            ("flatpak:system", lambda: flatpak.get_updates("system")),
            ("flatpak:user", lambda: flatpak.get_updates("user")),
        ])
    results = []
    for source, probe in probes:
        try:
            results.append(UpdateResult(source, tuple(probe())))
        except (RuntimeError, OSError) as exc:
            results.append(UpdateResult(source, error=str(exc) or type(exc).__name__))
    return tuple(results)
