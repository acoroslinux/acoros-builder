# SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop interface for the AçorOS Snapper profiles."""

import builtins
import shutil
from functools import partial
from pathlib import Path

import aurora_ui as ui

from .core import snapshots
from .system_theme import SystemThemeAdapter
from .window_placement import build_centered


def _(text):
    return builtins._(text)


class SnapshotManager(ui.View):
    def compose(self):
        self.volumes = []
        self.records = []
        self.busy = False
        self.pending = None
        self.confirmation = ui.Dialog(
            parent=self.application, accept_text=_("Continue"), cancel_text=_("Cancel"),
            on_accept=self._confirm, on_reject=self._discard, on_close=self._discard,
        )
        with ui.Column(fill_width=True, fill_height=True, padding=22, gap=12):
            ui.Text(_("Snapshot Manager"), size=24, weight="bold")
            ui.Text(_("Create and manage Btrfs snapshots for package storage."), muted=True)
            self.volume_picker = ui.Select(items=[], fill_width=True, on_select=self._volume_changed)
            self.status = ui.Text(_("Finding Btrfs subvolumes…"), fill_width=True, muted=True)
            with ui.Row(fill_width=True, gap=8):
                self.enable_button = ui.Button(_("Enable protection"), on_click=self._enable, enabled=False)
                self.list_button = ui.Button(_("List snapshots"), on_click=self._list, enabled=False)
                self.create_button = ui.Button(_("Create snapshot"), on_click=self._create, enabled=False)
            self.snapshot_list = ui.ListBox(
                items=[], fill_width=True, fill_height=True, on_select=lambda _index: self._update_controls()
            )
            with ui.Row(fill_width=True, gap=8):
                self.maintenance_button = ui.Button(
                    _("Clean up snapshots"), variant="secondary", enabled=False, fill_width=False,
                    on_click=self._maintain,
                )
                self.restore_button = ui.Button(
                    _("Restore system"), variant="danger", enabled=False, fill_width=False,
                    on_click=self._recover,
                )
                ui.Spacer(fill_width=True, fill_height=False)
                self.delete_button = ui.Button(
                    _("Delete snapshot"), variant="danger", enabled=False, fill_width=False,
                    on_click=self._delete,
                )
        if snapshots.SNAPPER.is_file():
            self._run(snapshots.discover_subvolumes, self._show_volumes)
        else:
            self.status.set(text=_("Install Snapper to manage Btrfs snapshots."))

    def _volume(self):
        index = self.volume_picker.get("index")
        return self.volumes[index] if 0 <= index < len(self.volumes) else None

    def _number(self):
        index = self.snapshot_list.get("index")
        return self.records[index][0] if 0 <= index < len(self.records) else None

    def _update_controls(self):
        volume = self._volume()
        enabled = volume is not None and snapshots.configured(volume)
        self.volume_picker.set(enabled=bool(self.volumes) and not self.busy)
        self.enable_button.set(enabled=volume is not None and not enabled and not self.busy)
        self.list_button.set(enabled=enabled and not self.busy)
        self.create_button.set(enabled=enabled and not self.busy)
        self.delete_button.set(enabled=enabled and not self.busy and self._number() is not None)
        can_recover = (enabled and volume == Path("/") and not self.busy
                       and self._number() is not None and snapshots.RECOVERY_HELPER.is_file())
        self.maintenance_button.set(enabled=enabled and not self.busy and snapshots.RECOVERY_HELPER.is_file())
        self.restore_button.set(enabled=can_recover)

    def _show_volumes(self, volumes):
        self.volumes = volumes
        self.volume_picker.set(items=[str(path) for path in volumes], index=0 if volumes else -1)
        self._volume_changed(self.volume_picker.get("index"))

    def _volume_changed(self, _index):
        self.records = []
        self.snapshot_list.set(items=[], index=-1)
        volume = self._volume()
        if volume is None:
            message = _("No supported Btrfs subvolumes were found.")
        elif snapshots.configured(volume):
            message = _("Snapshot protection is enabled. Select List snapshots to view saved snapshots.")
        else:
            message = _("Enable protection to create snapshots for this subvolume.")
        if volume is not None:
            try:
                free = shutil.disk_usage(volume).free / (1024 ** 3)
            except OSError:
                pass
            else:
                message += " " + _("{free:.1f} GiB free.").format(free=free)
        self.status.set(text=message)
        self._update_controls()

    def _run(self, task, finished):
        if self.busy:
            return
        self.busy = True
        self._update_controls()

        def success(result):
            self.busy = False
            finished(result)
            self._update_controls()

        def failure(error):
            self.busy = False
            self.status.set(text=str(error))
            self._update_controls()

        self.application.run_task(task, on_success=success, on_error=failure)

    def _ask(self, title, message, action):
        self.pending = action
        self.confirmation.set(title=title, message=message)
        self.confirmation.open()

    def _discard(self):
        self.pending = None

    def _confirm(self):
        action, self.pending = self.pending, None
        if action is not None:
            action()

    def _enable(self):
        volume = self._volume()
        if volume is not None:
            self._ask(
                _("Enable snapshot protection?"),
                _("Set up Snapper for {volume} and take a snapshot before package changes to this subvolume.")
                .format(volume=volume),
                lambda: self._run(partial(snapshots.enable, volume), self._volume_changed),
            )

    def _list(self):
        volume = self._volume()
        if volume is not None:
            self._run(partial(snapshots.list_snapshots, volume), self._show_snapshots)

    def _show_snapshots(self, records):
        self.records = records
        self.snapshot_list.set(
            items=[f"#{number}   {date}   {description}" for number, date, description in records],
            index=-1,
        )
        self.status.set(text=_("Saved snapshots") if records else _("No saved snapshots."))

    def _create_and_maintain(self, volume):
        number = snapshots.create(volume, _("Manual snapshot"))
        message = _("Created snapshot {number}.").format(number=number)
        return self._maintain_after_change(volume, message)

    def _create(self):
        volume = self._volume()
        if volume is not None:
            self._run(partial(self._create_and_maintain, volume), self._changed)

    def _delete(self):
        volume, number = self._volume(), self._number()
        if volume is not None and number is not None:
            self._ask(
                _("Delete snapshot {number}?").format(number=number),
                _("Permanently remove this snapshot from {volume}?").format(volume=volume),
                lambda: self._run(
                    partial(self._delete_and_maintain, volume, number),
                    self._changed,
                ),
            )

    def _delete_and_maintain(self, volume, number):
        snapshots.delete(volume, number)
        return self._maintain_after_change(volume, _("Snapshot deleted."))

    def _maintain_after_change(self, volume, message):
        if snapshots.RECOVERY_HELPER.is_file():
            try:
                message += " " + snapshots.maintain(volume)
            except RuntimeError as error:
                message += " " + _("Snapshot maintenance did not complete: {error}").format(error=error)
        return snapshots.list_snapshots(volume), message

    def _changed(self, result):
        records, message = result
        self._show_snapshots(records)
        self.status.set(text=message)

    def _maintain(self):
        volume = self._volume()
        if volume is None:
            return
        self._ask(
            _("Clean up old automatic snapshots?"),
            _("Keep the six most recent automatic snapshots. Manual and important snapshots are kept. "
              "On the system volume, this also refreshes the GRUB snapshot submenu."),
            lambda: self._run(partial(self._maintain_after_change, volume, ""), self._changed),
        )

    def _recover(self):
        number = self._number()
        if self._volume() != Path("/") or number is None:
            return
        self._ask(
            _("Restore the system from snapshot {number}?").format(number=number),
            _("The selected system state will start on the next boot. Restart as soon as the operation completes."),
            lambda: self._run(partial(snapshots.recover_system, "restore", number), self._recovery_ready),
        )

    def _recovery_ready(self, result):
        self.status.set(text=result)


def main():
    app = ui.App(title=_("AçorOS Snapshot Manager"), width=820, height=610,
                 min_width=600, min_height=420, density="compact")
    with app:
        SnapshotManager(fill_width=True, fill_height=True)
    build_centered(app, "acoros-snapshot-manager")
    theme = SystemThemeAdapter(app)
    theme.start()
    return app.run()
