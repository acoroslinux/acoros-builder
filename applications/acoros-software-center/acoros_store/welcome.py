# SPDX-License-Identifier: GPL-3.0-or-later
"""Welcome users to the AçorOS desktop."""

import builtins
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import aurora_ui as ui
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication

try:
    from gi.repository import Gio, GLib
except ImportError:
    Gio = None

from . import link_viewer
from .core.snapshots import is_live_session
from .system_theme import SystemThemeAdapter
from .window_placement import build_centered


LOGO = Path("/usr/share/pixmaps/acoros.png")
WELCOME_IMAGE = Path("/usr/share/backgrounds/atlantic/coast-vila-franca-islet.jpg")
INSTALLER = Path("/usr/bin/calamares")
PKEXEC = Path("/usr/bin/pkexec")
DESKTOP_SETTINGS = {
    "xfce": "xfce4-settings-manager",
    "gnome": "gnome-control-center",
    "kde": "systemsettings",
    "plasma": "systemsettings",
    "cinnamon": "cinnamon-settings",
    "mate": "mate-control-center",
    "lxqt": "lxqt-config",
    "budgie": "budgie-control-center",
    "deepin": "dde-control-center",
}


def _(text):
    return builtins._(text)


def _session_marker(live):
    state = Path(os.environ.get("XDG_STATE_HOME", ""))
    if not state.is_absolute():
        state = Path.home() / ".local/state"
    return state / "acoros/welcome" / ("live-seen" if live else "installed-seen")


class Welcome(ui.View):
    def __init__(self, *, live, **properties):
        self.live = live
        self.can_install = live and bool(shutil.which(INSTALLER) and shutil.which(PKEXEC))
        try:
            self.release = platform.freedesktop_os_release()
        except OSError:
            self.release = {}
        super().__init__(**properties)

    def compose(self):
        with ui.Column(fill_width=True, fill_height=True):
            with ui.Column(fill_width=True, fill_height=True) as self.welcome_page:
                self._welcome_page()
            if not self.live:
                with ui.Column(fill_width=True, fill_height=True, visible=False) as self.first_steps_page:
                    self._first_steps()

        if self.can_install:
            self.install_dialog = ui.Dialog(
                parent=self.application,
                title=_("Install AçorOS?"),
                message=_("The installer will open separately so you can review the disk and installation options."),
                accept_text=_("Open installer"),
                cancel_text=_("Cancel"),
                on_accept=lambda: self._launch((str(PKEXEC), str(INSTALLER))),
            )

    def _welcome_page(self):
        if self.can_install:
            introduction = _("Take your time exploring the desktop. You can install AçorOS whenever you are ready.")
        elif self.live:
            introduction = _("Open the applications menu and take a look around the live desktop.")
        else:
            introduction = _("First steps will help you find apps, check for updates, and set up your desktop.")

        with ui.Column(padding=20, gap=12, fill_width=True, fill_height=True):
            with ui.Card(fill_width=True, fill_height=True, padding=26, gap=20, radius=20):
                ui.Spacer(fill_width=False)
                with ui.Row(fill_width=True, gap=24):
                    with ui.Column(width=390, fill_width=True, gap=12):
                        ui.Text(_("Welcome to AçorOS"), size=34, weight="bold", fill_width=True)
                        ui.Text(_("Make yourself at home."), size=18, weight="medium", fill_width=True)
                        ui.Text(introduction, size=15, fill_width=True)
                    if WELCOME_IMAGE.is_file():
                        with ui.Column(width=320, fill_width=True, gap=6):
                            ui.Image(source=WELCOME_IMAGE.as_uri(), width=320, height=180, fill_width=True)
                            ui.Text(_("Vila Franca do Campo, São Miguel"), size=12, muted=True, fill_width=True)
                    elif LOGO.is_file():
                        ui.Image(source=LOGO.as_uri(), width=112, height=112, fill_width=False)

                with ui.Row(fill_width=True, gap=8):
                    ui.Button(
                        _("Explore the desktop") if self.live else _("First steps"),
                        icon="forward", fill_width=False,
                        on_click=self.application.close if self.live else lambda: self._show_first_steps(True),
                    )
                    if self.can_install:
                        ui.Button(_("Install AçorOS"), variant="secondary", fill_width=False,
                                  on_click=lambda: self.install_dialog.open())
                    ui.Spacer(fill_width=True, fill_height=False)
                ui.Spacer(fill_width=False)
            self._project_links()

    def _first_steps(self):
        software = (sys.executable, "-m", "acoros_store")
        actions = [
            (_("Software Center"), _("Find and install applications."), "package", software),
            (_("Check for updates"), _("See which updates are available."), "refresh", (*software, "--updates")),
        ]
        for desktop in os.environ.get("XDG_CURRENT_DESKTOP", "").casefold().split(":"):
            command = DESKTOP_SETTINGS.get(desktop)
            if command and shutil.which(command):
                actions.append(
                    (_("Desktop settings"), _("Personalize your desktop."), "settings", (command,))
                )
                break

        with ui.Column(padding=20, gap=12, fill_width=True, fill_height=True):
            ui.Text(_("First steps"), size=30, weight="bold", fill_width=True)
            for label, description, icon, command in actions:
                with ui.Card(fill_width=True, padding=12, radius=12):
                    with ui.Row(fill_width=True, gap=12):
                        ui.Icon(icon)
                        with ui.Column(gap=3, fill_width=True):
                            ui.Text(label, size=16, weight="medium", fill_width=True)
                            ui.Text(description, size=13, fill_width=True)
                        ui.Button(_("Open"), variant="secondary", fill_width=False,
                                  on_click=lambda target=command: self._launch(target))
            ui.Spacer(fill_width=False)
            with ui.Row(fill_width=True, gap=8):
                ui.Button(_("Back"), icon="back", variant="secondary", fill_width=False,
                          on_click=lambda: self._show_first_steps(False))
                ui.Spacer(fill_width=True, fill_height=False)
                ui.Button(_("Explore the desktop"), icon="forward", fill_width=False,
                          on_click=self.application.close)

    def _show_first_steps(self, visible):
        self.welcome_page.set(visible=not visible)
        self.first_steps_page.set(visible=visible)

    def _project_links(self):
        links = (
            (_("Project website"), "HOME_URL", "globe"),
            (_("Documentation"), "DOCUMENTATION_URL", "file"),
            (_("Report an issue"), "BUG_REPORT_URL", "wrench"),
        )
        with ui.Grid(columns=3, min_cell_width=175, gap=8, fill_width=True):
            for label, key, icon in links:
                url = QUrl(self.release.get(key, ""), QUrl.ParsingMode.StrictMode)
                available = url.isValid() and url.scheme() == "https" and bool(url.host()) and not url.userInfo()
                ui.Button(label, icon=icon, icon_size=16, padding=10, variant="secondary", fill_width=True,
                          enabled=available, on_click=lambda link=url: self._open_link(link))

    def _open_link(self, url):
        address = url.toString(QUrl.ComponentFormattingOption.FullyEncoded)
        if Gio is not None:
            preferred = Gio.AppInfo.get_default_for_uri_scheme(url.scheme())
            browsers = [preferred, *Gio.AppInfo.get_all_for_type(f"x-scheme-handler/{url.scheme()}")]
            for browser in browsers:
                if not isinstance(browser, Gio.DesktopAppInfo) or browser.get_boolean("Terminal"):
                    continue
                if "WebBrowser" not in (browser.get_categories() or "").split(";"):
                    continue
                try:
                    if browser.launch_uris([address], None):
                        return
                except GLib.Error:
                    continue
        if link_viewer.is_available():
            try:
                subprocess.Popen([sys.executable, "-m", "acoros_store.link_viewer", address], start_new_session=True)
                return
            except OSError:
                pass
        QGuiApplication.clipboard().setText(address)
        self.application.notify(_("Could not open the link. It was copied to the clipboard."), kind="info")

    def _launch(self, command):
        try:
            subprocess.Popen(command)
        except OSError as error:
            self.application.notify(_("Could not open the application: {error}").format(error=error), kind="error")


def main(*, autostart=False):
    live = is_live_session()
    marker = _session_marker(live)
    if autostart and marker.exists():
        return 0
    app = ui.App(title=_("AçorOS Welcome"), width=820, height=485,
                 min_width=600, min_height=475, density="compact")
    with app:
        Welcome(live=live, fill_width=True, fill_height=True)
    build_centered(app, "acoros-welcome")
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        with marker.open("x"):
            pass
    except FileExistsError:
        if autostart:
            return 0
    except OSError:
        pass
    theme = SystemThemeAdapter(app)
    theme.start()
    return app.run()
