# Desktop tools

## Welcome and the panel

Welcome detects the session type. A live session offers exploration and, when
available, an installer. An installed session offers first steps. The
`--autostart` path remembers the first launch per account and session type.
Open Welcome explicitly to revisit it.

The AçorOS bird in the notification area belongs to the update indicator.
Open it to review candidates, start a check or inspect the operation log.
Quitting the indicator ends it for the current session. Use Software Center
settings to change the check interval or automatic installation policy.
See [how the indicator counts updates](software-center.md).

## Built with Aurora UI Studio

AçorOS uses **Aurora UI Studio for Qt Quick** to describe desktop interfaces
in Python. Aurora generates the QML that Qt Quick renders. You can see the
same controls in three everyday tasks.

| Application | Try it | Python source |
| --- | --- | --- |
| Welcome | Open **First steps** on an installed system. | [welcome.py](https://github.com/acoroslinux/acoros-builder/blob/main/applications/acoros-software-center/acoros_store/welcome.py) |
| [Software Center](software-center.md) | Search for a package and review its status. | [app.py](https://github.com/acoroslinux/acoros-builder/blob/main/applications/acoros-software-center/acoros_store/app.py) |
| [System Tools](system-tools.md) | Open **Overview** to inspect storage usage. | [system_tools.py](https://github.com/acoroslinux/acoros-builder/blob/main/applications/acoros-software-center/acoros_store/system_tools.py) |

The image builder uses the bundled Aurora Debian package. You do not need
to install anything from PyPI to use these applications.

To build your own interface, start with the
[Aurora tutorials](https://acoroslinux.github.io/Aurora_ui_studio/) or browse
the [library source](https://github.com/acoroslinux/Aurora_ui_studio).
For experiments in a separate Python virtual environment, the
[PyPI package](https://pypi.org/project/aurora-ui-studio/) is named
`aurora-ui-studio` and the Python import is `import aurora_ui`.

## XFCE and Thunar

The power button beside the clock opens a shutdown confirmation with a
countdown. Choose **Cancel** to keep working. XFCE Terminal starts with
11-point Monospace and an underline cursor. Adjust either setting in the
terminal preferences without changing the desktop font.

Right-click **one local item** in Thunar. The selection determines the menu.
The builder extends the distribution's existing actions, so a native action
such as **Open Terminal Here** remains available when provided upstream.

| Action | Select | Result |
| --- | --- | --- |
| Open as Administrator | Folder | Opens an authenticated GVfs `admin://` location in Thunar. |
| Edit as Administrator | Text file | Opens the administrative URI in Mousepad. |
| Copy Absolute Path | File or folder | Copies the full path without added shell quoting or a newline. |
| Create Symbolic Link… | File or folder | Choose a destination and link name. An existing file is never replaced. |
| Make Executable | Text or other file | Adds owner execute permission to a regular file. It refuses symbolic links and does not run the file. |
| Search in This Folder | Folder | Starts Catfish with that folder as the search path. |
| Verify SHA256 | File | Calculates a checksum and compares it with a pasted hash or checksum line. |
| Mount ISO | `.iso` or `.ISO` image | Opens GNOME Disk Image Mounter in its default read-only mode. |
| Install with AçorOS Software Center | `.deb` or `.DEB` package | Opens a [review of the local package](software-center.md) before installation. |
| Open Terminal as Administrator | Folder | Opens XFCE Terminal and requests an administrator shell in that directory through Polkit. |

Use the regular terminal for everyday work. Only open a privileged shell in
a trusted directory and run `exit` when done. A copied path may contain spaces
or shell characters. Use your terminal's quoting facilities before executing
a command. Unmount a mounted image from the file manager when finished.

### When a menu entry is missing

Check the file type, filename extension and selection size. A remote location
may lack a local path. Check **Edit → Configure custom actions** and
`~/.config/Thunar/uca.xml`. The builder seeds new accounts from
`/etc/skel/xfce/.config/Thunar/uca.xml` before the desktop merge.
Rebuilding an ISO leaves existing home directories unchanged. Preserve custom
entries before importing any defaults. Administrator actions require a
running authentication agent. The DEB action also needs the Software Center.

## Plasma and LXQt

Plasma uses Dolphin and Konsole. LXQt uses PCManFM-Qt, QTerminal and Openbox.
Use each file manager's native menu. The Thunar actions belong to XFCE.
On any desktop with the store installed you can open a local archive with
`acoros-software-center --install-deb "/path/to/package.deb"`.

Plasma excludes Discover, its fwupd backend, Konqueror and Plasma Welcome
in the desktop profile. The separate `fwupd` package remains requested.
LXQt excludes KDE System Settings and Xfwm4. The LXQt build also omits a
group of chat clients and media players, including HexChat, Qmmp, SMPlayer
and mpv. Those build-only exclusions expire before packaging. See
[package policy](configuration.md) before adjusting a profile.

## Other sessions

LXDE keeps PCManFM and LXPanel. Cinnamon and MATE use their own file managers
and desktop preferences. On standalone window managers, check XDG autostart,
the notification service and the Polkit agent separately if an application
opens but its background integration is missing.

![The AçorOS Cinnamon desktop](../website/assets/cinnamon.webp)
