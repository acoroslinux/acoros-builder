# Maintenance and recovery

Open **AçorOS System Tools** from the desktop menu or run
`acoros-software-center --system-tools`. Available actions depend on installed
packages, the filesystem and whether you booted live media.

## Inspect the system

**Overview** shows the operating system, kernel, architecture and storage
usage. Refresh storage after a cleanup. Review copied information for private
details before attaching it to a report.

**Additional software** offers optional software groups. You can also open a
specific group directly. Review the proposed packages before installation.

| Command | Purpose |
| --- | --- |
| `acoros-software-center --extras codecs` | Media codec packages |
| `acoros-software-center --extras archives` | Archive utilities |
| `acoros-software-center --extras hardware` | Hardware support suggestions |

## Choose a maintenance action

| Situation | Action | What to check first |
| --- | --- | --- |
| An application was removed | Unused APT packages | Review every candidate and architecture. Cancel if a package is still needed. |
| Unused Flatpak runtimes remain | Unused Flatpak dependencies | Check Personal and System separately, including runtime branches. |
| A supported SSD needs periodic discard | Periodic TRIM | Check the device and existing schedule before enabling weekly TRIM. |
| A theme displays missing icons | Rebuild icon caches when available | Check that the selected icon theme and its fallbacks are installed. |
| A package change needs a recovery point | System snapshots | Check Btrfs layout, Snapper configuration and free space. |

Dependency cleanup is manual. Daily automatic installation does not approve
a removal list for you. If another package transaction changes the list,
review it again. [Software Center](software-center.md) describes the checks.

## Protect an installed system

1. Keep an independent backup of important data. A snapshot on the same
   drive cannot recover from drive failure.
2. Open **Snapshot Manager** with `acoros-software-center --snapshots`.
   Inspect the detected Btrfs subvolumes and enable protection where needed.
   A separately mounted home directory has separate coverage.
3. Create a manual snapshot before risky changes. Check that the snapshot
   appears under the expected subvolume. Review free space periodically.
4. If a protected package operation stops during snapshot creation, inspect
   the operation log and resolve the snapshot error before retrying.

## Decide how to recover

When the installed system still starts, prefer a trial boot. Select a root
snapshot and use **Add to GRUB**. Reboot into the trial entry and check
the kernel, applications and mounts before considering **Restore system**.
The restore path requires a compatible root layout and boot files. Read
[Snapshot protection](software-center.md) for the constraints.

If the desktop cannot boot, start compatible live media. Under
**Maintenance**, open **Snapshot Recovery** or use
`acoros-software-center --live-recovery`. Identify the installed filesystem
and intended snapshot by device and subvolume. Stop if the target is unclear.
For a bootloader problem, **GRUB Repair** is a separate tool available via
`acoros-software-center --grub-repair`. Check the firmware boot mode and
target disk before authorizing any write. Repairing a bootloader does not
restore deleted files.

After recovery, boot from the installed disk, verify the root and home mounts
with `findmnt /` and `findmnt /home`, then confirm the account, network and
package status before deleting any recovery points.
