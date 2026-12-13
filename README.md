# AçorOS Builder

**Modular Debian and Devuan Linux image builder**

`AçorOS Builder` is a Python-based build system for creating customized Debian and Devuan live ISOs, raw disk images, rootfs tarballs and OCI container images. It uses Debian and Devuan tools including `mmdebstrap`, `debootstrap`, `dpkg`, `apt`, `live-boot`, `live-config`, `systemd`, `sysvinit`, `openrc` and `runit`.

---

## Features

- 🎯 **Profile-Driven**: JSON profiles for distros, init systems, desktops, packages, services, repos, releases, variants, kernels, and bootloaders
- 🐧 **Debian & Devuan Native**: Uses `mmdebstrap` / `debootstrap` for ultra-fast rootfs bootstrap
- ⚙️ **Init System Independence**: Support for `systemd`, `sysvinit`, `openrc`, and `runit`
- 🏛️ **Multi-Architecture**: `amd64`, `i386`, `aarch64`, `armhf`, `riscv64`
- 🔒 **Secure Boot Aware**: Debian x86 ISOs include signed shim/GRUB assets when the selected repositories provide them
- 📦 **Flathub & ZRAM Ready**: Automatic systemd-zram-generator and Flathub flatpak integration
- 🎨 **Desktops and Window Managers**: 66 profiles, including GNOME, KDE, XFCE, LXDE, Budgie, Enlightenment, Openbox, Awesome, bspwm, Sway, Hyprland, Labwc and Wayfire; see the [catalog and suite limits](docs/desktop-catalog.md)
- 💿 **Calamares Installer**: Integrated GUI installer launcher
- 💾 **Multiple Artifacts**: ISO, raw IMG, QCOW2, VDI, VMDK, rootfs tarball, and OCI image-layout archive
- 🌐 **Install Media**: Live+d-i, installer-only netinstall ISO, PXE netboot archive, and Calamares live installer
- 🖥️ **VM Profiles**: QEMU/KVM, VirtualBox, VMware, and Hyper-V formats with guest integration packages
- 🪝 **Build Hooks**: Only `configs/hooks/{pre-chroot,chroot,post-chroot}`, with ordered scripts and internal cleanup on failure
- 🔍 **Mock Mode**: Full build simulation without root privileges

---

## Quick Start

### AçorOS

AçorOS uses Debian and Devuan as its supported base distributions. Branding is
applied by the builder's shared customization layer, so select a Debian or
Devuan release profile with `--distro`; there is no AçorOS distribution
profile. The first desktop target is XFCE with LightDM. Debian uses systemd;
Devuan uses its selected init system.

The Atlantic identity includes an original goshawk mark, a 25-image Azores
wallpaper collection, light and dark GTK 2, GTK 3 and GTK 4 styles, and matching
light and dark icon themes with broad Palette coverage. The Qt color schemes,
XFCE window decorations, LightDM greeter, GRUB, Plymouth and graphical installer
share the Atlantic branding. Shared source
assets live in `configs/custom_files/` and are copied into their conventional
system locations. See the [wallpaper collection](docs/wallpaper-collection.md)
and [appearance themes](docs/appearance.md). The first AçorOS Software Center
prototype uses Aurora UI, an APT-only backend, and a paged local catalog; see
the [software center notes](docs/software-center.md).

The builder diverts the `base-files` link at `/etc/os-release` so AçorOS
identity survives `base-files` upgrades. Debian or Devuan identity remains
available through `/usr/lib/os-release`, and the base version codename remains
visible in `/etc/os-release`. Login banners remain ordinary `base-files`
conffiles and follow the configured APT conffile policy.

```bash
python3 cli.py amd64 --distro debian-13 --variant live --desktop xfce \
  --with-debian-installer --format iso --mode real --validate

sudo python3 cli.py amd64 --distro debian-13 --variant live --desktop xfce \
  --with-debian-installer --format iso --mode real
```

For a Devuan base, select a Devuan release profile and a compatible init
system, for example `--distro devuan-6 --init-system sysvinit`.

### Other build profiles

```bash
# Simulate a Debian 12 GNOME ISO build (no root required)
python cli.py amd64 --distro debian-12 --desktop gnome --mode mock

# Build a real Devuan 5 OpenRC XFCE ISO (requires root)
sudo python cli.py amd64 --distro devuan-5 --init-system openrc --desktop xfce --mode real

# Build Debian 13 with Calamares and multimedia codecs
sudo python cli.py amd64 --distro debian-13 --desktop kde --with-calamares --multimedia-codecs --mode real

# List all available profiles
python cli.py --list-options

# Validate configuration without building
python cli.py amd64 --distro debian-12 --validate
```

## Documentation

The complete HTML manual is built from [`docs/`](docs/index.rst):

```bash
python3 -m pip install -r docs/requirements.txt
sphinx-build -W -b html docs docs/_build/html
```

See the manual for the [build pipeline](docs/build-pipeline.md), [configuration profiles](docs/configuration.md), [three hook phases](docs/hooks.md), [artifact formats](docs/artifacts.md), and [troubleshooting](docs/troubleshooting.md).
