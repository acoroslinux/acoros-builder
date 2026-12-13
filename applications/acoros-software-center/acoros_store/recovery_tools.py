# SPDX-License-Identifier: GPL-3.0-or-later
"""System Tools entry points for offline snapshots and GRUB repair."""

import builtins
from functools import partial
import json
import subprocess

import aurora_ui as ui

from .core import snapshots
from .system_theme import SystemThemeAdapter
from .window_placement import build_centered


def _(text):
    return builtins._(text)


def _volumes(btrfs_only):
    output = subprocess.run(
        ["/usr/bin/lsblk", "--json", "--list", "--paths", "--output", "PATH,SIZE,FSTYPE,UUID,RO,MOUNTPOINTS"],
        text=True, capture_output=True, timeout=10, check=True,
    )
    filesystems = {"btrfs"} if btrfs_only else {"btrfs", "ext2", "ext3", "ext4", "xfs"}
    return [
        row for row in json.loads(output.stdout)["blockdevices"]
        if row["fstype"] in filesystems and row["uuid"] and not row["ro"] and not any(row["mountpoints"] or ())
    ]


class RecoveryTools(ui.View):
    def __init__(self, *, restore=False, **properties):
        self.restore = restore
        self.live = snapshots.is_live_session()
        self.volumes = []
        self.records = []
        self.plan = None
        self.inspected = None
        self.busy = False
        super().__init__(**properties)

    def compose(self):
        self.confirmation = ui.Dialog(parent=self.application, accept_text=_("Continue"), cancel_text=_("Cancel"))
        with ui.Column(fill_width=True, fill_height=True, padding=22, gap=12):
            ui.Text(_("Restore from snapshot") if self.restore else _("GRUB repair"), size=24, weight="bold")
            if self.live:
                ui.Text(_("Select the unmounted filesystem containing your AçorOS installation."), muted=True, wrap=True)
                self.volume = ui.Select(items=[], index=-1, fill_width=True, on_select=self._target_changed)
            self.status = ui.Text("", fill_width=True, muted=True, wrap=True)
            if self.restore:
                self.options = ui.ListBox(
                    items=[], index=-1, fill_width=True, fill_height=True, on_select=self._update,
                    accessible_name=_("Snapshots available for restore"),
                )
            else:
                self.options = ui.Select(items=[], index=-1, fill_width=True, visible=False, on_select=self._update,
                                         accessible_name=_("BIOS installation disk"))
                ui.Spacer(fill_width=False)
            with ui.Row(fill_width=True, gap=8):
                if self.live:
                    self.refresh = ui.Button(_("Refresh devices"), variant="secondary", fill_width=False, on_click=self._refresh)
                self.inspect = ui.Button(_("Check target"), variant="secondary", fill_width=False, on_click=self._inspect)
                ui.Spacer(fill_height=False)
                if self.restore:
                    self.primary = ui.Button(_("Restore system"), fill_width=False, on_click=self._ask_primary)
                else:
                    self.rebuild = ui.Button(_("Rebuild boot menu"), variant="secondary", fill_width=False,
                                             on_click=partial(self._ask_grub, "rebuild-grub"))
                    self.primary = ui.Button(_("Reinstall GRUB"), fill_width=False, on_click=self._ask_primary)
        if self.live:
            self._refresh()
        else:
            self.status.set(text=_("Check the installed system before repairing its bootloader."))
            self._update()

    def _selection(self):
        if not self.live:
            return "current", _("this installation")
        index = self.volume.get("index")
        if 0 <= index < len(self.volumes):
            row = self.volumes[index]
            return row["uuid"], row["path"]
        return None, ""

    def _update(self, index=None):
        selection, description = self._selection()
        if self.live:
            self.volume.set(enabled=not self.busy)
            self.refresh.set(enabled=not self.busy)
        self.inspect.set(enabled=bool(selection) and not self.busy)
        ready = bool(self.inspected and self.inspected == selection and not self.busy)
        option = self.options.get("index")
        if self.restore:
            self.primary.set(enabled=ready and 0 <= option < len(self.records))
        else:
            self.rebuild.set(enabled=ready and self.plan is not None)
            self.primary.set(enabled=ready and bool(self.plan and (
                self.plan["mode"] == "uefi" or 0 <= option < len(self.plan["disks"])
            )))
        self.options.set(enabled=not self.busy)

    def _target_changed(self, index=None):
        self.records = []
        self.plan = None
        self.inspected = None
        self.options.set(items=[], index=-1, visible=self.restore)
        self.status.set(text=_("Check the selected target to continue."))
        self._update()

    def _run(self, task, finished):
        if self.busy:
            return
        self.busy = True
        self._update()

        def finish(result):
            self.busy = False
            finished(result)
            self._update()

        def failed(error):
            self.busy = False
            self.status.set(text=str(error))
            self._update()

        self.application.run_task(task, on_success=finish, on_error=failed)

    def _refresh(self):
        self._target_changed()
        self._run(partial(_volumes, self.restore), self._show_volumes)

    def _show_volumes(self, volumes):
        self.volumes = volumes
        self.volume.set(items=[f"{row['path']} · {row['size']} · {row['fstype']}" for row in volumes], index=-1)
        self.status.set(text=_("Select the installed system and choose Check target.") if volumes else
                        _("No unmounted system filesystems were found. Unlock any encrypted system device first."))

    def _inspect(self):
        selection, description = self._selection()
        if not selection:
            return
        self._target_changed()
        self.status.set(text=_("Checking the selected target…"))
        action = "inspect-live" if self.restore else "inspect-grub"

        def inspect():
            return json.loads(snapshots.recovery_command(action, selection))

        self._run(inspect, partial(self._inspected, selection))

    def _inspected(self, selection, result):
        self.inspected = selection
        if self.restore:
            self.records = result
            items = []
            for record in result:
                details = [record["date"], record["description"]] if record.get("date") else []
                details = [value for value in details if value]
                if not details:
                    details = [_("Kernel {kernel}").format(kernel=record["kernel"])]
                items.append(_("Snapshot {number}").format(number=record["number"]) + " · " + " · ".join(details))
            self.options.set(items=items, index=-1)
            self.status.set(text=_("Choose a snapshot to restore.") if result else _("No bootable snapshots were found."))
        else:
            self.plan = result
            disks = result["disks"]
            self.options.set(items=disks, index=-1, visible=result["mode"] == "bios" and bool(disks))
            if result["mode"] == "bios":
                message = _("BIOS installation. Select a whole disk to reinstall GRUB.")
                if not disks:
                    message = _("BIOS installation. No suitable boot disk was found.")
            else:
                message = _("UEFI installation. EFI System Partition mount point: {path}").format(path=result["efi"])
            self.status.set(text=message)

    def _ask(self, title, message, action, *arguments):
        self.confirmation.set(title=title, message=message)
        self.confirmation.on("accept", lambda: self._execute(action, *arguments))
        self.confirmation.open()

    def _ask_primary(self):
        if not self.restore:
            self._ask_grub("repair-grub")
            return
        selection, description = self._selection()
        index = self.options.get("index")
        if selection and selection == self.inspected and 0 <= index < len(self.records):
            number = self.records[index]["number"]
            self._ask(
                _("Restore snapshot {number}?").format(number=number),
                _("Replace the system root on {device} with snapshot {number}. The previous root is retained.").format(
                    device=description, number=number,
                ),
                "restore-live", selection, str(number),
            )

    def _ask_grub(self, action):
        selection, description = self._selection()
        if not self.plan or selection != self.inspected:
            return
        mode = self.plan["mode"]
        index = self.options.get("index")
        disk = ""
        if action == "repair-grub" and mode == "bios":
            if not 0 <= index < len(self.plan["disks"]):
                return
            disk = self.plan["disks"][index]
        if action == "rebuild-grub":
            title = _("Rebuild the GRUB boot menu?")
            message = _("Generate a new boot configuration for {system}.").format(system=description)
        else:
            title = _("Reinstall GRUB?")
            message = (_("Reinstall GRUB for {system} on BIOS disk {disk}?").format(system=description, disk=disk)
                       if disk else _("Reinstall EFI GRUB for {system} using its configured EFI System Partition?").format(
                           system=description,
                       ))
        self._ask(title, message, action, selection, disk, mode)

    def _execute(self, action, *arguments):
        self.status.set(text=_("Working on the selected installation…"))

        def finished(result):
            self._target_changed()
            self.status.set(text=result)

        self._run(partial(snapshots.recovery_command, action, *arguments), finished)


def main(*, restore=False):
    title = _("AçorOS Snapshot Recovery") if restore else _("AçorOS GRUB Repair")
    app = ui.App(title=title, width=790, height=510, min_width=640, min_height=370, density="compact")
    with app:
        RecoveryTools(restore=restore, fill_width=True, fill_height=True)
    build_centered(app, "acoros-snapshot-recovery" if restore else "acoros-grub-repair")
    theme = SystemThemeAdapter(app)
    theme.start()
    return app.run()
