# Troubleshooting

## Read-only filesystem

The project root must be writable for default `workdir/`, `cache/`, and `output/`
paths. If the source checkout is read-only, provide a writable checkout or bind
mount it read-write. An explicit `--output` changes the final artifact location,
but real builds still need writable work and cache directories.

## APT or bootstrap failure

Confirm the selected distro profile has a valid `mirror`, `suite`, and non-empty
`components`. The builder now stops on package-install/download failures. For a
clean retry use `--clean --recreate-seed`; use `--no-clean` only with a known-good
rootfs.

## Stale mounts

Normal and exceptional exits unmount target/build-host filesystems. After a hard
kill, inspect `findmnt` and unmount only paths below this project's `workdir/`
before deleting it.

## Cleanup and retained workdirs

Real builds use `--clean` by default: the target architecture workdir is
removed before a fresh build and again after success or failure. Use
`--no-clean` to retain it for inspection or reuse a matching bootstrap marker.
The builder refuses output paths inside `workdir/`, because those artifacts
would otherwise be disposable staging data. A cleanup hook only removes its
own exact hook-staging directory; it cannot select an arbitrary tree.

## Cross architecture

The profile name remains `aarch64`, while Debian tools receive the `arm64` dpkg
architecture. The host still needs matching binfmt/QEMU support to execute target
binaries during a real cross-architecture build.

## The wrong login screen appears

Save your work and log out. A screen lock tests the desktop locker. Check
`cat /etc/X11/default-display-manager` and compare the selected desktop with
[Login and sessions](login.md). On LightDM, **Default Xsession** is a
session choice. Select XFCE explicitly when verifying that profile.

## The store or an update notification is missing

First check whether the suite could install Aurora. The build log reports a
skipped installation when its dependencies are unavailable. Then check the
session and its autostart entry.

```bash
command -v acoros-software-center acoros-updates
ls /etc/xdg/autostart/acoros-updates.desktop
acoros-updates --status
acoros-updates --history
acoros-updates --automatic
```

If the indicator runs but no alert appears, check notification permissions,
Do Not Disturb, the desktop's tray and the last result. An unchanged result
can be suppressed. A question mark means the source or its freshness is
unknown. Use **Check updates** in Software Center while connected and inspect
the operation log. The CLI's `--check` uses existing APT lists. Use
`acoros-updates --refresh` for a new authorized APT refresh.

If authorization fails, confirm that the desktop has a Polkit agent. Check
for an open authentication window before repeating an operation. Wait for
existing APT or dpkg jobs to finish. Never delete a package manager lock
to force a second transaction.

## A local DEB cannot be installed

Use a regular local file, verify the expected checksum and review the
installed version. If the file or APT plan changed, reopen the package for a
fresh review. A conflict requiring package removals or downgrades needs
manual analysis. See [Software Center](software-center.md).

## Collect a useful report

Include the distribution, suite, desktop, architecture, init system, session
type and whether the problem occurred live or after installation. For a build
issue, include the Git revision, sanitized command, build ID and the first
relevant error from `output/logs/`. For a desktop issue, include steps and
the expected and observed behavior. Remove credentials, tokens, private URLs
and personal data before using the
[issue tracker](https://github.com/acoroslinux/acoros-builder/issues).
