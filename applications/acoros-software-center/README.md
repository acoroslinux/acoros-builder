# AçorOS Software Center

The desktop client uses Aurora UI and the APT backend adapted from the
PeppermintOS Software Center. Its catalog is stored under the user's XDG cache
directory in SQLite and reads are paged as the user browses. A category
sidebar, searchable catalog, and package details panel keep browsing
and package actions together. Results appear as larger, responsive cards with
themed category icons and installation-state badges. Category filters cover
both APT and Flatpak applications. Package operations show live command output
in a separate, reopenable operation window instead of taking up permanent
catalog space.

When an APT installation hits a dependency conflict, the Software Center
tries an APT simulation without recommended packages and asks Aptitude for
alternatives in simulation mode if it is installed. APT checks each candidate
independently. Review up to three options with **Next option** and check any
omitted packages before choosing **Apply this plan**. Flatpak selections
remain pending. Cancelling leaves the system unchanged.

The privileged helper repeats the simulation and rejects a changed plan
before the normal snapshot step on configured Btrfs systems. APT performs
the installation with removals disabled. Conflicts requiring removals or
downgrades need separate review. Automatic updates never select a solution.

The Settings window can enable update checks at startup and include Flatpak
applications in general results. Preferences are stored in the user's XDG
configuration directory. Software Sources lists configured APT entries and
Flatpak remotes, can open the system APT source manager when available, and
can install Flatpak support, add Flathub, enable or disable remotes, and remove
unused remotes. System-wide changes use `pkexec` when available and fall back
to `sudo -A` only when `pkexec` is not installed. The application never asks
for, reads, stores, or forwards passwords; sudo delegates authentication to its
configured askpass program. Remote removal never forces deletion of a
repository still used by installed applications.

The Check for updates action refreshes APT and configured Flatpak metadata,
then lists available updates. Update system upgrades APT packages and Flatpak
applications. Flatpak support is enabled when the `flatpak` command and a
configured remote are present; images built with `--with-flathub` include the
Flatpak client and Flathub remote.

While open, the interface follows desktop appearance settings without assuming
XFCE. It reads GTK settings from the active desktop's settings service, common
XSettings daemons, GTK configuration files, or `GTK_THEME`. Qt-oriented desktops
and explicit Qt platform themes use the native Qt palette; KDE color schemes are
read from `kdeglobals`. Appearance changes are detected without restarting the
application.

Aurora UI is installed from the versioned Debian package bundled for the image.
Its source distribution is included in
`/usr/share/doc/acoros-software-center/source/` to accompany that binary.

## Runtime requirements

- Python 3.10 or later
- Aurora UI 1.0.0~rc4 and its declared Debian Qt/PySide6 dependencies
- APT
- Flatpak (optional)
- A PolicyKit authentication agent for package changes (preferred), or sudo
  with a configured graphical askpass program as a fallback

The APT backend is launched only by this application. It runs package queries
and package operations on worker threads so the interface remains responsive.

## Licenses

The reused APT backend and package model retain their PeppermintOS Team notices
and are GPL-3.0-or-later. Aurora UI is a separate GPL-3.0-only dependency.
See the installed copyright file and the included Aurora source archive.

The interface is composed in Python through Aurora UI and rendered by Qt Quick.
Aurora exposes Qt-based dock panels, dialogs, secondary windows, tables, and
theming; extend that API when a reusable control is missing rather than
duplicating Qt presentation code inside this application.

## Local packages and operator guides

Open a regular local archive with
`acoros-software-center --install-deb "/path/to/package.deb"`. The review
covers SHA256 and the proposed APT changes. The privileged helper repeats
both checks before snapshot creation and installation.

See [Software Center](../../docs/software-center.md) for update settings,
[System Tools](../../docs/system-tools.md) for maintenance and
[Update architecture](../../docs/update-architecture.md) for D-Bus, the
session indicator and scheduling. Use
`pytest -q tests/test_local_deb.py tests/test_apt_resolution.py` from the
project root to check archive handling and dependency plan validation.
