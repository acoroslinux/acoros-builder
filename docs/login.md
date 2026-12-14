# Login and sessions

A display manager handles sign-in. A session locker protects a running
desktop. To test a greeter, **log out** after saving your work. Locking
Plasma tests the Plasma locker. Automatic login can bypass the greeter.

![Atlantic LightDM on the XFCE live desktop in VirtualBox](images/xfce-lightdm.png)

The XFCE live image can show **Default Xsession** in the selector. That
entry uses the distribution's default X session. For an explicit XFCE test,
choose **Xfce Session** if listed, sign in and check the running session
with `echo "$XDG_CURRENT_DESKTOP"`. The session list comes from LightDM.

## XFCE screen locking

On Debian 13, Devuan 6 and newer XFCE images, **Lock Screen** uses
`xfce4-screensaver` inside your session. Move the mouse or press a key
to reveal the unlock prompt. Enter your account password to resume.
**Log Out** ends the session and returns to Atlantic LightDM.
Debian 12 and Devuan 5 images still use `light-locker` and show LightDM
when unlocking.

To test, open a text editor, run `xflock4` from a terminal and unlock
the desktop. Check that the same editor window remains open. Test
suspend and resume separately on supported hardware.

## Which screen should appear?

| Selected profile | Sign-in screen | Where defaults come from |
| --- | --- | --- |
| XFCE, LXDE, MATE, Cinnamon and other LightDM profiles | Atlantic GTK 3 greeter | `configs/display-managers/lightdm.json` |
| KDE Plasma and LXQt | Atlantic Qt Quick theme for SDDM | `configs/assets/atlantic-sddm/` |
| GNOME | GDM | Distribution session and GDM configuration |
| Other SDDM profiles | Distribution theme unless explicitly configured | Desktop and distribution profile |

Check the resolved manager when changing suite. For example, Budgie switches
from LightDM to SDDM on newer profiles. The Atlantic SDDM hook selects only
`kde` and `lxqt`. Both Atlantic designs use
`/usr/share/backgrounds/atlantic/acoros-yaru-dark-default.png`.
Changing a personal wallpaper does not change the system sign-in background.

## Sign in with LightDM

1. Select the session and keyboard layout at the top. Check the layout before
   entering a password. Changing it clears the password field.
2. Enter the account name if empty. LightDM can supply a selected account or
   hide user suggestions. Press Enter to move to the password field.
3. Enter the password and choose **Login**. Follow any additional
   authentication prompts. Press Esc to cancel an active challenge.
4. **Reboot** and **Shutdown** appear when LightDM permits those actions.
   Each one asks for confirmation.

The greeter runs under the display manager. It uses Python, GTK 3, Cairo
and the LightDM GObject bindings. LightDM manages the PAM conversation and
starts the selected session after authentication. The active selection lives
in `/etc/lightdm/lightdm.conf.d/90-acoros-atlantic.conf` separately from
live autologin. The desktop entry is
`/usr/share/xgreeters/acoros-atlantic.desktop` and the executable is
`/usr/libexec/acoros-atlantic`.

## Recover the original GTK greeter

If login loops or the greeter cannot draw, use a text console on the installed
system, for example Ctrl+Alt+F3. Sign in with an administrator account.
Check the files and logs first.

```bash
cat /etc/X11/default-display-manager
ls -l /usr/share/xgreeters/
sudo lightdm --show-config
sudo tail -n 80 /var/log/lightdm/lightdm.log
```

If the log file is absent on a systemd system, inspect
`journalctl -b -u lightdm`. The standard GTK greeter is retained. If the
Atlantic override is active and the standard greeter is present, move the
override out of the configuration directory. Save work in every session
before rebooting.

```bash
sudo mv /etc/lightdm/lightdm.conf.d/90-acoros-atlantic.conf /etc/lightdm/90-acoros-atlantic.disabled
```

After fixing the problem, reverse the move and reboot when ready.

```bash
sudo mv /etc/lightdm/90-acoros-atlantic.disabled /etc/lightdm/lightdm.conf.d/90-acoros-atlantic.conf
```

## SDDM on Plasma and LXQt

Select a session and layout above the clock. Availability of Plasma Wayland
and X11 depends on the installed session files. A greeter running on X11 can
launch a Wayland session. Check `echo "$XDG_SESSION_TYPE"` inside the desktop.

The build hook installs the shared theme under `/usr/share/sddm/themes/acoros`,
sets `Current=acoros` in `/etc/sddm.conf.d/90-acoros-theme.conf` and reads
the Qt version from Breeze on KDE or Debian Maui on LXQt. If the distribution
theme appears, check the override, `metadata.desktop`, `Atlantic.qml` and
the wallpaper path. A local `/etc/sddm.conf` can override drop-ins.

See [desktop validation](desktop-validation.md) for what has been tested.
