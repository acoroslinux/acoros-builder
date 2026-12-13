# SPDX-License-Identifier: GPL-3.0-or-later
"""Qt session indicator for the AçorOS Software Center."""

import json
import logging
import os
import sqlite3
import sys
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QProcess, QStandardPaths, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import automatic
from .core.update_history import DAY, RETRY, check_interval, claim_notification, due, fresh_apt, history, retry_notification
from .update_notifications import DesktopNotifications


def badged(logo, color):
    pixmap = logo.pixmap(64, 64)
    if pixmap.isNull():
        return logo
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setWindow(0, 0, 64, 64)
        painter.setPen(QColor("#10242c"))
        painter.setBrush(QColor(color))
        painter.drawEllipse(38, 38, 25, 25)
    return QIcon(pixmap)


def summary(report):
    stamp = time.strftime("%x %X", time.localtime(report["checked_at"]))
    counts = " · ".join(f"{key} {count if count is not None else '?'}"
                        for key, count in report["sources"].items())
    return f"{stamp}  ·  {counts}"


class Indicator:
    def __init__(self):
        self.menu = QMenu()
        self.status = self.menu.addAction(_("Available updates"))
        self.status.setEnabled(False)
        self.sources = self.menu.addAction("")
        self.sources.setEnabled(False)
        self.metadata = self.menu.addAction("")
        self.metadata.setEnabled(False)
        self.menu.addSeparator()
        self.menu.addAction(_("AçorOS Software Center"), self.open_store)
        self.check_action = self.menu.addAction(_("Check for updates"), self.check)
        self.refresh_action = self.menu.addAction(_("Refresh") + " APT", lambda: self.check(refresh=True))
        self.log = self.menu.addMenu(_("Operation log"))
        self.menu.addSeparator()
        self.menu.addAction(_("Quit"), QApplication.quit)

        self.logo = QIcon("/usr/share/pixmaps/acoros.png")
        self.pending = badged(self.logo, "#ffae42")
        self.error = badged(self.logo, "#ff5268")
        self.busy = badged(self.logo, "#54aaff")
        self.tray = QSystemTrayIcon(self.logo)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self.activate)
        self.tray.messageClicked.connect(self.open_store)
        self.notifications = DesktopNotifications(self.open_store)
        self.tray.show()
        self.worker = QProcess()
        self.worker.finished.connect(self.finished)
        self.worker.errorOccurred.connect(self.process_error)
        self.timer = QTimer()
        self.timer.timeout.connect(self.poll)
        self.timer.start(10000)
        self.retry_after = 0
        self.plasma = "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
        # Plasma can register its tray before it can display popups.
        self.notify_after = time.monotonic() + 10 if self.plasma else 0
        self.notification_pending = False
        self.last_seen = None
        self.installing = False
        self.poll()

    @staticmethod
    def open_store():
        QProcess.startDetached("/usr/bin/acoros-software-center", ["--updates"])

    def activate(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_store()

    def check(self, *, refresh=False, scheduled=False):
        if self.worker.state() != QProcess.ProcessState.NotRunning:
            return
        self.check_action.setEnabled(False)
        self.refresh_action.setEnabled(False)
        message = (_("Refreshing package sources and checking for updates…")
                   if scheduled or refresh else _("Checking for available updates…"))
        self.display(message, self.busy)
        mode = "--scheduled" if scheduled else "--refresh" if refresh else "--check"
        self.worker.start(sys.executable, ["-m", "acoros_store.update_agent", mode])

    def display(self, text, icon):
        self.status.setText(text)
        self.tray.setToolTip(text)
        self.tray.setIcon(icon)

    def failed(self):
        self.retry_after = time.monotonic() + min(RETRY, check_interval() * 60)
        self.display(_("The operation failed."), self.error)

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.check_action.setEnabled(True)
            self.refresh_action.setEnabled(True)
            self.failed()

    def finished(self, code, exit_status):
        self.check_action.setEnabled(True)
        self.refresh_action.setEnabled(True)
        output = self.worker.readAllStandardOutput()
        errors = self.worker.readAllStandardError()
        if code == 2:
            try:
                denied = json.loads(bytes(output)).get("refresh") == "denied"
            except ValueError:
                denied = False
            self.display(_("Administrator authentication is required.") if denied
                         else _("APT repository refresh failed."), self.error)
            return
        if exit_status != QProcess.ExitStatus.NormalExit or code not in (0, 1) or not output:
            logging.warning("Update check failed: %s", bytes(errors).decode(errors="replace"))
            self.failed()
            return
        self.last_seen = None
        self.poll()

    def notify(self, report):
        count = report["available"]
        title = _("AçorOS Software Center")
        body = (_("Updates ({count})").format(count=count) if count else _("System is up to date."))

        def fallback():
            if not self.plasma and self.tray.isSystemTrayAvailable() and self.tray.supportsMessages():
                self.tray.showMessage(title, body, self.logo)
            else:
                try:
                    retry_notification(report)
                    self.notification_pending = True
                    self.notify_after = time.monotonic() + 10
                except (OSError, sqlite3.Error):
                    logging.exception("Could not release notification")

        self.notifications.send(title, body, fallback)

    def poll(self):
        if self.worker.state() != QProcess.ProcessState.NotRunning:
            return
        try:
            records = history()
            latest = records[0] if records else None
            minutes = check_interval()
            attempts = [automatic.last_attempt(scope) for scope in (*automatic.SYSTEM, automatic.USER)]
            if any(job.get("status") == "running" and 0 <= time.time() - job["time"] < DAY
                   for job in attempts):
                self.installing = True
                return
            finished = max((job["time"] for job in attempts if job.get("status") == "completed"), default=0)
            if minutes and (self.installing or (latest and latest["checked_at"] < int(finished) <= time.time())):
                self.installing = False
                if time.monotonic() >= self.retry_after:
                    self.check()
                return
            if latest and latest != self.last_seen:
                self.log.clear()
                for item in records:
                    self.log.addAction(summary(item)).setEnabled(False)
                self.sources.setText(summary(latest))
                stamp = latest.get("apt_refreshed_at")
                date = time.strftime("%x %X", time.localtime(stamp)) if stamp else "?"
                self.metadata.setText(f"APT · {_('Refresh')} · {date}")
                if not latest["complete"]:
                    message = _("APT repository refresh failed.") if latest.get("refresh_error") else _("The operation failed.")
                    self.display(message, self.error)
                else:
                    count = latest["available"]
                    text = _("Updates ({count})").format(count=count)
                    if not fresh_apt(latest):
                        text += " · APT ?"
                    self.display(text, self.pending if count else self.logo)
                self.last_seen = latest
                self.notification_pending = True
            if latest and self.notification_pending and time.monotonic() >= self.notify_after:
                self.notification_pending = False
                if claim_notification(latest):
                    self.notify(latest)
            if due(latest, minutes) and time.monotonic() >= self.retry_after:
                self.check(scheduled=True)
        except (OSError, sqlite3.Error, ValueError):
            logging.exception("Could not read update history")
            self.failed()


def run():
    app = QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("AçorOS Update Indicator")
    runtime = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.RuntimeLocation))
    lock = QLockFile(str(runtime / "acoros-updates.lock"))
    if not lock.tryLock(0):
        return 0
    indicator = Indicator()
    return app.exec()
