# SPDX-License-Identifier: GPL-3.0-or-later
"""System information, storage usage, and maintenance shortcuts."""

import builtins
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import aurora_ui as ui
from PySide6.QtGui import QGuiApplication

from . import icon_cache
from .core import flatpak_cleanup, removal, snapshots
from .core.privilege import run_privileged
from .system_theme import SystemThemeAdapter
from .window_placement import build_centered


def _(text):
    return builtins._(text)


SYSTEMCTL = "/usr/bin/systemctl"
TRIM_TIMER = "fstrim.timer"
TRIM_CRON_HELPER = "/usr/libexec/acoros-enable-weekly-trim"
TRIM_CRON_DIR = Path("/etc/cron.weekly")
ICON_CACHE_HELPER = "/usr/libexec/acoros-rebuild-icon-caches"


def _uses_systemd():
    return Path("/run/systemd/system").is_dir()


def _systemd_trim_state():
    result = subprocess.run(
        [SYSTEMCTL, "show", TRIM_TIMER, "--property=LoadState,UnitFileState,ActiveState"],
        capture_output=True, text=True, timeout=5, check=True,
    )
    fields = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    if fields.get("LoadState") != "loaded" or fields.get("UnitFileState", "").startswith("masked"):
        return "unavailable"
    if fields.get("UnitFileState") == "enabled" and fields.get("ActiveState") == "active":
        return "enabled"
    return "available"


def _cron_trim_state():
    pidof = shutil.which("pidof")
    if not pidof or not TRIM_CRON_DIR.is_dir() or not (
        shutil.which("fstrim") or Path("/usr/sbin/fstrim").is_file() or Path("/sbin/fstrim").is_file()
    ):
        return "cron-unavailable"
    if subprocess.run([pidof, "-q", "cron", "crond"], timeout=5).returncode:
        return "cron-unavailable"
    if any(shutil.which(str(TRIM_CRON_DIR / name)) for name in ("fstrim", "acoros-fstrim")):
        return "enabled"
    return "available" if shutil.which(TRIM_CRON_HELPER) else "unavailable"


def _trim_state():
    state = _systemd_trim_state() if _uses_systemd() else _cron_trim_state()
    if state != "available":
        return state
    result = subprocess.run(
        ["/usr/bin/lsblk", "--list", "--bytes", "--json", "--output", "TYPE,ROTA,DISC-MAX,MOUNTPOINTS"],
        capture_output=True, text=True, timeout=5, check=True,
    )
    devices = json.loads(result.stdout)["blockdevices"]
    supports_trim = any(
        disk["type"] not in {"loop", "rom", "zram"} and disk["rota"] is False
        and (disk["disc-max"] or 0) > 0 and any(disk["mountpoints"] or ())
        for disk in devices
    )
    return "available" if supports_trim else "unsupported"


class SystemTools(ui.View):
    def compose(self):
        self.live = snapshots.is_live_session()
        self.tool_buttons = []
        if not self.live:
            self._cleanup_window()
        self.trim_confirmation = ui.Dialog(
            parent=self.application, title=_("Enable periodic TRIM?"),
            message=_("Schedule weekly TRIM for supported mounted drives? Administrator authentication is required."),
            accept_text=_("Enable"), cancel_text=_("Cancel"), on_accept=self._enable_trim,
        )
        sections = (
            (_("Overview"), self._overview),
            (_("Maintenance"), self._maintenance),
            (_("Additional software"), self._additional_software),
        )
        self.section_pages = []
        with ui.Column(padding=22, gap=12, fill_width=True, fill_height=True):
            with ui.Column(gap=4):
                ui.Text(_("AçorOS System Tools"), size=24, weight="bold", fill_width=True)
                ui.Text(_("View system information, manage maintenance, and add software."),
                        size=14, muted=True, wrap=True, fill_width=True)
            with ui.Row(fill_width=True, fill_height=True, gap=14):
                with ui.Card(width=190, fill_width=False, fill_height=True, padding=12, gap=10):
                    ui.Text(_("Browse"), size=14, weight="medium")
                    self.navigation = ui.ListBox(
                        items=[label for label, _build in sections], index=0, accessible_name=_("System Tools sections"),
                        fill_width=True, fill_height=True, on_select=self._select_section,
                    )
                with ui.Scroll(padding=2, fill_width=True, fill_height=True) as self.tools_scroll:
                    for index, (_label, build) in enumerate(sections):
                        with ui.Grid(columns=2, min_cell_width=270, gap=12, fill_width=True, visible=index == 0) as page:
                            build()
                        self.section_pages.append(page)

    def _select_section(self, index):
        if not 0 <= index < len(self.section_pages):
            return
        self.navigation.set(index=index)
        for page_index, page in enumerate(self.section_pages):
            page.set(visible=page_index == index)
        if self.tools_scroll.native is not None:
            viewport = self.tools_scroll.native.property("contentItem")
            viewport.setProperty("contentY", viewport.property("originY") or 0)

    @staticmethod
    def _card_heading(title, icon):
        with ui.Row(fill_width=True, gap=10):
            with ui.Card(width=46, height=46, padding=8, radius=10, gap=0, fill_width=False):
                ui.Icon(icon, size=28)
            ui.Text(title, size=17, weight="medium", wrap=True, fill_width=True)

    def _overview(self):
        try:
            system = platform.freedesktop_os_release().get("PRETTY_NAME", "AçorOS")
        except OSError:
            system = "AçorOS"
        details = [
            (_("Operating system"), system),
            (_("Kernel"), platform.release()),
            (_("Architecture"), platform.machine()),
        ]
        with ui.Card(width=270, stretch=1, fill_width=True, min_height=204, padding=14, gap=8):
            self._card_heading(_("System information"), "window")
            for label, value in details:
                ui.Text(f"{label} · {value}", size=13, wrap=True, fill_width=True)
            ui.Spacer(fill_width=False)
            ui.Button(
                _("Copy system information"), icon="file", variant="secondary", fill_width=True,
                on_click=lambda: QGuiApplication.clipboard().setText(
                    "\n".join(f"{label}: {value}" for label, value in details)
                ),
            )
        with ui.Card(width=270, stretch=1, fill_width=True, min_height=204, padding=14, gap=8):
            self._card_heading(_("System storage"), "folder")
            self.storage_status = ui.Text("", size=13, wrap=True, fill_width=True)
            self.storage_usage = ui.Progress(fill_width=True, accessible_name=_("Used storage"))
            self._refresh_storage()
            ui.Spacer(fill_width=False)
            ui.Button(_("Refresh storage"), icon="refresh", variant="secondary",
                      fill_width=True, on_click=self._refresh_storage)

    def _maintenance(self):
        if not self.live:
            with ui.Card(width=270, stretch=1, fill_width=True, min_height=172, padding=14, gap=8):
                self._card_heading(_("Unused APT packages"), "wrench")
                self.cleanup_status = ui.Text(
                    _("Review automatically installed dependencies that APT no longer needs."),
                    size=13, muted=True, wrap=True, fill_width=True,
                )
                ui.Spacer(fill_width=False)
                self.cleanup_button = ui.Button(
                    _("Review packages"), variant="secondary", fill_width=True, on_click=self._review_cleanup,
                )
            self.cleanup_buttons = [self.cleanup_button]
            if shutil.which("flatpak"):
                with ui.Card(width=270, stretch=1, fill_width=True, min_height=172, padding=14, gap=8):
                    self._card_heading(_("Unused Flatpak dependencies"), "wrench")
                    self.flatpak_status = ui.Text(_("Review packages"), muted=True, wrap=True, fill_width=True)
                    ui.Spacer(fill_width=False)
                    with ui.Row(fill_width=True, gap=8):
                        for scope, label in (("user", _("Personal")), ("system", _("System"))):
                            self.cleanup_buttons.append(ui.Button(
                                label, variant="secondary", fill_width=True,
                                on_click=lambda target=scope: self._review_cleanup(target),
                            ))
        if snapshots.RECOVERY_HELPER.is_file():
            if self.live:
                self._tool(
                    _("Snapshot recovery"), _("Restore an installed Btrfs system from this live session."),
                    _("Open Snapshot Recovery"), self._store_command("--live-recovery"), "save",
                )
            self._tool(
                _("GRUB repair"), _("Rebuild the boot menu or reinstall the system bootloader."),
                _("Open GRUB Repair"), self._store_command("--grub-repair"), "wrench",
            )
        if not self.live:
            if snapshots.installed_on_btrfs():
                self._tool(
                    _("System snapshots"), _("Manage snapshots of the installed Btrfs system."),
                    _("Open Snapshot Manager"), self._store_command("--snapshots"), "save",
                    lambda: snapshots.SNAPPER.is_file(), "snapper",
                )
            else:
                self._tool(
                    _("Timeshift"), _("Create and restore system backups with Timeshift."),
                    _("Open Timeshift"), ("timeshift-launcher",), "save",
                    lambda: shutil.which("timeshift-launcher"), "timeshift",
                )
            with ui.Card(width=270, stretch=1, fill_width=True, min_height=172, padding=14, gap=8):
                self._card_heading(_("Periodic TRIM"), "refresh")
                self.trim_status = ui.Text(_("Checking TRIM support…"), size=13, muted=True, wrap=True, fill_width=True)
                ui.Spacer(fill_width=False)
                self.trim_button = ui.Button(
                    _("Enable weekly TRIM"), fill_width=True, enabled=False,
                    variant="secondary", on_click=self.trim_confirmation.open,
                )
            self.application.run_task(_trim_state, on_success=self._show_trim, on_error=self._trim_error)
        self._tool(
            _("Users and groups"), _("Manage local accounts and group memberships."),
            _("Open Users and Groups"), ("users-admin",), "settings",
            lambda: shutil.which("users-admin"), "gnome-system-tools",
        )
        self._tool(
            _("BleachBit"), _("Review and clean temporary files and application caches."),
            _("Open BleachBit"), ("bleachbit",), "wrench", lambda: shutil.which("bleachbit"), "bleachbit",
        )
        self._icon_cache_card()

    def _cleanup_window(self):
        self.cleanup_plan = ()
        with ui.Window(parent=self.application, title=_("Unused APT packages"), width=640, height=480,
                       min_width=420, min_height=280, on_close=self._cancel_cleanup) as self.cleanup_window:
            with ui.Column(padding=20, gap=12, fill_width=True, fill_height=True):
                self.cleanup_title = ui.Text("", size=18, weight="bold", wrap=True, fill_width=True)
                with ui.Scroll(fill_width=True, fill_height=True):
                    self.cleanup_list = ui.Text("", wrap=True, fill_width=True)
                with ui.Row(fill_width=True, gap=8):
                    ui.Spacer(fill_width=True, fill_height=False)
                    self.cleanup_cancel = ui.Button(_("Cancel"), on_click=self.cleanup_window.close)
                    self.cleanup_remove = ui.Button(_("Remove"), variant="danger", on_click=self._apply_cleanup)

    def _cancel_cleanup(self):
        self.cleanup_plan = ()

    def _enable_cleanup(self, enabled):
        for button in self.cleanup_buttons:
            button.set(enabled=enabled)

    def _review_cleanup(self, scope=None):
        if self.cleanup_window.get("opened"):
            self.cleanup_window.open()
            return
        self.cleanup_scope = scope
        self.review_status = self.flatpak_status if scope else self.cleanup_status
        title = _("Unused APT packages")
        if scope:
            title = _("Personal Flatpaks to remove") if scope == "user" else _("System Flatpaks to remove")
        self.cleanup_window.set(title=title)
        self.cleanup_plan = ()
        self._enable_cleanup(False)
        self.review_status.set(text=_("Checking what will be removed…"))

        def ready(plan):
            self._enable_cleanup(True)
            if not plan:
                message = _("To remove: {count}").format(count=0) if scope else _("No unused APT packages found.")
                self.review_status.set(text=message)
                return
            self.cleanup_plan = plan
            self.review_status.set(text=_("To remove: {count}").format(count=len(plan)))
            self.cleanup_title.set(text=_("Remove the listed packages?") + f" ({len(plan)})")
            self.cleanup_list.set(text="\n".join(plan))
            self.cleanup_remove.set(visible=True)
            self.cleanup_cancel.set(text=_("Cancel"))
            self.cleanup_window.open()

        review = (lambda: flatpak_cleanup.plan(scope)) if scope else removal.plan_autoremove
        self.application.run_task(review, on_success=ready, on_error=self._cleanup_failed)

    def _apply_cleanup(self):
        from .catalog import PackageCatalog

        scope = self.cleanup_scope
        plan = self.cleanup_plan
        if not plan:
            return
        self.cleanup_plan = ()
        self.cleanup_window.close()
        self._enable_cleanup(False)
        self.review_status.set(text=_("Removing selected packages…"))

        def done(_result):
            self._enable_cleanup(True)
            message = _("All reviewed packages were removed.")
            self.review_status.set(text=message)
            self.application.notify(message, kind="success")
            self._refresh_storage()

        def apply():
            if scope:
                flatpak_cleanup.remove(scope, plan, lambda *_: None)
            else:
                removal.autoremove(PackageCatalog(), plan, lambda *_: None)

        self.application.run_task(apply, on_success=done, on_error=self._cleanup_failed)

    def _cleanup_failed(self, error):
        self.cleanup_plan = ()
        self._enable_cleanup(True)
        self.review_status.set(text=_("The operation failed."))
        self.cleanup_title.set(text=_("The operation failed."))
        self.cleanup_list.set(text=str(error))
        self.cleanup_remove.set(visible=False)
        self.cleanup_cancel.set(text=_("Close"))
        self.cleanup_window.open()

    def _icon_cache_card(self):
        self.icon_cache_utility = icon_cache.cache_utility()
        self.icon_cache_helper_available = shutil.which(ICON_CACHE_HELPER) is not None
        description = _("Rebuild the shared icon index used by GTK applications.")
        if not self.icon_cache_utility:
            description = _("The GTK icon cache utility is unavailable.")
        elif not self.icon_cache_helper_available:
            description = _("The system icon cache helper is unavailable.")
        with ui.Card(width=270, stretch=1, fill_width=True, min_height=172, padding=14, gap=8):
            self._card_heading(_("Icon theme caches"), "refresh")
            self.icon_cache_status = ui.Text(description, size=13, muted=True, wrap=True, fill_width=True)
            ui.Spacer(fill_width=False)
            self.personal_cache_button = ui.Button(
                _("Rebuild personal caches"), variant="secondary", fill_width=True,
                enabled=self.icon_cache_utility is not None, on_click=lambda: self._rebuild_icon_caches(False),
            )
            self.system_cache_button = ui.Button(
                _("Rebuild system caches"), variant="secondary", fill_width=True,
                enabled=self.icon_cache_utility is not None and self.icon_cache_helper_available,
                on_click=lambda: self._rebuild_icon_caches(True),
            )

    def _rebuild_icon_caches(self, system):
        self.personal_cache_button.set(enabled=False)
        self.system_cache_button.set(enabled=False)
        self.icon_cache_status.set(text=_("Rebuilding icon theme caches…"))

        def rebuild():
            if system:
                success, output = run_privileged([ICON_CACHE_HELPER], timeout=900)
                if not success:
                    raise RuntimeError(output.strip())
                return json.loads(output)
            return icon_cache.rebuild_icon_caches(self.icon_cache_utility, icon_cache.personal_icon_roots())

        def show_result(message):
            self.icon_cache_status.set(text=message)
            self.personal_cache_button.set(enabled=True)
            self.system_cache_button.set(enabled=self.icon_cache_helper_available)

        def finished(result):
            updated, failures = result["updated"], result["failures"]
            if failures:
                message = _("Rebuilt {count}. Could not rebuild: {themes}").format(
                    count=updated, themes=", ".join(failures),
                )
            elif updated:
                message = _("Icon themes rebuilt: {count}").format(count=updated)
            else:
                message = _("No installed icon themes were found.")
            show_result(message)

        def failed(error):
            message = _("Could not rebuild the icon theme caches.")
            if str(error):
                message += "\n" + str(error)
            show_result(message)

        self.application.run_task(rebuild, on_success=finished, on_error=failed)

    def _additional_software(self):
        for feature, title, description, button, icon in (
            ("codecs", _("Multimedia codecs"), _("Add support for more audio and video formats."), _("Choose codecs"), "play"),
            ("archives", _("Archive tools"), _("Work with ZIP, 7z, RAR, XZ, and Zstandard archives."), _("Choose archive tools"), "package"),
            ("hardware", _("Drivers and firmware"), _("Find packages that support your hardware."), _("Check hardware"), "settings"),
        ):
            self._tool(title, description, button, self._store_command("--extras", feature), icon)

    @staticmethod
    def _store_command(*arguments):
        return (sys.executable, "-m", "acoros_store", *arguments)

    def _tool(self, title, description, button, command, icon, available=None, package=None):
        def launch():
            if available is not None and not available():
                self._launch(self._store_command("--package", package))
            else:
                self._launch(command)

        with ui.Card(width=270, stretch=1, fill_width=True, min_height=172, padding=14, gap=8):
            self._card_heading(title, icon)
            ui.Text(description, size=13, muted=True, wrap=True, fill_width=True)
            ui.Spacer(fill_width=False)
            control = ui.Button(
                button if available is None or available() else _("Find in Software Center"),
                variant="secondary", fill_width=True, on_click=launch,
            )
        if available is not None:
            self.tool_buttons.append((control, button, available))

    def refresh_shortcuts(self):
        for control, button, available in self.tool_buttons:
            control.set(text=button if available() else _("Find in Software Center"))

    def _refresh_storage(self):
        try:
            usage = shutil.disk_usage("/")
        except OSError:
            text = _("Storage usage is unavailable.")
            self.storage_usage.set(visible=False)
        else:
            template = (
                _("{free:.1f} GiB available out of {total:.1f} GiB in the live session.")
                if self.live else _("{free:.1f} GiB available out of {total:.1f} GiB on the system drive.")
            )
            text = template.format(
                free=usage.free / 2**30, total=usage.total / 2**30,
            )
            self.storage_usage.set(visible=bool(usage.total), value=100 * usage.used / usage.total if usage.total else 0)
        self.storage_status.set(text=text)

    def _show_trim(self, state):
        self.trim_status.set(text={
            "enabled": _("Weekly TRIM is enabled."),
            "available": _("A mounted solid-state drive supports TRIM."),
            "unsupported": _("No mounted solid-state drive reports TRIM support."),
            "unavailable": _("The weekly TRIM scheduler is unavailable on this system."),
            "cron-unavailable": _("Weekly TRIM requires a running cron service and fstrim."),
        }[state])
        self.trim_button.set(enabled=state == "available")

    def _trim_error(self, error):
        self.trim_status.set(text=_("Could not check or enable weekly TRIM: {error}").format(error=error))
        self.trim_button.set(enabled=False)

    def _enable_trim(self):
        self.trim_button.set(enabled=False)
        self.trim_status.set(text=_("Enabling weekly TRIM…"))

        def enable():
            state = _trim_state()
            if state != "available":
                return state
            command = [SYSTEMCTL, "enable", "--now", TRIM_TIMER] if _uses_systemd() else [TRIM_CRON_HELPER]
            success, output = run_privileged(command, timeout=120)
            if not success:
                translated = {
                    "Administrator authentication is required.": _("Administrator authentication is required."),
                    "The cron TRIM job requires an installed system without systemd.": _(
                        "The cron TRIM job requires an installed system without systemd."
                    ),
                    "A running cron service and fstrim are required.": _("A running cron service and fstrim are required."),
                }
                raise RuntimeError(translated.get(output.strip(), output) or _("Weekly TRIM could not be scheduled."))
            return _trim_state()

        def failed(error):
            self._trim_error(error)
            self.trim_button.set(enabled=True)

        self.application.run_task(enable, on_success=self._show_trim, on_error=failed)

    def _launch(self, command):
        try:
            subprocess.Popen(command, start_new_session=True)
        except OSError as error:
            self.application.notify(_("Could not open the application: {error}").format(error=error), kind="error")


def main():
    app = ui.App(title=_("AçorOS System Tools"), width=940, height=550,
                 min_width=560, min_height=370, density="compact", design_tokens={"font_size": 13})
    with app:
        view = SystemTools(fill_width=True, fill_height=True)
    window = build_centered(app, "acoros-system-tools")
    window.activeChanged.connect(view.refresh_shortcuts)
    theme = SystemThemeAdapter(app)
    theme.start()
    return app.run()
