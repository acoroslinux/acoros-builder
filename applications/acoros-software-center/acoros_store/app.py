# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""Aurora UI front end for the AçorOS APT software catalog."""

from __future__ import annotations

import argparse
import builtins
import os
import re
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from functools import partial
from pathlib import Path
from threading import Lock

import aurora_ui as ui
from PySide6.QtCore import QObject, QTimer, QUrl, SIGNAL
from PySide6.QtGui import QGuiApplication

from .i18n import setup_gettext

setup_gettext()

from .batch_install import install_selection
from .catalog import PackageCatalog
from .core import Package, PackageState
from .core import snapshots, update_history
from . import apt_resolution, apt_transaction, automatic, local_deb
from .core.removal import plan_dist_upgrade, plan_removal, remove_selection
from .feature_packages import FEATURES, feature_choices, simulate_install
from .repositories import inspect_signing_key, list_apt_sources, read_apt_source, save_apt_source, save_signing_key
from .system_theme import SystemThemeAdapter
from .window_placement import build_centered


def _(text: str) -> str:
    return builtins._(text)


CATEGORY_KEYS = [
    "All",
    "Installed",
    "Updates",
    "Flatpak",
    "Internet",
    "Office",
    "Graphics",
    "Multimedia",
    "Games",
    "Development",
    "System",
    "Utilities",
]
CATEGORY_LABELS = [
    _("All"), _("Installed"), _("Updates"), _("Flatpak"), _("Internet"), _("Office"),
    _("Graphics"), _("Multimedia"), _("Games"), _("Development"), _("System"), _("Utilities"),
]
UPDATES_CATEGORY = CATEGORY_KEYS.index("Updates")
CATEGORY_ICONS = {
    "internet": "globe",
    "office": "briefcase",
    "graphics": "image",
    "multimedia": "play",
    "games": "gamepad",
    "development": "code",
    "system": "settings",
    "utilities": "wrench",
}


class PreviewCatalog:
    """In-memory sample data for reviewing the interface without APT access."""

    def __init__(self):
        self.packages = [
            Package(name="firefox-esr", version="140.4.0esr-1", short_description="Web browser", category="internet", backend_id="apt"),
            Package(name="gimp", version="3.0.4-3", short_description="GNU Image Manipulation Program", category="graphics", backend_id="apt"),
            Package(name="libreoffice-writer", version="4:25.2.3-2", short_description="Word processor", category="office", backend_id="apt"),
            Package(name="thunar", version="4.20.5-1", short_description="File manager for XFCE", category="utilities", state=PackageState.UPDATE_AVAILABLE, backend_id="apt"),
            Package(name="vlc", version="3.0.21-10", short_description="Multimedia player", category="multimedia", backend_id="apt"),
            Package(name="xfce4-terminal", version="1.1.4-1", short_description="Terminal emulator for XFCE", category="utilities", state=PackageState.INSTALLED, backend_id="apt"),
        ]

    def is_empty(self):
        return False

    def refresh(self):
        return len(self.packages)

    def available_update_count(self):
        return sum(package.has_update for package in self.packages)

    def page(self, offset, limit, query="", category="All", include_flatpak=True):
        results = self.packages
        if category == "Installed":
            results = [package for package in results if package.is_installed]
        elif category == "Updates":
            results = [package for package in results if package.has_update]
        elif category == "Flatpak":
            results = [package for package in results if package.backend_id == "flatpak"]
        elif category in {"Internet", "Office", "Graphics", "Multimedia", "Games", "Development", "System", "Utilities"}:
            results = [package for package in results if package.category == category.lower()]
        if not include_flatpak and category not in {"Flatpak", "Updates"}:
            results = [package for package in results if package.backend_id != "flatpak"]
        needle = query.casefold().strip()
        if needle:
            results = [
                package
                for package in results
                if needle in package.name.casefold() or needle in package.short_description.casefold()
            ]
        rows = [
            [
                package.name,
                package.version,
                _("Update available") if package.has_update else (_("Installed") if package.is_installed else _("Available")),
                package.short_description,
                _("APT") if package.backend_id == "apt" else _("Flatpak"),
                package.category,
            ]
            for package in results[offset : offset + limit]
        ]
        return rows, len(results)

    def package(self, name, backend_id="apt"):
        return next((package for package in self.packages if package.name == name and package.backend_id == backend_id), None)

    def set_installed(self, name, installed, backend_id="apt"):
        package = self.package(name, backend_id)
        if package is not None:
            package.state = PackageState.INSTALLED if installed else PackageState.NOT_INSTALLED


class StoreView(ui.View):
    def __init__(self, *, catalog: PackageCatalog | PreviewCatalog, preview: bool = False,
                 open_updates: bool = False, package_name: str | None = None,
                 feature: str | None = None, deb_path: Path | None = None, **properties):
        self.deb_path = deb_path
        self.catalog = catalog
        self.preview = preview
        self.open_updates = open_updates
        self.package_name = package_name
        self.feature = feature
        self.preferences = ui.Settings(
            update_history.settings_path(),
            defaults={"check_updates_on_startup": False, "include_flatpak": True},
        )
        self.selected_name: str | None = None
        self.selected_backend = "apt"
        self.install_selection: set[tuple[str, str]] = set()
        self.removal_selection: set[tuple[str, str]] = set()
        self.pending_operation: Callable[[], None] | None = None
        self.busy = False
        self.update_count: int | None = None
        properties.setdefault("fill_width", True)
        properties.setdefault("fill_height", True)
        super().__init__(**properties)

    def compose(self):
        app = self.application
        self.package_cards = []
        self.search_timer = QTimer(app)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(180)
        self.search_timer.timeout.connect(self.reload)
        self.package_viewport = None
        self.page_timer = QTimer(app)
        self.page_timer.setSingleShot(True)
        self.page_timer.setInterval(40)
        self.page_timer.timeout.connect(self._load_page_near_bottom)
        self.operation_lines = deque(maxlen=500)
        self.pending_output = deque(maxlen=500)
        self.operation_viewport = None
        self.follow_operation_output = True
        self.output_lock = Lock()
        self.output_timer = QTimer(app)
        self.output_timer.setInterval(125)
        self.output_timer.timeout.connect(self._flush_operation_output)
        configuration_actions = [
            ui.Action(_("Settings"), parent=app, shortcut="Ctrl+,", on_trigger=lambda: self.settings_window.open()),
            ui.Action(_("Manage software sources"), parent=app, on_trigger=self.open_sources_window),
        ]
        if not self.preview and snapshots.installed_on_btrfs() and snapshots.SNAPPER.is_file():
            configuration_actions.append(
                ui.Action(_("Snapshot Manager"), parent=app, on_trigger=self._open_snapshot_manager)
            )
        menu_groups = [
            (_("File"), [
                ui.Action(_("Refresh catalog"), parent=app, on_trigger=self.refresh_catalog),
                ui.Action(_("Quit"), parent=app, shortcut="Ctrl+Q", on_trigger=app.close),
            ]),
            (_("Edit"), [
                ui.Action(_("Focus search"), parent=app, shortcut="Ctrl+F", on_trigger=lambda: self.search.focus()),
            ]),
            (_("Package"), [
                ui.Action(_("Check for updates"), parent=app, on_trigger=self.check_updates),
                ui.Action(_("Update system"), parent=app, on_trigger=self.ask_system_update),
                ui.Action(_("Install or remove selected package"), parent=app, on_trigger=self.ask_operation),
            ]),
            (_("Configuration"), configuration_actions),
            (_("Help"), [
                ui.Action(_("About AçorOS Software Center"), parent=app, on_trigger=lambda: self.about_dialog.open()),
            ]),
        ]
        self.command_menus = [
            (title, ui.ContextMenu(parent=app, actions=actions)) for title, actions in menu_groups
        ]

        self.about_dialog = ui.Dialog(
            parent=app,
            title=_("About AçorOS Software Center"),
            accept_text=_("Close"),
            cancel_text="",
            width=460,
        )
        with self.about_dialog:
            with ui.Column(padding=22, gap=10, fill_width=True):
                ui.Text(_("AçorOS Software Center"), size=22, weight="bold")
                ui.Text(_("Browse and manage software from APT and Flatpak sources."), muted=True)
                ui.Text(_("Part of the AçorOS desktop."), size=12, muted=True)

        with ui.Window(
            parent=app,
            title=_("Software operation"),
            width=960,
            height=640,
            min_width=480,
            min_height=320,
            on_close=self._clear_operation_confirmation,
        ) as self.operation_window:
            with ui.Column(padding=20, gap=12, fill_width=True, fill_height=True):
                with ui.Column(gap=8, fill_width=True, fill_height=True, visible=False) as self.operation_prompt:
                    self.operation_prompt_title = ui.Text("", size=22, weight="bold", fill_width=True)
                    with ui.Scroll(fill_width=True, fill_height=True):
                        self.operation_prompt_message = ui.Text("", fill_width=True, wrap=True)
                self.operation_status = ui.Text(
                    _("No operation is running."), muted=True, fill_width=True
                )
                with ui.Card(padding=0, fill_width=True, fill_height=True) as self.operation_log:
                    with ui.Scroll(padding=14, fill_width=True, fill_height=True) as self.operation_scroll:
                        self.operation_output = ui.Text("", fill_width=True, wrap=True)
                with ui.Row(gap=8, fill_width=True):
                    ui.Spacer(fill_width=True, fill_height=False)
                    self.operation_copy = ui.Button(_("Copy log"), fill_width=False, on_click=self._copy_operation_output)
                    self.operation_close = ui.Button(_("Close"), fill_width=False, on_click=self.operation_window.close)
                    self.next_plan = ui.Button(
                        _("Next option"), visible=False, fill_width=False, on_click=self._next_plan,
                    )
                    self.operation_cancel = ui.Button(
                        _("Cancel"), fill_width=False, visible=False, on_click=self.operation_window.close
                    )
                    self.operation_accept = ui.Button(
                        _("Accept"), variant="primary", fill_width=False, visible=False,
                        on_click=self._accept_operation,
                    )

        flatpak_available = "flatpak" in getattr(self.catalog, "backends", {})
        with ui.Window(
            parent=app, title=_("Software Center settings"), width=680, height=600, min_width=540, min_height=460
        ) as self.settings_window:
            with ui.Column(padding=24, gap=16, fill_width=True, fill_height=True):
                ui.Text(_("Software Center settings"), size=25, weight="bold")
                with ui.Scroll(fill_width=True, fill_height=True):
                    with ui.Column(gap=14, fill_width=True):
                        with ui.Card(gap=10, padding=18, fill_width=True):
                            ui.Text(_("Updates"), size=18, weight="bold")
                            interval_label = _("Automatic check interval")
                            ui.Text(interval_label, weight="medium", wrap=True, fill_width=True)
                            self.interval_picker = ui.Select(
                                items=[self._interval_label(m) for m in update_history.INTERVALS],
                                index=update_history.INTERVALS.index(update_history.check_interval()),
                                accessible_name=interval_label, fill_width=True, enabled=not self.preview,
                                on_select=self._change_interval,
                            )
                            self.startup_updates_toggle = ui.Switch(
                                text=_("Check for updates when the Software Center opens"),
                                checked=self.preferences.get("check_updates_on_startup"),
                                on_toggle=self._set_check_updates_on_startup,
                                enabled=not self.preview,
                                fill_width=True,
                            )
                            ui.Text(
                                _("When enabled, AçorOS refreshes configured APT and Flatpak sources at startup."),
                                muted=True,
                                size=12,
                            )
                        with ui.Card(gap=10, padding=18, fill_width=True):
                            ui.Text(_("Daily automatic updates"), size=18, weight="bold")
                            self.automatic_switches = {}
                            self.automatic_available = not self.preview and automatic.allowed_session()
                            for scope, label in (
                                ("apt", _("Install APT updates for this computer")),
                                ("flatpak-system", _("Install system Flatpak updates")),
                                (automatic.USER, _("Install my Flatpak updates")),
                            ):
                                active = automatic.flag(scope).is_file()
                                self.automatic_switches[scope] = ui.Switch(
                                    text=label, checked=active,
                                    enabled=self.automatic_available and (scope == "apt" or flatpak_available or active),
                                    on_toggle=partial(self._change_automatic, scope), fill_width=True,
                                )
                            if not self.automatic_available:
                                ui.Text(_("Available after installation."), muted=True)
                        with ui.Card(gap=10, padding=18, fill_width=True):
                            ui.Text(_("Software sources"), size=18, weight="bold")
                            ui.Text(_("APT repositories"), weight="bold")
                            ui.Text(_("System package sources configured for this installation."), muted=True)
                            with ui.Row(fill_width=True):
                                ui.Text(_("Flatpak applications"), weight="bold")
                                ui.Spacer(fill_width=True, fill_height=False)
                                ui.Badge(
                                    _("Preview") if self.preview else (_("Available") if flatpak_available else _("Not installed")),
                                    tone="info" if self.preview else ("success" if flatpak_available else "warning"),
                                )
                            self.include_flatpak_toggle = ui.Switch(
                                text=_("Include Flatpak applications in general results"),
                                checked=flatpak_available and self.preferences.get("include_flatpak"),
                                on_toggle=self._set_include_flatpak,
                                enabled=flatpak_available,
                                fill_width=True,
                            )
                            ui.Text(
                                _("Flatpak sources are managed by the system. The dedicated Flatpak category remains available."),
                                muted=True,
                                size=12,
                            )
                            ui.Button(
                                _("Manage software sources"),
                                icon="settings",
                                variant="secondary",
                                on_click=self.open_sources_window,
                            )
                        with ui.Card(gap=10, padding=18, fill_width=True):
                            ui.Text(_("Appearance"), size=18, weight="bold")
                            ui.Text(
                                _("The Software Center follows the desktop theme and color scheme automatically."),
                                muted=True,
                            )
                with ui.Row(fill_width=True):
                    ui.Spacer(fill_width=True, fill_height=False)
                    ui.Button(_("Done"), on_click=self.settings_window.close)

        self.apt_source_path = None
        self.apt_source_digest = None
        self.imported_key_path = ""
        self.apt_key_picker = ui.FileDialog(parent=app, title=_("Select an OpenPGP public key"),
                                           on_accept=self._inspect_apt_key)
        with ui.Window(parent=app, title=_("APT repository editor"), width=740, height=550,
                       min_width=470, min_height=360) as self.apt_editor:
            with ui.Column(padding=20, gap=10, fill_width=True, fill_height=True):
                self.apt_editor_title = ui.Text("", size=22, weight="bold", fill_width=True)
                with ui.Column(gap=8, fill_width=True, fill_height=True) as self.apt_new_options:
                    self.apt_filename = ui.Input(placeholder=_("File name, for example example.sources"), fill_width=True)
                    self.apt_uri = ui.Input(placeholder=_("Repository URL"), fill_width=True)
                    self.apt_suite = ui.Input(placeholder=_("Suite, for example trixie"), fill_width=True)
                    self.apt_components = ui.Input(placeholder=_("Components, for example main"), fill_width=True)
                    self.apt_signed_by = ui.Input(placeholder=_("Path to the repository signing key"), fill_width=True)
                    ui.Spacer(fill_width=False)
                self.apt_source_text = ui.TextArea(fill_width=True, fill_height=True,
                                                   accessible_name=_("APT source file contents"))
                ui.Text(_("Use Signed-By to associate a signing key with this repository."),
                        fill_width=True, muted=True)
                with ui.Row(fill_width=True, gap=8):
                    ui.Spacer(fill_width=True, fill_height=False)
                    ui.Button(_("Cancel"), variant="secondary", fill_width=False, on_click=self.apt_editor.close)
                    ui.Button(_("Save"), icon="save", fill_width=False, on_click=self._ask_save_apt_source)
        with ui.Window(
            parent=app, title=_("Software Sources"), width=760, height=680, min_width=600, min_height=500
        ) as self.sources_window:
            with ui.Column(padding=22, gap=14, fill_width=True, fill_height=True):
                ui.Text(_("Software Sources"), size=24, weight="bold")
                with ui.Scroll(fill_width=True, fill_height=True):
                    with ui.Column(gap=14, fill_width=True):
                        with ui.Card(gap=10, padding=16, fill_width=True):
                            with ui.Row(fill_width=True):
                                ui.Text(_("APT repositories"), size=18, weight="bold")
                                ui.Spacer(fill_width=True, fill_height=False)
                                ui.Button(_("Add repository"), icon="plus", fill_width=False,
                                          enabled=not self.preview, on_click=self._edit_apt_source)
                            self.apt_sources_status = ui.Text(_("Reading configured APT sources…"), muted=True)
                            self.apt_sources_list = ui.Column(gap=6, fill_width=True)
                            with ui.Row(fill_width=True, gap=8):
                                ui.Button(_("Import GPG key"), variant="secondary", fill_width=False,
                                          enabled=not self.preview, on_click=self.apt_key_picker.open)
                                self.apt_copy_key = ui.Button(
                                    _("Copy key path"), variant="secondary", fill_width=False, visible=False,
                                    on_click=lambda: QGuiApplication.clipboard().setText(self.imported_key_path),
                                )
                            self.apt_key_status = ui.Text("", muted=True, size=12, fill_width=True, visible=False)
                        with ui.Card(gap=10, padding=16, fill_width=True):
                            with ui.Row(fill_width=True):
                                ui.Text(_("Flatpak repositories"), size=18, weight="bold")
                                ui.Spacer(fill_width=True, fill_height=False)
                                self.flatpak_source_action = ui.Button(
                                    _("Unavailable in preview") if self.preview else (_("Set up Flathub") if not flatpak_available else _("Add Flathub")),
                                    icon="plus",
                                    enabled=not self.preview,
                                    on_click=self._ask_flatpak_source_action,
                                )
                            self.flatpak_sources_status = ui.Text(_("Open this page to load configured remotes."), muted=True)
                            self.flatpak_sources_list = ui.Column(gap=8, fill_width=True)
                with ui.Row(fill_width=True):
                    ui.Spacer(fill_width=True, fill_height=False)
                    ui.Button(_("Done"), on_click=self.sources_window.close)

        with ui.Column(padding=22, gap=12, fill_width=True, fill_height=True):
            with ui.Row(fill_width=True, gap=2, padding=0):
                for title, menu in self.command_menus:
                    ui.MenuButton(
                        title,
                        menu=menu,
                        variant="ghost",
                        fill_width=False,
                        height=30,
                        padding=7,
                    )
                ui.Spacer(fill_width=True, fill_height=False)

            with ui.Row(fill_width=True):
                with ui.Column(gap=4):
                    ui.Text(_("AçorOS Software Center"), size=24, weight="bold")
                    ui.Text(_("Browse, install, and update software from configured package sources."),
                            size=14, muted=True)

            with ui.Row(fill_width=True, gap=8):
                self.search = ui.Input(
                    text=self.package_name or "",
                    icon="search",
                    clearable=True,
                    placeholder=_("Search packages"),
                    accessible_name=_("Search packages"),
                    fill_width=True,
                    on_input=lambda _text: self.search_timer.start(),
                    on_submit=lambda _text: self.reload(),
                )
                ui.Button(_("Refresh"), icon="refresh", variant="secondary", fill_width=False,
                          on_click=self.refresh_catalog)
                ui.Button(_("Check updates"), variant="secondary", fill_width=False, on_click=self.check_updates)
                ui.Button(_("Update system"), icon="refresh", fill_width=False,
                          on_click=self.ask_system_update, enabled=not self.preview)
                self.operation_button = ui.Button(
                    _("Operation log"), icon="file", variant="secondary",
                    fill_width=False, on_click=self.operation_window.open, enabled=False,
                )

            def load_page(request):
                rows, total = self.catalog.page(
                    request.offset,
                    request.limit,
                    request.query.get("search", ""),
                    request.query.get("category", "All"),
                    request.query.get("include_flatpak", True),
                )
                return ui.PageResult(rows, total=total)

            self.model = ui.PagedTableModel(
                [_("Package"), _("Version"), _("State"), _("Summary"), _("Source"), _("Category")],
                load_page,
                app=app,
                page_size=12,
                query={
                    "search": "",
                    "category": "All",
                    "include_flatpak": self.preferences.get("include_flatpak"),
                },
                types=[str, str, str, str, str, str],
            )
            self.model.pageLoaded.connect(self._render_package_cards)
            self.model.loadFailed.connect(self._package_page_failed)
            with ui.Row(fill_width=True, fill_height=True, gap=14):
                with ui.Card(width=190, fill_height=True, padding=12, gap=10):
                    ui.Text(_("Browse"), size=14, weight="medium")
                    self.category = ui.ListBox(
                        items=CATEGORY_LABELS,
                        index=UPDATES_CATEGORY if self.open_updates else 0,
                        accessible_name=_("Package category"),
                        on_select=self._select_category,
                        fill_width=True,
                        fill_height=True,
                    )

                with ui.Column(gap=12, fill_width=True, fill_height=True):
                    self.updates_heading = ui.Text(
                        _("Available updates"), size=18, weight="medium", visible=self.open_updates
                    )
                    with ui.Scroll(fill_width=True, fill_height=True, padding=2) as self.package_scroll:
                        self.updates_empty = ui.Text("", muted=True, fill_width=True, visible=False)
                        self.flatpak_empty = ui.Button(
                            _("Manage Flatpak repositories"), variant="secondary", fill_width=False,
                            accessible_name=_("Manage Flatpak repositories"),
                            visible=False, on_click=self.open_sources_window,
                        )
                        self.package_grid = ui.Grid(columns=2, min_cell_width=360, gap=12, fill_width=True)
                        self.page_loading = ui.Text(_("Loading packages…"), muted=True, visible=False)
                        self.page_retry = ui.Button(
                            _("Try loading again"), variant="secondary", fill_width=False,
                            on_click=self._load_next_page, visible=False,
                        )
                    with ui.Card(gap=8, fill_width=True, padding=14, visible=False) as self.detail_card:
                        with ui.Row(gap=14, fill_width=True):
                            with ui.Column(gap=4, fill_width=True):
                                self.detail_title = ui.Text("", size=17, weight="medium")
                                self.detail_text = ui.Text("", size=13, muted=True)
                            with ui.Row(fill_width=False) as self.detail_actions:
                                self.action_button = ui.Button(
                                    _("Install"), icon="plus", fill_width=False,
                                    on_click=self.ask_operation, enabled=False, visible=False,
                                )
                    with ui.Card(fill_width=True, padding=10, visible=False) as self.selection_bar:
                        with ui.Row(fill_width=True, gap=8):
                            self.selection_count = ui.Text("", fill_width=True)
                            ui.Button(_("Clear selection"), variant="ghost", fill_width=False,
                                      on_click=self._clear_package_selection)
                            self.install_selection_button = ui.Button(
                                _("Install selected"), icon="plus", fill_width=False, enabled=not self.preview,
                                on_click=self._ask_install_selection,
                            )
                            self.remove_selection_button = ui.Button(
                                _("Remove selected"), icon="minus", variant="danger", fill_width=False,
                                enabled=not self.preview, on_click=self._ask_remove_selection,
                            )
                    self.status = ui.Text(
                        _("Loading the local package catalog…"), size=12, muted=True, wrap=True, fill_width=True,
                    )

        if self.feature:
            self._compose_feature_window()
        if self.open_updates and not self.preview:
            self.status.set(text=_("Checking for available updates…"))
        app.run_task(self._initialize_catalog, on_success=self._catalog_ready, on_error=self._show_error)

    def _initialize_catalog(self):
        indexed = self.catalog.refresh() if self.catalog.is_empty() else 0
        if not indexed and not self.preview and not self.deb_path:
            self.catalog.refresh_flatpak(cached_if_empty=True)
        if self.package_name and not self.preview:
            self.catalog.ensure_apt_package(self.package_name)
        if self.open_updates and not self.preview:
            return indexed, self.catalog.check_updates()
        return indexed, self.catalog.available_update_count()

    def _catalog_ready(self, result):
        indexed, known_updates = result
        if known_updates or self.open_updates:
            self._set_update_count(known_updates)
        if self.package_name and self.catalog.package(self.package_name) is None:
            self.status.set(text=_("{name} was not found in the configured APT repositories.").format(name=self.package_name))
        elif self.open_updates and not self.preview:
            self.status.set(text=self._update_summary(known_updates))
        elif indexed:
            self.status.set(text=_("Indexed {count} packages from the current APT lists.").format(count=f"{indexed:,}"))
        elif self.preview:
            self.status.set(text=_("Preview mode · sample data only · package operations are disabled."))
        else:
            self.status.set(text=_("Using the saved local package catalog."))
        self.reload()
        if self.deb_path is not None:
            self._review_deb()
        elif self.preferences.get("check_updates_on_startup") and not (self.preview or self.open_updates or self.feature):
            self.application.call_soon(partial(self.check_updates, startup=True))

    def _review_deb(self):
        path, self.deb_path = self.deb_path, None
        if self.preview or self.busy or self.pending_operation is not None:
            return
        self.busy = True
        self._begin_operation(_("Checking the local Debian package…"))
        self.application.run_task(partial(local_deb.review, path), on_success=self._confirm_deb,
                                  on_error=self._operation_failed)

    def _confirm_deb(self, review):
        self.busy = False
        self.operation_status.set(text=_("No packages were changed."))
        if self.operation_window.get("opened"):
            self._confirm_operation(_("Install local package?"), review.describe(),
                                    partial(self._install_deb, review), accept_text=_("Install"))

    def _install_deb(self, review):
        if self.preview or self.busy:
            return
        self.busy = True
        self._begin_operation(_("Verifying the selected APT plan…"))

        def install():
            apt_transaction.request("local-deb", [str(review.path), review.digest, review.plan.action],
                                    self._queue_operation_output)
            name = review.plan.targets[0]
            self.catalog.ensure_apt_package(name)
            for line in review.plan.changes:
                if line.startswith("Inst "):
                    self.catalog.set_installed(line.split()[1], True)
            return "install", name, "apt", self.catalog.available_update_count()

        self.application.run_task(install, on_success=self._operation_finished, on_error=self._operation_failed)

    def _show_error(self, error):
        self.status.set(text=_("Could not load the package catalog: {error}").format(error=error))
        self.application.notify(str(error), kind="error")

    def reload(self):
        self.search_timer.stop()
        self.page_timer.stop()
        self.selected_name = None
        self.detail_card.set(visible=False)
        self.action_button.set(enabled=False, visible=False)
        for card, *_widgets in self.package_cards:
            card.set(visible=False)
        self.updates_heading.set(visible=self.category.get("index") == UPDATES_CATEGORY)
        self.updates_empty.set(visible=False)
        self.flatpak_empty.set(visible=False)
        self.page_retry.set(visible=False)
        self.page_loading.set(visible=True)
        if self.package_viewport is not None:
            self.package_viewport.setProperty("contentY", self.package_viewport.property("originY") or 0)
        self.model.reload(
            query={
                "search": self.search.get("text"),
                "category": CATEGORY_KEYS[self.category.get("index")],
                "include_flatpak": self.preferences.get("include_flatpak"),
            }
        )

    def _set_check_updates_on_startup(self, enabled):
        self._save_preference("check_updates_on_startup", enabled)

    @staticmethod
    def _interval_label(minutes):
        if not minutes:
            return _("Disabled")
        if minutes == 10080:
            return _("Weekly")
        return f"{minutes} min" if minutes < 60 else f"{minutes // 60} h"

    def _change_interval(self, index):
        if self.preview or not 0 <= index < len(update_history.INTERVALS):
            return
        previous = update_history.check_interval()
        minutes = update_history.INTERVALS[index]
        if minutes != previous and not self._save_preference(update_history.INTERVAL_KEY, minutes):
            self.preferences.set(update_history.INTERVAL_KEY, previous)
            self.interval_picker.set(index=update_history.INTERVALS.index(previous))

    def _change_automatic(self, scope, enabled):
        switch = self.automatic_switches[scope]
        if not self.automatic_available or automatic.flag(scope).is_file() == enabled:
            return
        switch.set(enabled=False)

        def change():
            if scope == automatic.USER:
                automatic.set_enabled(scope, enabled)
                if enabled:
                    try:
                        subprocess.Popen(["/usr/bin/acoros-updates", "--personal"], start_new_session=True)
                    except OSError:
                        automatic.set_enabled(scope, False)
                        raise
            else:
                from .core.refresh_client import set_automatic
                set_automatic(scope, enabled)
            return enabled

        def finish(_result):
            switch.set(checked=automatic.flag(scope).is_file(), enabled=True)

        def failed(error):
            finish(None)
            self.application.notify(_("Could not save preferences: {error}").format(error=error), kind="error")

        self.application.run_task(change, on_success=finish, on_error=failed)

    def _set_include_flatpak(self, enabled):
        if self._save_preference("include_flatpak", enabled):
            self.reload()

    def _save_preference(self, key, value):
        self.preferences.set(key, value)
        try:
            self.preferences.save()
        except (OSError, ValueError) as error:
            self.application.notify(_("Could not save preferences: {error}").format(error=error), kind="error")
            return False
        return True

    def _select_category(self, index):
        self.category.set(index=index)
        self.reload()

    def _set_update_count(self, count):
        self.update_count = count
        labels = CATEGORY_LABELS.copy()
        if count:
            labels[UPDATES_CATEGORY] = _("Updates ({count})").format(count=count)
        self.category.set(items=labels)

    def _render_package_cards(self, offset, count):
        for row in range(offset, offset + count):
            values = self.model.row(row)
            name, version, state, summary, source, category = values
            icon = CATEGORY_ICONS.get(category, "package")
            tone = "success" if state == _("Installed") else "warning" if state == _("Update available") else "info"
            if row == len(self.package_cards):
                self.package_cards.append(self._create_package_card(row))
            card, graphic, title, description, badge, release, origin, checkbox = self.package_cards[row]
            graphic.set(icon=icon)
            is_flatpak = source == _("Flatpak")
            key = (name, "flatpak" if is_flatpak else "apt")
            available = state == _("Available")
            selection = self.install_selection if available else self.removal_selection
            checkbox_label = (
                _("Select {name} for installation") if available else _("Select {name} for removal")
            ).format(name=name)
            checkbox.set(
                checked=key in selection, accessible_name=checkbox_label, tooltip=checkbox_label,
            )
            title.set(text=(summary or name) if is_flatpak else name)
            description.set(text=name if is_flatpak else (summary or _("No short description is available.")))
            badge.set(text=state, tone=tone)
            release.set(text=_("Version {version}").format(version=version))
            origin.set(text=source)
            card.set(visible=True)
        in_updates = self.model.query["category"] == "Updates"
        if not self.preview and not offset:
            self.flatpak_empty.set(visible=self.model.query["category"] == "Flatpak" and not count)
        if in_updates and offset == 0 and not count:
            if self.model.query["search"].strip() and self.update_count:
                message = _("No updates match your search.")
            elif self.update_count is None:
                message = _("Use Check updates to see what is available.")
            else:
                message = _("No updates are available.")
            self.updates_empty.set(text=message, visible=True)
        self.page_loading.set(visible=False)
        self.page_timer.start()

    def _create_package_card(self, row):
        with ui.Card(parent=self.package_grid, padding=14, gap=8, fill_width=True) as card:
            with ui.Row(fill_width=True, gap=10):
                with ui.Card(width=46, height=46, padding=8, radius=10, gap=0, fill_width=False):
                    graphic = ui.Icon("package", size=28)
                with ui.Column(gap=2, fill_width=True):
                    title = ui.Button("", variant="ghost", padding=0, height=24, fill_width=False,
                                      on_click=partial(self._select_package_row, row))
                    description = ui.Text("", muted=True, size=13, fill_width=True)
                checkbox = ui.CheckBox(fill_width=False, on_toggle=partial(self._toggle_package_row, row))
            with ui.Row(gap=8, fill_width=True):
                badge = ui.Badge("", tone="info", size=12)
                release = ui.Text("", muted=True, size=12)
                ui.Spacer(fill_width=True, fill_height=False)
                origin = ui.Text("", muted=True, size=12)
        return card, graphic, title, description, badge, release, origin, checkbox

    def _select_package_row(self, row):
        if row < self.model.rowCount():
            name, _version, _state, _summary, source, _category = self.model.row(row)
            self.select_package_by_name(name, "flatpak" if source == _("Flatpak") else "apt")

    def _toggle_package_row(self, row, checked):
        if row >= self.model.rowCount():
            return
        name, _version, state, _summary, source, _category = self.model.row(row)
        selection = self.install_selection if state == _("Available") else self.removal_selection
        key = (name, "flatpak" if source == _("Flatpak") else "apt")
        if checked:
            selection.add(key)
        else:
            selection.discard(key)
        self._show_package_selection()

    def _show_package_selection(self):
        install_count, removal_count = len(self.install_selection), len(self.removal_selection)
        labels = []
        if install_count:
            labels.append(_("To install: {count}").format(count=install_count))
        if removal_count:
            labels.append(_("To remove: {count}").format(count=removal_count))
        self.selection_bar.set(visible=bool(labels))
        self.detail_actions.set(visible=not labels)
        self.selection_count.set(text=" · ".join(labels), wrap=True)
        self.install_selection_button.set(visible=bool(install_count))
        self.remove_selection_button.set(visible=bool(removal_count))

    def _clear_package_selection(self):
        self.install_selection.clear()
        self.removal_selection.clear()
        for *widgets, checkbox in self.package_cards:
            checkbox.set(checked=False)
        self._show_package_selection()

    def _ask_install_selection(self):
        if self.preview or not self.install_selection or self.pending_operation is not None:
            return
        if self.busy:
            self.application.notify(_("Wait for the current software operation to finish."))
            return
        selection = sorted(self.install_selection, key=lambda key: (key[1], key[0]))
        sources = {"apt": _("APT"), "flatpak": _("Flatpak")}
        packages = "\n".join(f"{name} · {sources[backend_id]}" for name, backend_id in selection)
        self._confirm_operation(
            _("Install selected packages?"),
            _("Install these packages and their required dependencies?\n\n{packages}").format(packages=packages),
            partial(self._install_catalog_selection, selection),
        )

    def _install_catalog_selection(self, selection):
        if self.busy or self.preview:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self.install_selection_button.set(enabled=False)
        self._begin_operation(_("Checking the installation plan…"))
        self.application.run_task(
            partial(install_selection, self.catalog, selection, self._queue_operation_output),
            on_success=partial(self._catalog_selection_installed, len(selection)),
        )

    def _catalog_selection_installed(self, total, result):
        completed, error = result
        self.busy = False
        self.install_selection.difference_update(completed)
        self.install_selection_button.set(enabled=True)
        self._show_package_selection()
        if isinstance(error, apt_resolution.Conflict):
            self._operation_failed(error)
            return
        if error is not None:
            self._show_operation_error(error)
            if completed:
                self.operation_status.set(text=_(
                    "{installed} of {total} selected packages are installed. See the log for details."
                ).format(installed=len(completed), total=total))
        else:
            message = _("All selected packages are installed.")
            self._complete_operation(message)
        self.reload()

    def _ask_remove_selection(self, selection=None):
        if self.preview or self.pending_operation is not None:
            return
        if self.busy:
            self.application.notify(_("Wait for the current software operation to finish."))
            return
        selection = tuple(selection or sorted(self.removal_selection))
        if not selection:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self._begin_operation(_("Checking what will be removed…"))
        self.application.run_task(
            partial(plan_removal, self.catalog, selection),
            on_success=self._confirm_catalog_removal, on_error=self._operation_failed,
        )

    def _confirm_catalog_removal(self, plan):
        self.busy = False
        self.action_button.set(enabled=bool(self.selected_name))
        if not self.operation_window.get("opened"):
            self.operation_status.set(text=_("Removal review closed."))
            return
        sections = []
        notices = []
        if plan.apt_removals:
            targets = set(plan.apt_targets)
            selected = [name for name in plan.apt_removals if name in targets or name.split(":", 1)[0] in targets]
            additional = [name for name in plan.apt_removals if name not in selected]
            if selected:
                sections.append(_("Selected APT packages") + "\n" + "\n".join(selected))
            if additional:
                sections.append(_("Additional APT removals") + "\n" + "\n".join(additional))
            notices.append(_("APT package configuration files are kept."))
        if plan.flatpak_groups:
            notices.append(_("Flatpak application data is kept."))
        for scope, refs in plan.flatpak_groups:
            title = _("Personal Flatpaks to remove") if scope == "user" else _("System Flatpaks to remove")
            sections.append(title + "\n" + "\n".join(ref.removeprefix("app/") for ref in refs))
        body = " ".join(notices)
        self.operation_status.set(text=_("Waiting for removal confirmation."))
        self._confirm_operation(
            _("Remove the listed packages?"), body + "\n\n" + "\n\n".join(sections),
            partial(self._remove_catalog_selection, plan), accept_text=_("Remove"), danger=True,
        )

    def _remove_catalog_selection(self, plan):
        if self.busy or self.preview:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self.remove_selection_button.set(enabled=False)
        self._begin_operation(_("Removing selected packages…"))
        self.application.run_task(
            partial(remove_selection, self.catalog, plan, self._queue_operation_output),
            on_success=partial(self._catalog_selection_removed, len(plan.selection)),
        )

    def _catalog_selection_removed(self, total, result):
        completed, error = result
        self.busy = False
        self.removal_selection.difference_update(completed)
        self.remove_selection_button.set(enabled=True)
        self._show_package_selection()
        if self.update_count is not None:
            self._set_update_count(self.catalog.available_update_count())
        if error is not None:
            self._show_operation_error(error)
            if completed:
                self.operation_status.set(text=_(
                    "{removed} of {total} selections were removed. See the log for details."
                ).format(removed=len(completed), total=total))
        else:
            message = _("All reviewed packages were removed.")
            self._complete_operation(message)
        self.reload()

    def _package_page_failed(self, error):
        self.status.set(text=_("Could not load packages: {error}").format(error=error))
        self.page_loading.set(visible=False)
        self.page_retry.set(visible=True)

    def bind_package_scrolling(self):
        # Aurora renders Scroll as a Qt ScrollView with a Flickable content item.
        self.package_viewport = self.package_scroll.native.property("contentItem")
        for signal in ("contentYChanged()", "contentHeightChanged()", "heightChanged()"):
            QObject.connect(self.package_viewport, SIGNAL(signal), self.page_timer.start)
        self.page_timer.start()

    def bind_operation_scrolling(self):
        self.operation_viewport = self.operation_scroll.native.property("contentItem")
        QObject.connect(self.operation_viewport, SIGNAL("contentHeightChanged()"), self._follow_log_end)

    def _operation_log_end(self):
        viewport = self.operation_viewport
        return (viewport.property("originY") or 0) + max(
            0, viewport.property("contentHeight") - viewport.property("height"),
        )

    def _follow_log_end(self):
        if self.follow_operation_output and self.operation_viewport is not None:
            self.operation_viewport.setProperty("contentY", self._operation_log_end())

    def _write_operation_output(self):
        if self.operation_viewport is not None:
            self.follow_operation_output = self._operation_log_end() - self.operation_viewport.property("contentY") <= 24
        self.operation_output.set(text="\n".join(self.operation_lines))
        self._follow_log_end()

    def _load_page_near_bottom(self):
        viewport = self.package_viewport
        status = self.model.status
        if (viewport is None or self.search_timer.isActive() or status["loading"]
                or status["error"] or not status["loaded"] or not status["has_more"]):
            return
        height = viewport.property("height")
        if height <= 0:
            return
        origin = viewport.property("originY") or 0
        remaining = origin + viewport.property("contentHeight") - viewport.property("contentY") - height
        if remaining <= 220:
            self._load_next_page()

    def _load_next_page(self):
        status = self.model.status
        if status["has_more"] and not status["loading"]:
            self.page_retry.set(visible=False)
            self.page_loading.set(visible=True)
            self.model.load_more()

    def select_package_by_name(self, name, backend_id):
        self.selected_name = name
        self.selected_backend = backend_id
        package = self.catalog.package(self.selected_name, self.selected_backend)
        self.detail_card.set(visible=True)
        if package is None:
            self.detail_title.set(text=self.selected_name)
            self.detail_text.set(text=_("Package details are no longer available. Refresh the catalog and try again."))
            self.action_button.set(enabled=False, visible=False)
            return
        self.detail_title.set(text=f"{package.name} · {package.version}")
        self.detail_text.set(text=package.description or package.short_description or _("No description is available."))
        installed = package.is_installed
        update_available = package.state is PackageState.UPDATE_AVAILABLE
        self.action_button.set(
            text=_("Update") if update_available else (_("Remove") if installed else _("Install")),
            icon="refresh" if update_available else ("minus" if installed else "plus"),
            variant="danger" if installed and not update_available else "primary",
            enabled=not self.busy and not self.preview,
            visible=True,
        )

    def ask_operation(self):
        if self.preview or not self.selected_name or self.busy:
            return
        package = self.catalog.package(self.selected_name, self.selected_backend)
        if package is None:
            return
        action = "update" if package.state is PackageState.UPDATE_AVAILABLE else ("remove" if package.is_installed else "install")
        name, backend_id = self.selected_name, self.selected_backend
        if action == "remove":
            self._ask_remove_selection(((name, backend_id),))
            return
        backend_name = "APT" if backend_id == "apt" else "Flatpak"
        verb = _("Install") if action == "install" else _("Update")
        self._confirm_operation(
            _("{action} package?").format(action=verb),
            _("{action} {name} using {backend}?").format(action=verb, name=name, backend=backend_name),
            partial(self.run_selected_operation, name, action, backend_id),
        )

    def ask_system_update(self):
        if self.preview or self.busy:
            return
        self._confirm_operation(
            _("Update system?"),
            _("Install available APT and Flatpak updates now?") + "\n\napt-get dist-upgrade",
            self.update_system,
        )

    def run_selected_operation(self, name, action, backend_id):
        if action == "remove":
            self._ask_remove_selection(((name, backend_id),))
            return
        if self.busy or self.preview:
            return
        package = self.catalog.package(name, backend_id)
        if package is None:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        progress = _("Installing") if action == "install" else _("Updating")
        self.status.set(text=f"{progress} {name}…")
        self._begin_operation(_("{action} {name} via {backend}…").format(
            action=progress,
            name=name,
            backend="APT" if backend_id == "apt" else "Flatpak",
        ))
        backend = self.catalog.backends.get(backend_id) if hasattr(self.catalog, "backends") else self.catalog.backend

        progress_callback = self._queue_operation_output

        def operate():
            if backend_id == "apt":
                if action == "install":
                    progress_callback(0, _("Checking the APT installation plan…"))
                    simulate_install([name])
                apt_transaction.request(action, [name], progress_callback)
            else:
                description = {
                    "install": _("Before installing {name}"),
                    "update": _("Before updating {name}"),
                }[action].format(name=name)
                path = snapshots.flatpak_path(package.custom_data.get("installation", "system"))
                snapshots.before_package_change((path,), description, progress_callback)
                success = (backend.install_package(package, progress_callback=progress_callback) if action == "install"
                           else backend.update_package(package, progress_callback=progress_callback))
                if not success:
                    raise RuntimeError(backend.last_operation_output or _("The {backend} operation failed for {name}.").format(backend=backend_id, name=name))
            self.catalog.set_installed(name, True, backend_id)
            return action, name, backend_id, self.catalog.available_update_count()

        self.application.run_task(operate, on_success=self._operation_finished, on_error=self._operation_failed)

    def _open_snapshot_manager(self):
        subprocess.Popen([sys.executable, "-m", "acoros_store", "--snapshots"])

    def _compose_feature_window(self):
        titles = {
            "codecs": _("Multimedia codecs"),
            "archives": _("Archive tools"),
            "hardware": _("Drivers and firmware"),
        }
        descriptions = {
            "codecs": _("Add audio and video format support with FFmpeg and GStreamer."),
            "archives": _("Add tools for ZIP, 7z, RAR extraction, XZ, and Zstandard."),
            "hardware": _("Review firmware and driver suggestions for your hardware. A reboot may be required after installation."),
        }
        self.feature_title = titles[self.feature]
        self.feature_checkboxes = []
        self.feature_scan = 0
        with ui.Window(
            parent=self.application, title=self.feature_title, width=660, height=610,
            min_width=470, min_height=360,
        ) as self.feature_window:
            with ui.Column(padding=20, gap=12, fill_width=True, fill_height=True):
                ui.Text(self.feature_title, size=22, weight="bold", fill_width=True)
                ui.Text(descriptions[self.feature], fill_width=True)
                self.feature_status = ui.Text("", muted=True, fill_width=True)
                with ui.Scroll(fill_width=True, fill_height=True):
                    self.feature_list = ui.Column(fill_width=True, gap=6)
                with ui.Row(fill_width=True, gap=8):
                    self.feature_rescan = ui.Button(_("Check again"), fill_width=False, on_click=self.refresh_feature_choices)
                    ui.Spacer(fill_width=True, fill_height=False)
                    ui.Button(_("Close"), fill_width=False, on_click=self.feature_window.close)
                    self.feature_install = ui.Button(
                        _("Install selected"), variant="primary", fill_width=False, enabled=False,
                        on_click=self._ask_feature_install,
                    )

    def refresh_feature_choices(self):
        self.feature_scan += 1
        scan = self.feature_scan
        self.feature_status.set(text=_("Checking packages in the configured APT repositories…"))
        self.feature_install.set(enabled=False)
        self.feature_rescan.set(enabled=False)
        for child in tuple(self.feature_list.children):
            child.remove()
        self.feature_checkboxes.clear()
        self.application.run_task(
            partial(feature_choices, self.feature),
            on_success=partial(self._show_feature_choices, scan),
            on_error=partial(self._feature_scan_failed, scan),
        )

    def _feature_scan_failed(self, scan, error):
        if scan != self.feature_scan:
            return
        self.feature_status.set(text=_("Could not check available packages: {error}").format(error=error))
        self.feature_rescan.set(enabled=True)

    def _show_feature_choices(self, scan, result):
        if scan != self.feature_scan:
            return
        choices, hardware = result
        labels = {
            "available": _("Available"),
            "installed": _("Installed"),
            "unavailable": _("Unavailable in configured repositories"),
        }
        for name, state in choices:
            if state == "available":
                checkbox = ui.CheckBox(
                    parent=self.feature_list, text=name, checked=self.feature != "hardware",
                    fill_width=True, on_toggle=self._feature_selection_changed,
                )
                self.feature_checkboxes.append((name, checkbox))
            else:
                ui.Text(f"{name} · {labels[state]}", parent=self.feature_list, muted=True, fill_width=True)
            if hardware:
                reason = self._hardware_package_reason(name, hardware)
                if reason:
                    ui.Text(reason, parent=self.feature_list, muted=True, fill_width=True, wrap=True, size=12)
        if hardware and hardware.nvidia_unresolved:
            status = _("No single NVIDIA driver recommendation was found for the detected GPUs.")
        elif not choices:
            status = _("No matching driver or firmware packages were identified.")
        elif any(name == "nvidia-detect" and state == "available" for name, state in choices):
            status = _("Install nvidia-detect to check which driver supports your NVIDIA GPU.")
        elif self.feature_checkboxes:
            status = _("Select the packages you want to install.")
        elif any(state == "unavailable" for name, state in choices):
            status = _("Some packages are unavailable. Review the configured APT repositories in Software Sources.")
        else:
            status = _("All listed packages are already installed.")
        self.feature_status.set(text=status)
        self.feature_rescan.set(enabled=True)
        self._feature_selection_changed()

    @staticmethod
    def _hardware_package_reason(name, hardware):
        if name in hardware.missing:
            files = sorted(hardware.missing[name])
            if len(files) > 3:
                return _("The kernel reported {count} missing firmware files, including {file}.").format(
                    count=len(files), file=files[0],
                )
            return _("Firmware files requested by the kernel: {files}").format(files=", ".join(files))
        if name in hardware.modules:
            return _("Firmware associated with kernel modules: {modules}").format(
                modules=", ".join(sorted(hardware.modules[name])),
            )
        if name == "nvidia-detect":
            return _("Checks which packaged driver supports your detected NVIDIA graphics cards.")
        if name == hardware.nvidia:
            return _("Recommended by NVIDIA hardware detection for all detected NVIDIA graphics cards.")
        if name in hardware.microcode:
            return _("Microcode for the detected processor vendor.")
        if name in hardware.aliases:
            return _("Package metadata matches a device identifier on this system.")
        return ""

    def _feature_selection_changed(self, checked=None):
        self.feature_install.set(enabled=any(control.get("checked") for name, control in self.feature_checkboxes))

    def _ask_feature_install(self):
        if self.preview or self.pending_operation is not None:
            return
        if self.busy:
            self.feature_status.set(text=_("Wait for the current software operation to finish."))
            return
        packages = [name for name, control in self.feature_checkboxes if control.get("checked")]
        if packages:
            self._confirm_operation(
                _("Install selected packages?"),
                _("Install the following packages and any required dependencies using APT?\n\n{packages}").format(
                    packages="\n".join(packages)
                ),
                partial(self._install_feature_packages, packages),
            )

    def _install_feature_packages(self, packages):
        if self.busy or self.preview:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self._begin_operation(_("Checking the APT installation plan…"))
        report = self._queue_operation_output

        def install():
            for line in simulate_install(packages):
                report(0, line)
            apt_transaction.request("install", packages, report)
            for name in packages:
                if self.catalog.ensure_apt_package(name):
                    self.catalog.set_installed(name, True)
            return self.catalog.available_update_count()

        self.application.run_task(install, on_success=self._feature_install_finished, on_error=self._operation_failed)

    def _feature_install_finished(self, update_count):
        self.busy = False
        if self.update_count is not None or update_count:
            self._set_update_count(update_count)
        message = _("The selected packages were installed.")
        self._complete_operation(message)
        self.reload()
        if self.feature_window.get("opened"):
            self.refresh_feature_choices()

    def open_sources_window(self):
        self.sources_window.open()
        self._refresh_sources_window()

    def _refresh_sources_window(self):
        for child in tuple(self.apt_sources_list.children):
            child.remove()
        if self.preview:
            self.apt_sources_status.set(text=_("APT source details are unavailable in preview mode."))
            self.flatpak_sources_status.set(text=_("Repository management is unavailable in preview mode."))
            self.flatpak_source_action.set(text=_("Unavailable in preview"), enabled=False)
            return

        apt_sources = list_apt_sources()
        enabled_count = sum(bool(source["enabled"]) for source in apt_sources)
        self.apt_sources_status.set(
            text=_("{active} active entries in {total} APT source files.").format(
                active=enabled_count, total=len({source["file"] for source in apt_sources})
            )
        )
        if not apt_sources:
            ui.Text(_("No APT source entries were found."), parent=self.apt_sources_list, muted=True)
        displayed_paths = set()
        for source in apt_sources:
            with ui.Row(parent=self.apt_sources_list, fill_width=True, gap=8):
                ui.Badge(_("Enabled") if source["enabled"] else _("Disabled"),
                         tone="success" if source["enabled"] else "warning")
                with ui.Column(gap=1, fill_width=True):
                    ui.Text(str(source["file"]), weight="bold", size=12)
                    ui.Text(str(source["detail"]), muted=True, size=11)
                path = source["path"]
                if path not in displayed_paths:
                    displayed_paths.add(path)
                    ui.Button(_("Edit file"), variant="secondary", fill_width=False,
                              on_click=lambda name=path: self._edit_apt_source(name))

        backend = getattr(self.catalog, "backends", {}).get("flatpak")
        if backend is None:
            self.flatpak_sources_status.set(text=_("Flatpak is not installed."))
            self.flatpak_source_action.set(text=_("Set up Flathub"), enabled=True)
            for child in tuple(self.flatpak_sources_list.children):
                child.remove()
            ui.Text(_("Install Flatpak to browse and manage Flatpak applications."),
                    parent=self.flatpak_sources_list, muted=True)
            return

        self.flatpak_sources_status.set(text=_("Loading configured Flatpak remotes…"))
        self.application.run_task(
            backend.list_remotes,
            on_success=self._render_flatpak_remotes,
            on_error=lambda error: self.flatpak_sources_status.set(
                text=_("Could not read Flatpak remotes: {error}").format(error=error)
            ),
        )

    def _render_flatpak_remotes(self, remotes):
        for child in tuple(self.flatpak_sources_list.children):
            child.remove()
        self.flatpak_sources_status.set(
            text=_("{count} configured Flatpak remotes.").format(count=len(remotes))
        )
        flathub_present = any(remote["name"].casefold() == "flathub" for remote in remotes)
        flathub_enabled = any(remote["name"].casefold() == "flathub" and remote["enabled"] for remote in remotes)
        label = _("Flathub is enabled") if flathub_enabled else _("Flathub is disabled") if flathub_present else _("Add Flathub")
        self.flatpak_source_action.set(
            text=label,
            enabled=not flathub_present,
        )
        if not remotes:
            ui.Text(_("No Flatpak remotes are configured."), parent=self.flatpak_sources_list, muted=True)
        for remote in remotes:
            with ui.Card(parent=self.flatpak_sources_list, gap=7, padding=12, fill_width=True):
                with ui.Row(fill_width=True):
                    ui.Text(str(remote["title"] or remote["name"]), weight="bold")
                    ui.Badge(str(remote["scope"]).title(), tone="info")
                    ui.Badge(_("Enabled") if remote["enabled"] else _("Disabled"),
                             tone="success" if remote["enabled"] else "warning")
                    ui.Spacer(fill_width=True, fill_height=False)
                    ui.Button(
                        _("Disable") if remote["enabled"] else _("Enable"),
                        variant="secondary",
                        on_click=lambda item=remote: self.ask_remote_operation(
                            "disable" if item["enabled"] else "enable", item
                        ),
                    )
                    ui.Button(
                        _("Remove"), variant="secondary",
                        on_click=lambda item=remote: self.ask_remote_operation("remove", item),
                    )
                ui.Text(str(remote["url"]), muted=True, size=11)

    def _ask_flatpak_source_action(self):
        if self.busy or self.preview:
            return
        backend = getattr(self.catalog, "backends", {}).get("flatpak")
        if backend is None:
            self._confirm_source_operation(
                "add-flathub", "system", "flathub",
                title=_("Install Flatpak and add Flathub?"),
                message=_("Install Flatpak with APT and enable the official Flathub repository for all users? Administrator authentication will be required."),
            )
            return
        self._confirm_source_operation(
            "add-flathub", "system", "flathub",
            title=_("Add Flathub?"),
            message=_("Add the official Flathub repository for all users? Administrator authentication will be required."),
        )

    def ask_remote_operation(self, action, remote):
        if self.busy or self.preview:
            return
        messages = {
            "enable": (_("Enable Flatpak repository?"), _("Enable {name} for the {scope} installation?").format(
                name=remote["name"], scope=remote["scope"])),
            "disable": (_("Disable Flatpak repository?"), _("Disable {name} for the {scope} installation?").format(
                name=remote["name"], scope=remote["scope"])),
            "remove": (_("Remove Flatpak repository?"), _("Remove {name} from the {scope} installation? Installed applications will not be removed; Flatpak may refuse while they still use this repository.").format(
                name=remote["name"], scope=remote["scope"])),
        }
        title, message = messages[action]
        self._confirm_source_operation(action, str(remote["scope"]), str(remote["name"]), title=title, message=message)

    def _confirm_source_operation(self, action, scope, name, *, title, message):
        self._confirm_operation(title, message, partial(self.run_source_operation, action, scope, name))

    def run_source_operation(self, action, scope, name):
        if self.busy or self.preview:
            return
        self.busy = True
        self._begin_operation(_("Updating software sources…"))

        progress_callback = self._queue_operation_output

        def operate():
            if action == "add-flathub" and "flatpak" not in self.catalog.backends:
                from .flatpak_setup import request_setup

                if scope != "system":
                    raise RuntimeError(_("Flatpak is not installed."))
                request_setup(self.catalog, progress_callback)
                return action
            backend = self.catalog.backends.get("flatpak")
            if backend is None:
                raise RuntimeError(_("Flatpak is not installed."))
            if action == "add-flathub":
                success = backend.add_flathub(scope=scope, progress_callback=progress_callback)
            elif action in {"enable", "disable"}:
                success = backend.set_remote_enabled(
                    name, scope, action == "enable", progress_callback=progress_callback
                )
            elif action == "remove":
                success = backend.remove_remote(name, scope, progress_callback=progress_callback)
            else:
                raise RuntimeError(_("Unknown software source operation."))
            if not success:
                raise RuntimeError(backend.last_operation_output or _("The Flatpak repository operation failed."))
            self.catalog.refresh_flatpak()
            return action

        self.application.run_task(
            operate, on_success=self._source_operation_finished, on_error=self._source_operation_failed
        )

    def _source_operation_finished(self, action):
        self.busy = False
        if action == "add-flathub":
            message = _("Flathub was added.")
        elif action == "remove":
            message = _("The Flatpak repository was removed.")
        else:
            message = _("The Flatpak repository was updated.")
        self._complete_operation(message)
        self._refresh_sources_window()
        self.reload()

    def _source_operation_failed(self, error):
        self._operation_failed(error)
        self._refresh_sources_window()

    def _edit_apt_source(self, path=None):
        if self.busy or self.preview or self.pending_operation is not None:
            return
        try:
            if path:
                text, digest = read_apt_source(path)
            else:
                text = ""
                digest = None
        except (OSError, ValueError) as error:
            self.application.notify(str(error), kind="error")
            return
        self.apt_source_path = path
        self.apt_source_digest = digest
        self.apt_editor_title.set(text=path or _("Add APT repository"))
        self.apt_new_options.set(visible=not path)
        self.apt_source_text.set(text=text, visible=bool(path))
        if not path:
            self.apt_filename.set(text="")
            self.apt_uri.set(text="")
            self.apt_suite.set(text="")
            self.apt_components.set(text="main")
            self.apt_signed_by.set(text=self.imported_key_path)
        self.apt_editor.open()

    def _new_apt_source(self):
        name = self.apt_filename.get("text").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.sources", name):
            raise ValueError(_("Use a file name ending in .sources."))
        uri = self.apt_uri.get("text").strip()
        url = QUrl(uri, QUrl.ParsingMode.StrictMode)
        if not url.isValid() or url.scheme() not in ("http", "https") or not url.host() or url.userInfo():
            raise ValueError(_("Enter a valid HTTP or HTTPS repository URL without credentials."))
        suite = self.apt_suite.get("text").strip()
        components = self.apt_components.get("text").split()
        if not re.fullmatch(r"[\w./-]+", suite) or (not suite.endswith("/") and not components):
            raise ValueError(_("Enter a suite and its components. A suite ending in / can leave components empty."))
        lines = ["Types: deb", f"URIs: {uri}", f"Suites: {suite}"]
        if components:
            lines.append(f"Components: {' '.join(components)}")
        key = self.apt_signed_by.get("text").strip()
        if key:
            if not key.startswith("/") or any(character.isspace() for character in key):
                raise ValueError(_("Enter an absolute path to the signing key."))
            lines.append(f"Signed-By: {key}")
        return f"sources.list.d/{name}", "\n".join(lines) + "\n"

    def _ask_save_apt_source(self):
        if self.busy or self.preview or self.pending_operation is not None:
            return
        path = self.apt_source_path
        text = self.apt_source_text.get("text") or ""
        if path is None:
            try:
                path, text = self._new_apt_source()
            except ValueError as error:
                self.application.notify(str(error), kind="error")
                return
        digest = self.apt_source_digest
        self._confirm_operation(
            _("Save APT source file?"),
            _("Save {file} using administrator authentication?").format(file=path),
            lambda: self._run_apt_source_change(
                partial(save_apt_source, path, text, digest), self._apt_source_saved,
            ),
        )

    def _inspect_apt_key(self, paths):
        if not paths or self.busy or self.preview or self.pending_operation is not None:
            return

        def confirm(result):
            if self.busy or self.pending_operation is not None:
                return
            fingerprint, key = result
            self._confirm_operation(
                _("Import this repository signing key?"),
                _("Check this fingerprint with the repository publisher before accepting.\n\n{fingerprint}").format(
                    fingerprint=" ".join(fingerprint[i:i + 4] for i in range(0, len(fingerprint), 4))
                ),
                lambda: self._run_apt_source_change(partial(save_signing_key, key), self._apt_key_saved),
            )

        self.application.run_task(
            partial(inspect_signing_key, Path(paths[0])), on_success=confirm,
            on_error=lambda error: self.application.notify(str(error), kind="error"),
        )

    def _run_apt_source_change(self, operation, on_success):
        self.busy = True
        self._begin_operation(_("Saving APT configuration…"))
        self.application.run_task(operation, on_success=on_success, on_error=self._operation_failed)

    def _apt_source_saved(self, _result):
        self.busy = False
        self.apt_editor.close()
        self._refresh_sources_window()
        message = _("APT sources saved. Use Check updates to load the new repository metadata.")
        self.status.set(text=message)
        self.operation_status.set(text=message)

    def _apt_key_saved(self, path):
        self.busy = False
        self.imported_key_path = path
        message = _("Signing key imported. Use its path in the repository’s Signed-By field.")
        self.apt_key_status.set(text=path, visible=True)
        self.apt_copy_key.set(visible=True)
        self.status.set(text=message)
        self.operation_status.set(text=message)

    def _complete_operation(self, message):
        self._queue_operation_output(1, message)
        self._flush_operation_output()
        self.status.set(text=message)
        self.operation_status.set(text=message)
        self.application.notify(message, kind="success")

    def _operation_finished(self, result):
        action, name, backend_id, known_updates = result
        self.busy = False
        if action == "install":
            self.install_selection.discard((name, backend_id))
            self._show_package_selection()
        if self.update_count is not None or known_updates:
            self._set_update_count(known_updates)
        completed = _("installed") if action == "install" else _("updated")
        self._complete_operation(_("Package {name} {action} successfully.").format(name=name, action=completed))
        self.reload()

    def _operation_failed(self, error):
        self.busy = False
        self.action_button.set(enabled=bool(self.selected_name))
        if isinstance(error, apt_resolution.Conflict) and self.operation_window.get("opened"):
            self._flush_operation_output()
            self.operation_lines.extend(str(error).splitlines())
            self._write_operation_output()
            self.operation_status.set(text=_("Dependency conflict. No packages were changed."))
            self.status.set(text=_("Review the alternative APT plans."))
            self.plans = error.plans
            self.plan_index = 0
            self._show_plan()
            return
        self._show_operation_error(error)

    def _next_plan(self):
        self.plan_index = (self.plan_index + 1) % len(self.plans)
        self._clear_operation_confirmation()
        self._show_plan()

    def _show_plan(self):
        plan = self.plans[self.plan_index]
        title = _("Dependency conflict · Option {number} of {total}").format(
            number=self.plan_index + 1, total=len(self.plans))
        self._confirm_operation(title, apt_resolution.describe(plan), partial(self._apply_plan, plan),
                                accept_text=_("Apply this plan"))
        self.next_plan.set(visible=len(self.plans) > 1)

    def _apply_plan(self, plan):
        if self.busy or self.preview:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self._begin_operation(_("Verifying the selected APT plan…"))

        def apply():
            apt_transaction.request(plan.action, plan.targets, self._queue_operation_output)
            installed = self.catalog.backends["apt"].configured_package_names()
            changed = {line.split()[1] for line in plan.changes if line.startswith("Inst ")}
            completed = installed.intersection(changed | set(plan.targets))
            for name in completed:
                self.catalog.set_installed(name, True)
            return completed, self.catalog.available_update_count()

        self.application.run_task(apply, on_success=self._plan_finished, on_error=self._operation_failed)

    def _plan_finished(self, result):
        self.busy = False
        completed, count = result
        self.install_selection.difference_update((name, "apt") for name in completed)
        self._show_package_selection()
        self._set_update_count(count)
        message = _("The selected APT plan was applied.")
        self._complete_operation(message)
        self.reload()
        if self.feature and self.feature_window.get("opened"):
            self.refresh_feature_choices()

    def _show_operation_error(self, error):
        details = str(error).strip()
        if any(message in details.casefold() for message in ("not enough disk space", "no space left on device")):
            summary = _("There is not enough disk space to complete the operation.")
        else:
            summary = _("The operation failed.")
        self._flush_operation_output()
        if details and details not in "\n".join(self.operation_lines):
            self.operation_lines.extend(details.splitlines())
            self._write_operation_output()
        self.status.set(text=_("{summary} See the operation log for details.").format(summary=summary))
        self.operation_status.set(text=summary)
        self.operation_button.set(enabled=True)
        self.application.notify(summary, kind="error")

    def _confirm_operation(self, title, message, callback, *, accept_text=None, danger=False):
        if self.pending_operation is None:
            self.pending_operation = callback
            self.operation_prompt_title.set(text=title)
            self.operation_prompt_message.set(text=message)
            self.operation_accept.set(text=accept_text or _("Accept"), variant="danger" if danger else "primary")
            self._show_operation_confirmation(True)
        self.operation_window.open()

    def _show_operation_confirmation(self, confirming):
        for control in (self.operation_prompt, self.operation_accept, self.operation_cancel):
            control.set(visible=confirming)
        for control in (self.operation_status, self.operation_log, self.operation_copy, self.operation_close):
            control.set(visible=not confirming)

    def _clear_operation_confirmation(self):
        if self.pending_operation is not None:
            self.pending_operation = None
            self.next_plan.set(visible=False)
            self._show_operation_confirmation(False)

    def _accept_operation(self):
        callback = self.pending_operation
        if callback is not None:
            self._clear_operation_confirmation()
            callback()

    def _begin_operation(self, message, *, show_log=True):
        with self.output_lock:
            self.pending_output.clear()
        self.operation_lines.clear()
        self.follow_operation_output = True
        self.operation_output.set(text="")
        self.operation_status.set(text=message)
        self.operation_button.set(enabled=True)
        if show_log:
            self.operation_window.open()
        self.output_timer.start()

    def _copy_operation_output(self):
        QGuiApplication.clipboard().setText(self.operation_output.get("text") or "")

    def _queue_operation_output(self, _fraction, line):
        with self.output_lock:
            self.pending_output.append(line)

    def _flush_operation_output(self):
        with self.output_lock:
            lines = tuple(self.pending_output)
            self.pending_output.clear()
        if lines:
            self.operation_lines.extend(lines)
            self._write_operation_output()
        if not self.busy:
            self.output_timer.stop()

    def check_updates(self, *, startup=False):
        if self.busy or self.preview or self.pending_operation is not None:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self.status.set(text=_("Refreshing package sources and checking for updates…"))
        self._begin_operation(_("Refreshing package sources and checking for updates…"), show_log=not startup)

        progress_callback = self._queue_operation_output

        def check():
            self.catalog.refresh_sources(progress_callback=progress_callback, background=startup)
            progress_callback(0, _("Checking for available updates…"))
            return self.catalog.check_updates()

        self.application.run_task(check, on_success=partial(self._updates_checked, startup=startup),
                                  on_error=self._refresh_failed)

    @staticmethod
    def _update_summary(count):
        return (_("Found {count} available updates.").format(count=count)
                if count else _("No updates are available."))

    def _updates_checked(self, count, *, startup=False):
        self.busy = False
        message = self._update_summary(count)
        self.status.set(text=message)
        self.operation_status.set(text=message)
        self._set_update_count(count)
        self._queue_operation_output(1, message)
        self._flush_operation_output()
        if startup:
            return
        self.search.set(text="")
        self._select_category(UPDATES_CATEGORY)

    def update_system(self):
        if self.busy or self.preview:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self.status.set(text=_("Updating system packages and Flatpak applications…"))
        self._begin_operation(_("Updating system packages and Flatpak applications…"))

        progress_callback = self._queue_operation_output

        def prepare():
            self.catalog.refresh_sources(progress_callback=progress_callback, reindex=False)
            progress_callback(0, "$ apt-get --simulate dist-upgrade")
            return plan_dist_upgrade()

        self.application.run_task(prepare, on_success=self._review_upgrade, on_error=self._refresh_failed)

    def _review_upgrade(self, removals):
        self.busy = False
        self._flush_operation_output()
        if not removals:
            self._apply_upgrade(())
            return
        self.action_button.set(enabled=bool(self.selected_name))
        self.operation_status.set(text=_("No packages were changed."))
        self.status.set(text=_("No packages were changed."))
        if self.operation_window.get("opened"):
            self._confirm_operation(
                _("Remove the listed packages?"),
                "apt-get dist-upgrade\n\n" + _("Additional APT removals") + "\n" + "\n".join(removals),
                partial(self._apply_upgrade, removals), accept_text=_("Update system"), danger=True,
            )

    def _apply_upgrade(self, approved):
        if self.busy or self.preview:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        message = _("Updating system packages and Flatpak applications…")
        self.status.set(text=message)
        self.operation_status.set(text=message)
        self.output_timer.start()
        progress_callback = self._queue_operation_output

        def operate():
            flatpak = self.catalog.backends.get("flatpak")
            scopes = flatpak.update_scopes() if flatpak else ()
            paths = (*snapshots.APT_PATHS, *(snapshots.flatpak_path(scope) for scope in scopes))
            snapshots.before_package_change(paths, _("Before system update"), progress_callback)
            results = []
            for backend_id, backend in self.catalog.backends.items():
                if backend_id == "flatpak":
                    success = backend.update_all(progress_callback=progress_callback, scopes=scopes)
                else:
                    success = backend.update_all(progress_callback=progress_callback, approved=approved)
                results.append((backend_id, success))
            failed = [backend for backend, success in results if not success]
            if failed:
                raise RuntimeError(_("Updates failed for: {backends}").format(backends=", ".join(failed)))
            self.catalog.refresh()
            return self.catalog.check_updates()

        self.application.run_task(operate, on_success=self._system_update_finished, on_error=self._refresh_failed)

    def _system_update_finished(self, count):
        self.busy = False
        self._set_update_count(count)
        self._complete_operation(_("System update completed. {count} updates remain.").format(count=count)
                                 if count else _("System is up to date."))
        if count:
            self.search.set(text="")
            self._select_category(UPDATES_CATEGORY)
            return
        self.reload()

    def refresh_catalog(self):
        if self.busy or self.pending_operation is not None:
            return
        self.busy = True
        self.action_button.set(enabled=False)
        self.status.set(text=_("Indexing package metadata already available on this system…"))
        self.application.run_task(
            self.catalog.refresh, on_success=self._refresh_finished, on_error=self._catalog_refresh_failed
        )

    def _refresh_finished(self, count):
        self.busy = False
        self._set_update_count(None)
        self.status.set(text=_("Indexed {count} packages from the current APT lists.").format(count=f"{count:,}"))
        self.reload()

    def _refresh_failed(self, error):
        self.busy = False
        self.action_button.set(enabled=bool(self.selected_name) and not self.preview)
        self._show_operation_error(error)

    def _catalog_refresh_failed(self, error):
        self.operation_lines.clear()
        self.operation_output.set(text="")
        self._refresh_failed(error)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=_("AçorOS Software Center"))
    parser.add_argument("--preview", action="store_true", help=_("Show sample data without accessing APT or changing packages."))
    parser.add_argument("--updates", action="store_true", help=_("Open the Updates view."))
    tools = parser.add_mutually_exclusive_group()
    tools.add_argument("--snapshots", action="store_true", help=_("Open the Snapshot Manager."))
    tools.add_argument("--live-recovery", action="store_true", help=_("Restore an installed system from a live session."))
    tools.add_argument("--grub-repair", action="store_true", help=_("Open GRUB Repair."))
    tools.add_argument("--welcome", action="store_true", help=_("Open AçorOS Welcome."))
    tools.add_argument("--system-tools", action="store_true", help=_("Open AçorOS System Tools."))
    tools.add_argument("--install-deb", type=Path, metavar="FILE", help=_("Review a local Debian package."))
    tools.add_argument("--package", metavar="NAME", help=_("Look up an APT package by its exact name."))
    tools.add_argument("--extras", choices=FEATURES, help=_("Open an optional software installer."))
    parser.add_argument("--autostart", action="store_true", help=_("Show AçorOS Welcome once per user and session type."))
    arguments = parser.parse_args(argv)
    if arguments.autostart and not arguments.welcome:
        parser.error(_("--autostart requires --welcome."))
    if arguments.install_deb is not None and (arguments.preview or arguments.updates):
        parser.error(_("--install-deb cannot be used with --preview or --updates."))
    if arguments.package and (arguments.preview or arguments.updates or not re.fullmatch(r"[a-z0-9][a-z0-9+.-]+", arguments.package)):
        parser.error(_("--package requires a valid APT package name and cannot be used with --preview or --updates."))
    if arguments.extras and (arguments.preview or arguments.updates):
        parser.error(_("--extras cannot be used with --preview or --updates."))
    if arguments.system_tools:
        if arguments.preview:
            parser.error(_("--system-tools cannot be used with --preview."))
        from .system_tools import main as system_tools_main

        return system_tools_main()
    if arguments.live_recovery or arguments.grub_repair:
        if arguments.preview:
            parser.error(_("Recovery tools cannot be used with --preview."))
        if arguments.live_recovery and not snapshots.is_live_session():
            parser.error(_("Offline snapshot recovery requires a live session."))
        from .recovery_tools import main as recovery_main

        return recovery_main(restore=arguments.live_recovery)
    if arguments.welcome:
        if arguments.preview:
            parser.error(_("--welcome cannot be used with --preview."))
        from .welcome import main as welcome_main

        return welcome_main(autostart=arguments.autostart)
    if arguments.snapshots:
        if arguments.preview:
            parser.error(_("--snapshots cannot be used with --preview."))
        if not snapshots.installed_on_btrfs():
            parser.error(_("Snapshot Manager requires an installed Btrfs system."))
        from .snapshot_manager import main as snapshots_main

        return snapshots_main()
    app = ui.App(title=_("AçorOS Software Center"), width=1180, height=800,
                 min_width=760, min_height=560, density="compact",
                 design_tokens={"font_size": 13})
    catalog = PreviewCatalog() if arguments.preview else PackageCatalog()
    with app:
        view = StoreView(catalog=catalog, preview=arguments.preview, open_updates=arguments.updates,
                         package_name=arguments.package, feature=arguments.extras,
                         deb_path=arguments.install_deb.absolute() if arguments.install_deb else None)
    build_centered(app, "acoros-software-center")
    view.bind_package_scrolling()
    view.bind_operation_scrolling()
    theme_adapter = SystemThemeAdapter(app)
    theme_adapter.start()
    if arguments.extras:
        view.feature_window.open()
        view.refresh_feature_choices()
    return app.run()
