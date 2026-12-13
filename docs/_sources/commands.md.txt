# Command reference

Run `python3 cli.py --help` for the installed parser and
`python3 cli.py --list-options` for the profiles in your checkout. The default
target is amd64, Debian 13, generic kernel, ext4 and ISO output in mock mode.
A desktop is a separate choice. See [Build recipes](recipes.md) for tested
configuration examples.

## Select a target

| Argument | Meaning |
| --- | --- |
| Positional architecture | `amd64` (`x86_64`), `i386` (`i686`), `aarch64` (`arm64`), `armhf` or `riscv64`. |
| `--device` | Select a hardware profile that can supply architecture, boot and artifact settings. |
| `--vm-profile` | Use `qemu`, `virtualbox`, `vmware` or `hyperv` for a guest. |
| `-c`, `--config` | Supply the global JSON configuration file. |
| `--distro` | Choose a distribution profile under `configs/system/`. |
| `--variant` | Select `live`, `minimal`, `server` or `iot`. |
| `--init-system` | Debian defaults to `systemd`. Devuan defaults to `sysvinit`. Check the profile before selecting `openrc` or `runit`. |
| `-d`, `--desktop` | Select a [desktop or window manager](desktop-catalog.md). |
| `-k`, `--kernel` | Choose `generic`, `rt` or `cloud` where available. |
| `--pae`, `--no-pae` | Choose the i386 kernel variant. Non-PAE requires generic. |
| `-b`, `--bootloader` | Select `grub2-hybrid`, `grub2-uefi`, `grub2-bios` or `syslinux` where compatible. |
| `--fs-type` | Choose `ext4`, `btrfs`, `xfs` or `f2fs`. The interactive installer has its own partition choices. |

Bootable i386 targets require Bookworm or Daedalus. Bootable RISC-V targets
use the suite allowlist in `configs/architectures/riscv64.json`, starting
with Trixie and Excalibur. Profile acceptance is only the first test.

## Compose an image

| Argument | Effect |
| --- | --- |
| `-p`, `--package-profile` | Add a software group from `configs/software/`. |
| `--service-profile`, `--repo-profile` | Select service or repository profiles. Repeat or use comma-separated names. |
| `--live-profile`, `--live-user`, `--hostname` | Select a live account profile, override the username or set a hostname. |
| `--with-calamares` | Include the graphical live installer. |
| `--with-debian-installer`, `--with-di` | Add distribution-native installer components. |
| `--di-mode` | Use `live`, `netinstall` or `netboot`. Pair PXE output with `--format netboot`. |
| `--preseed` | Select a named installer configuration or a preseed path. Review any automated partitioning instructions. |
| `--with-offline-repo`, `--offline-repo-packages` | Request an embedded package repository and supply a comma-separated package list. |
| `--multimedia-codecs`, `--with-flathub`, `--with-zram` | Request codec packages, Flatpak and Flathub, or compressed swap support. |

## Run and inspect

| Argument | Effect |
| --- | --- |
| `-h`, `--help`, `--list-options` | Print syntax or list available profiles and exit. |
| `--validate` | Check the selected configuration without running the build. |
| `--mode mock`, `--mode real` | Simulate the build or construct the target as root. |
| `-f`, `--format` | Select `iso`, `netboot`, `img`, `raw`, `qcow2`, `vmdk`, `vhd`, `vhdx`, `vdi`, `tarball`, `container` or `oci`. |
| `-o`, `--output` | Set a path or prefix. A unique build name is appended. |
| `--compression` | Choose `zstd`, `xz`, `gzip` or `lz4`. Check format-specific behavior in [Artifacts](artifacts.md). |
| `--clean`, `--no-clean` | Clean the target work directory by default or retain it for diagnosis. |
| `--use-seed`, `--no-seed`, `--recreate-seed` | Reuse the bootstrap seed, bypass it or regenerate it. |
| `--force-isolated-toolchain` | Request the isolated host explicitly. Real builds already use it. |
| `--fast`, `--quick` | Select faster staging and compression settings. |
| `--tmpfs` | Use memory-backed work space. Check available memory before enabling it. |
| `--hooks-dir`, `--no-hooks` | Replace the hook root or skip hook execution, including the bundled desktop integration hooks. |
| `--no-rootfs-cleanup` | Skip transient file removal. Mount cleanup remains active. |
| `--no-manifest` | Suppress automatic checksums and package manifests. Leave this off for release builds. |
