# AçorOS Software Center

Open **AçorOS Software Center** from the application menu or run
`acoros-software-center`. The Aurora UI client manages APT packages and
optional Flatpak applications. Availability depends on the selected suite
and build hooks. For disk maintenance, see [System Tools](system-tools.md).

## Find and install software

The application keeps its package catalog in SQLite under the user's XDG cache
directory and loads it in pages. The interface uses a category sidebar, a
searchable package catalog, and a details panel. Category filters work across
APT and Flatpak packages, with dedicated Installed, Updates, and Flatpak views.
Install, remove, update, and repository-refresh output appears in a separate
operation dialog that can be reopened while the application remains open.

## Settings and software sources

The Settings window offers optional update checks at startup and a preference
to include Flatpak applications in general results. Startup checks use the
background APT refresh service on AçorOS and leave the operation log closed.
The status bar and update count show the result without changing the current
search or category. Software Sources lists
APT entries and Flatpak remotes. The APT editor adds deb822 `.sources` files
and edits existing `.list` and `.sources` files. It imports public OpenPGP keys into
dedicated keyrings under `/etc/apt/keyrings` after fingerprint confirmation.
Use `Signed-By` to associate an imported key with its repository.
Software Sources can install the Flatpak client through APT, add Flathub,
enable or disable Flatpak remotes, and remove remotes when no installed
applications depend on them. System-wide changes use `pkexec` when available;
`sudo -A` is used only if `pkexec` is not installed. The application never
collects or stores passwords and delegates sudo authentication to its configured
askpass program.

### Flatpak launchers in the desktop menu

The image prepares the user and system Flatpak export directories before
the XFCE panel starts. Flatpak itself remains optional. After installing
your first application, reopen the menu and search for the application name.
To check both locations in a terminal, run

```sh
printf '%s\n' "$XDG_DATA_DIRS" | tr ':' '\n' | grep '/flatpak/exports/share'
```

On older images, if the paths are missing after enabling Flatpak, sign out
and back in once. You can also use `flatpak list --app` to find the application
ID and `flatpak run APP_ID` to launch it in the current session.

### Appearance and preferences

The interface always follows the active desktop theme. Preferences are stored in
`$XDG_CONFIG_HOME/acoros/software-center/settings.json` (or
`~/.config/acoros/software-center/settings.json` when `XDG_CONFIG_HOME` is unset).

## Refresh the right data

The indicator menu's **Check for updates** reads the current APT lists and
checks Flatpak candidates. **Refresh APT** requests an authorized index
download. The scheduled indicator can request a background refresh.
Inside the Software Center, Check for updates refreshes APT and configured Flatpak metadata before listing
available updates. The operation window stays open with the APT output,
Flatpak messages and final count. Close it to browse the Updates view.
Package installations, removals and updates display a completion message
and append the result to the operation log.

**Update system** refreshes sources and simulates `apt-get dist-upgrade`.
This allows APT to install new dependencies from configured repositories.
If packages must be removed, review the additional list before confirming.
Cancel to stop before applying either APT or Flatpak updates. The APT
transaction rejects unapproved removals. Daily automatic updates continue
to use a conservative upgrade without removals or new dependencies.

Flatpak support is activated when Flatpak is installed and remotes are
configured. Builder images that include `--with-flathub` install Flatpak and
configure Flathub. Refresh catalog reindexes the metadata already present on
the system without contacting repositories.

For a single APT installation or package update, an APT-only selection, or
an optional software bundle, one authorization covers snapshots and the APT
transaction. Mixed APT and Flatpak selections can require separate permissions.
Installing Flatpak and adding the official Flathub remote from Software Sources
also uses a single authorization.

## Review a local DEB

Select **Install with AçorOS Software Center** in Thunar or run
`acoros-software-center --install-deb "/path/to/package.deb"`. Use a regular
local file. The review shows the path, SHA256, package version and simulated
APT changes. Compare the digest with a trusted source. A package can execute
administrator scripts during installation.

Cancel if the origin or proposed changes are unexpected. After authorization
the helper stages the file again, compares its hash and repeats the APT
simulation before the snapshot step. A changed archive or plan requires a new
review. If APT does not select the local archive, check the installed version.
A local package can still require network access to fetch dependencies.

## Resolve a dependency conflict

For supported APT selections, the store can try a simulation without
recommended packages and consult Aptitude if available. APT checks each
candidate. Use **Next option** to compare up to three plans. Check the
omitted targets and dependency changes before **Apply this plan**.
Flatpak selections stay pending. Plans requiring removals or downgrades
need separate review. Automatic updates never select a conflict solution.

## Unused Flatpak dependencies

On an installed system with Flatpak, open **AçorOS System Tools → Maintenance →
Unused Flatpak dependencies**. Choose **Personal** or **System**. Review the
full runtime references, including architecture and branch, before selecting
**Remove**. Flatpak identifies unused runtimes and respects pins. The tool
checks the list again and rejects additional transaction operations. It keeps
applications and personal data. Cleanup is manual and follows snapshot policy.

## Unused APT packages

On an installed system, open **AçorOS System Tools → Maintenance → Unused APT
packages** and select **Review packages**. This simulates APT autoremove and
lists each candidate with its architecture. Cancel if you want to keep any
of the listed packages. Review alone never removes anything.

Selecting **Remove** checks the list again and uses the existing snapshot
and administrator authorization workflow. A transaction hook rejects a
different removal list. The operation does not request a configuration purge
or remove Flatpak runtimes. Daily updates never invoke this cleanup.

## Optional daily installation

Open **Settings → Daily automatic updates** on an installed system. All three
switches start off. Checking for updates at startup is a separate preference.
The switches are unavailable in preview and live sessions.

| Switch | Effect |
| --- | --- |
| Install APT updates for this computer | Refresh APT and run a conservative upgrade of installed packages from configured sources. |
| Install system Flatpak updates | Update system applications and runtimes. |
| Install my Flatpak updates | Update personal applications and runtimes during the user's session. |

Changing either computer-wide switch requires administrator authentication.
The personal setting belongs to the current account. Its first check can run
immediately. A system job checks hourly at minute 17. Each enabled scope
runs at most once per 24 hours, including failed attempts. Turning a switch
off prevents future runs and does not interrupt an installation in progress.
The scheduler does not reboot the computer. These settings do not disable
third-party schedulers. Automatic jobs may download data on battery power or
metered networks.

APT uses upgrade without removals or new dependencies. Locally modified
configuration files are kept on conflicts. Held packages and changes requiring
manual intervention may remain pending. A configured external APT periodic
unattended upgrade policy takes precedence. Protected system subvolumes require
successful Snapper snapshots before installation. Personal Flatpak installations
on protected subvolumes require a manual update to obtain snapshot privileges.
Other filesystems can receive updates without snapshots.

Use `acoros-updates --automatic` to see the effective switches and last attempt
for each scope. An interrupted job is marked on the next scheduler pass.
Review the package manager state before turning that scope off and on to
resume. A failed or deferred attempt can also be handled manually in the
Software Center.

## Desktop update indicator

The AçorOS Update Indicator starts through XDG autostart. GNOME uses the
AppIndicator extension. Sessions without a tray can still receive notifications
when a desktop notification service is running. Select the tray icon
to review updates in the Software Center. Its menu also offers a check, an
operation log and a way to quit for this session.

Under **Settings → Updates → Automatic check interval**, choose
30 minutes, 1, 3, 6, 12, 24 or 48 hours, weekly, or disabled. The default is
24 hours. The running indicator reads changes within about ten seconds and
accounts for the age of the last APT refresh. Shortening the interval can trigger a check
immediately. Disabling scheduled checks leaves manual checks, the Software
Center startup preference and daily installation settings unchanged.

When enabled, the indicator checks when due at login and while running. It
retries incomplete checks after one hour or the chosen interval, whichever is
shorter. It also checks when APT lists change or a scheduled installation
finishes. At each scheduled interval the indicator requests a background
APT index refresh through the system service. The service reuses a successful
AçorOS refresh from the last 30 minutes. Otherwise it checks network availability
and runs `apt-get --error-on=any update`. The user session then checks APT
candidates and Flatpak applications. An unsuccessful refresh produces an
incomplete check instead of an all-clear notification. Scheduled checks never
prompt for a password or install updates. Select **Refresh APT** to request an administrator-authorized
download of APT lists followed by a candidate check. **Check updates** inside
the Software Center also refreshes configured Flatpak metadata.

A blue badge indicates a check, amber indicates available updates and red
indicates a failed check. A question mark beside a source means its count is
unknown. An APT question mark in the title means the recorded refresh time
is missing, over a day old or in the future. A zero count only describes the
lists that were checked. After a complete check, the desktop notification
shows the number of available updates. When none remain, the indicator
confirms that the system is up to date only if the APT refresh stamp is less
than a day old. Clicking the notification opens the Updates view. The
indicator uses the desktop
notification service with a tray fallback. Unchanged results do not repeat alerts.

The following commands work without loading the desktop interface.

| Command | Result |
| --- | --- |
| `acoros-updates --automatic` | Read the installation switches and most recent attempts. |
| `acoros-updates --status` | Read the latest summary and whether another check is due. |
| `acoros-updates --check` | Run a candidate check and save the result. Exit status 1 indicates an incomplete check or an error. |
| `acoros-updates --refresh` | Request an interactive APT refresh, then check candidates. Exit status 2 indicates a refresh failure or refusal. |
| `acoros-updates --history` | Read up to 30 summaries, newest first. |

Output is JSON. The status field `interval_minutes` is zero when periodic
checks are disabled. Times are Unix seconds. A null count means that the query
failed. On partial results, available counts only known candidates. The total
groups identical application IDs across Flatpak scopes and APT packages by
name, as in the catalog. Flatpak runtimes are outside this count.

The Software Center and indicator share check summaries in
`$XDG_STATE_HOME/acoros/updates.sqlite3` (default
`~/.local/state/acoros/updates.sqlite3`). This history contains counts,
timestamps and a fingerprint for detecting changes. It is not a log of
installed transactions. See the [update architecture](update-architecture.md)
for the service contract and planned extensions.

## Snapshot protection

On an installed Btrfs system with Snapper, the AçorOS Snapshot Manager is
available from the system menu and from Configuration in the Software Center.
Enable protection for each detected subvolume you want to cover. The manager uses
Snapper to create, list, and delete snapshots. It also shows the free space on
the selected filesystem.

The Software Center creates one snapshot per protected subvolume before
installing, updating, or removing packages, including system and user Flatpak
installations. A failed snapshot stops the package operation. The operation
log reports any paths without protection. Automatic snapshots use Snapper's
number cleanup policy with a limit of 10 per subvolume and a minimum age of
30 minutes. Manual snapshots stay until deleted.

Select a root snapshot and choose **Add to GRUB** to prepare a writable trial
copy. Select its entry in GRUB after restarting. **Restore system** prepares
the selected root for the next boot and adds an **AcorOS (before restore)**
GRUB entry. It retains the original root and a bootable copy of the previous
system. Restart after the manager reports success.

Recovery supports a named Btrfs root subvolume, a separate mounted `/home`,
and kernel and GRUB files stored on the root subvolume. It preserves the
current mount configuration and keeps separately mounted filesystems in use,
including during trial boots. The selected snapshot must contain a matching
kernel, initramfs, and kernel modules.

## Desktop integration and packaging

While open, the interface follows desktop appearance settings without assuming
XFCE. It reads GTK settings from the active desktop's settings service, XSettings
daemons, GTK configuration files, or `GTK_THEME`; Qt-oriented desktops and
explicit Qt platform themes use the native Qt palette, with KDE color schemes
read from `kdeglobals`. Standalone window managers can provide GTK preferences
through XSettings or the standard GTK settings files. The application checks
for appearance changes every five seconds and updates the Aurora palette
without restarting.

The selected Aurora UI Debian package and its source distribution are bundled
under `configs/custom_files/`. The `chroot/05-install-acoros-software-center.sh`
hook checks whether the package dependencies are available for the selected
APT suite. If they are unavailable, it omits the launcher and application from
that image. The hook installs Aurora UI without recommendations and lets APT
resolve its declared Qt and PySide6 dependencies.

When updating Aurora UI, replace both the Debian package and matching source
archive in `configs/custom_files/`, then update this documentation if the
version or dependency requirements change. The bundled Aurora source archive
is retained in `/usr/share/doc/acoros-software-center/source/` alongside the
installed copyright notice.

The reused package model and APT backend retain the PeppermintOS Team notices
and GPL-3.0-or-later licensing. Aurora UI is a separate GPL-3.0-only
dependency. See the installed copyright information and bundled source archive.

The interface is composed in Python through Aurora UI and rendered by Qt Quick.
Aurora provides Qt-backed dock panels, dialogs, secondary windows, tables, and
system theming. Add reusable controls to Aurora when the software center needs
capabilities beyond its current component set.
