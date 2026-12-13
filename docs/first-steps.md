# First steps with AçorOS

Start here if you have an ISO. To create one from the project checkout, use
[Getting started](getting-started.md). The [desktop catalog](desktop-catalog.md)
lists build profiles. Published editions and their checksums appear on the
[downloads page](https://acoroslinux.github.io/acoros-builder/downloads.html)
when available.

## Verify the download

Match the edition, version and architecture to the published checksum. On
Linux, open a terminal in the download folder and substitute the actual name.

```bash
sha256sum acoros.iso
```

On macOS use `shasum -a 256 acoros.iso`. In Windows PowerShell use
`Get-FileHash .\acoros.iso -Algorithm SHA256`. Compare all 64 hexadecimal
characters. In AçorOS XFCE you can use **Verify SHA256** in Thunar and paste
the expected value. If the values differ, stop and check the download source
and version before downloading again. A matching hash establishes consistency
with that reference. Obtain it from a source you trust.

## Try a live image

1. Back up the USB drive. In an image writer, select the ISO and check the
   target model and capacity. Writing the image replaces the drive contents.
   In a VM, attach the ISO as an optical disk instead.
2. Select the USB drive or optical disk in the boot menu. Choose the live
   entry if the image offers one. An installer-only ISO starts the installer.
3. Choose **Explore the desktop** in Welcome. Check keyboard layout, display,
   sound, Wi-Fi, suspend and any peripherals you rely on. Save anything you
   want to keep outside the temporary live session.
4. The standard live profile uses `liveuser` for both login and password.
   A builder can change this. These public credentials apply only to that
   live profile. Create a separate account and password during installation.

![The AçorOS XFCE desktop](../website/assets/xfce.webp)

## Install on disk

Back up existing files before changing partitions. Connect portable devices to
power. Use **Install System** on media with Calamares, or choose the native
installer from the boot menu on media built with Debian Installer. Check the
drive model, capacity and proposed formatting actions before accepting them.
Keep the disk unlock passphrase somewhere safe if you choose encryption.

After installation, shut down or restart as instructed and disconnect the
installation medium. Verify the machine boots from its own disk. The first
login can use a different keyboard layout from the live session. Check the
layout selector if your password contains punctuation.

## Complete the first login

- Open Welcome and select **First steps**. If it has already closed, run
  `acoros-software-center --welcome` on images that include the desktop tools.
- Connect to the network. In [Software Center](software-center.md), choose
  **Check updates** and review the Updates view. The optional daily installer
  starts disabled. A desktop notification alone does not install anything.
- Review [snapshot coverage](system-tools.md) before making major changes.
  Keep separate backups of your documents, including on machines using Btrfs.
- Choose a [wallpaper](wallpaper-collection.md) and try the
  [desktop tools](desktop-tools.md). If a session fails to start, see
  [Login and sessions](login.md).

## Where to go next

| Goal | Guide |
| --- | --- |
| Add Flatpak or review a local package | [Software Center](software-center.md) |
| Check disk usage or remove unused dependencies | [Maintenance and recovery](system-tools.md) |
| Understand which installer is on an image | [Installers](installers.md) |
| Report a reproducible problem | [Troubleshooting](troubleshooting.md) |
