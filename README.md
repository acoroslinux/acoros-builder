# AçorOS Builder

Build Debian and Devuan live media, installer images, virtual disks, root
filesystems and OCI image layouts from JSON profiles. AçorOS applies its own
desktop defaults, software tools and Atlantic artwork to the selected base.

[Desktop guide](docs/first-steps.md) · [Build recipes](docs/recipes.md) ·
[Command reference](docs/commands.md) · [Desktop catalog](docs/desktop-catalog.md) ·
[Release checklist](docs/release-checklist.md)

![AçorOS XFCE](website/assets/xfce.webp)

## Start here

If you have an ISO, follow [First steps](docs/first-steps.md) to verify it
and try the live desktop. If you are building an image, use the commands
below from the project root. The source branch is `main`. The static website
and manual are prepared separately for `gh-pages`.

```bash
git clone --branch main https://github.com/acoroslinux/acoros-builder.git
cd acoros-builder
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt -r docs/requirements.txt
python3 cli.py --list-options
python3 cli.py amd64 --distro debian-13 --variant live --desktop xfce --with-calamares --validate
```

Validation checks profile composition. Use `--mode mock` to simulate the
pipeline. Prepare the host using [Getting started](docs/getting-started.md)
before a real build. Root privileges are needed for bootstrap and mounts.
Use the same interpreter that has the required dependencies.

```bash
sudo .venv/bin/python3 cli.py amd64 --distro debian-13 --variant live --desktop xfce --with-calamares --format iso --mode real
```

Check the summary and `output/logs/` for the final filename, warnings and
errors. Keep the matching checksum and package manifest. Never remove a
work directory while a build is running.

## What you can build

| Area | Options |
| --- | --- |
| Distribution | Debian or Devuan. Select a release with `--distro`. The default init is systemd on Debian and SysVinit on Devuan. |
| Architectures | amd64, i386, aarch64, armhf and riscv64, with [suite and device constraints](docs/arm-devices.md). |
| Sessions | [23 desktop and window-manager profiles](docs/desktop-catalog.md). Availability depends on release and architecture. |
| Installation | [Calamares, live Debian Installer, network installation or PXE](docs/installers.md). |
| Artifacts | [ISO, netboot, IMG, RAW, QCOW2, VDI, VMDK, VHD, VHDX, rootfs tarball and OCI](docs/artifacts.md). |
| Configuration | [Packages, services, repositories and overlays](docs/configuration.md), [three hook phases](docs/hooks.md) and an [isolated toolchain](docs/toolchain.md). |

## Desktop features

- [Atlantic appearance](docs/appearance.md) includes GTK and Qt palettes,
  [30 wallpapers](docs/wallpaper-collection.md), boot artwork and matching
  [LightDM and SDDM sign-in screens](docs/login.md) on selected profiles.
- [Desktop tools](docs/desktop-tools.md) include Welcome, XFCE Thunar actions
  and desktop-specific defaults.
- [Software Center](docs/software-center.md) uses Aurora UI, APT and optional
  Flatpak. It supports reviewed local DEB installs, dependency alternatives,
  update notifications and opt-in daily installation.
- [System Tools](docs/system-tools.md) covers maintenance, unused dependencies
  and recovery on supported layouts. Check [runtime evidence](docs/desktop-validation.md)
  before assuming a particular image has been tested.

The builder diverts the `base-files` link at `/etc/os-release` so AçorOS
identity survives upgrades. The base distribution remains identifiable in
`/usr/lib/os-release`. Internal `deb_dev_builder` module names and
`DEB_DEV_*` hook variables remain part of the build interface.

## Documentation and tests

```bash
make -C docs html
pytest -q
```

Open `docs/_build/html/index.html`. The [documentation sources](docs/index.rst)
and [Atlantic theme](docs/_themes/atlantic/) are versioned. The generated
HTML stays out of Git. See [Development](docs/development.md) for checks,
[website staging](website/README.md) for publication and
[Troubleshooting](docs/troubleshooting.md) for diagnostics.

See [LICENSE](LICENSE), [theme sources](docs/theme-sources.md) and the
[Software Center notices](applications/acoros-software-center/debian/copyright)
for project and bundled component licensing.
