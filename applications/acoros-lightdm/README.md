# AçorOS Atlantic for LightDM

The selected display manager profile installs this GTK 3 greeter on LightDM
images. LightDM handles authentication through PAM and starts the selected
session. Press Escape to cancel an authentication prompt.

## Verification

Run `pytest -q tests/test_atlantic_lightdm.py` from the project root.
The tests simulate authentication. Before release, check a Debian and a
Devuan image in a VM. Verify live autologin, log out, change keyboard layout,
retry a failed login, and start the selected session. After installation,
repeat the login checks with the installed account and verify the power
confirmation dialogs.

## Recovery

The standard LightDM GTK greeter remains installed. If Atlantic cannot
start, use a text console to select the original greeter and reboot after
saving any open work.

```sh
sudo mv /etc/lightdm/lightdm.conf.d/90-acoros-atlantic.conf /etc/lightdm/90-acoros-atlantic.disabled
sudo reboot
```

Move the file back to its original location to re-enable Atlantic.

## Image integration

The loader applies the selected display manager's greeter settings after
distribution overrides. See [Login and sessions](../../docs/login.md) for
the XFCE live preview, the difference between session selection and screen
locking, and the recovery procedure. The shared Qt theme for KDE and LXQt
is under `configs/assets/atlantic-sddm/`.
