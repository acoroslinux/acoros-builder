# Build recipes

Run these commands from the repository root. Start with
[host setup](getting-started.md). Each recipe uses `--validate` to check a
selection without starting a build. Validation cannot confirm that a mirror
still has every dependency or that a machine will boot.

## Debian live ISO with XFCE and Calamares

```bash
python3 cli.py amd64 --distro debian-13 --variant live --desktop xfce --with-calamares --format iso --mode real --validate
```

To build that image after validation, run the following command on a prepared
host. Wait for any other real build in the checkout to finish.

```bash
sudo python3 cli.py amd64 --distro debian-13 --variant live --desktop xfce --with-calamares --format iso --mode real
```

Find the final path in the build summary. Check the SHA256 sidecar, attach the
ISO to a VM, then verify the live desktop and the installed system independently.
Log out of XFCE to see the [Atlantic LightDM greeter](login.md).

## Devuan live ISO with LXQt

```bash
python3 cli.py amd64 --distro devuan-6 --init-system sysvinit --variant live --desktop lxqt --with-calamares --format iso --validate
```

Test the LXQt panel, PCManFM-Qt, QTerminal, notification agent and SDDM after
logout. Verify audio and the update scheduler on the selected init system.

## Plasma with Flatpak support

```bash
python3 cli.py amd64 --distro debian-13 --variant live --desktop kde --with-calamares --with-flathub --validate
```

Check the system and personal Flatpak scopes separately. Enabling Flathub
in the image leaves daily automatic installation opt-in.

## Native installer and network deployment

```bash
python3 cli.py amd64 --distro debian-13 --variant live --desktop mate --with-debian-installer --validate
python3 cli.py amd64 --distro debian-13 --di-mode netinstall --format iso --validate
python3 cli.py amd64 --distro debian-13 --di-mode netboot --format netboot --validate
```

The first command prepares a live installation path. The other two select
network installers that do not copy the customized live desktop. See
[Installers](installers.md) for preseeding and boot requirements.

## Virtual disks and root filesystems

```bash
python3 cli.py amd64 --distro debian-13 --desktop xfce --vm-profile qemu --format qcow2 --validate
python3 cli.py amd64 --distro devuan-6 --variant minimal --format tarball --validate
python3 cli.py amd64 --distro debian-13 --variant minimal --format oci --validate
python3 cli.py --device generic-arm64-uefi --distro debian-13 --format img --validate
```

Use a disk image for a preassembled guest, a tarball for a filesystem tree
or an OCI archive for an image-layout consumer. Check [ARM readiness](arm-devices.md)
before using a board-specific device. Verify firmware separately.

## Compare two builds

Keep the command, Git revision, distribution suite, architecture, installer,
build ID and package manifest for each run. Compare manifests before blaming
a theme or desktop change. Mirror contents can change between builds.
Use `--output` to choose a prefix and keep results outside `workdir/`.
See [Output formats](artifacts.md) and [Troubleshooting](troubleshooting.md).
