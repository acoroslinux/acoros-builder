# SPDX-License-Identifier: GPL-3.0-or-later
"""Send update messages through the desktop notification service."""

import logging

from gi.repository import Gio, GLib


class DesktopNotifications:
    def __init__(self, open_store):
        self.open_store = open_store
        self.bus = None
        self.message_id = 0

    def _action(self, connection, sender, path, interface, signal, parameters):
        message_id, action = parameters.unpack()
        if message_id == self.message_id and action == "default":
            self.open_store()

    def send(self, title, body, fallback):
        name = "org.freedesktop.Notifications"
        try:
            if self.bus is None or self.bus.is_closed():
                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                self.bus.signal_subscribe(name, name, "ActionInvoked", "/org/freedesktop/Notifications",
                                          None, Gio.DBusSignalFlags.NONE, self._action)
            hints = {"desktop-entry": GLib.Variant("s", "acoros-software-center"),
                     "urgency": GLib.Variant("y", 1)}
            args = GLib.Variant("(susssasa{sv}i)", (
                title, self.message_id, "/usr/share/pixmaps/acoros.png", title, body,
                ["default", title], hints, -1,
            ))
            self.bus.call(name, "/org/freedesktop/Notifications", name, "Notify", args,
                          GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, 5000,
                          None, self._sent, fallback)
        except GLib.Error as error:
            logging.warning("Notification service unavailable: %s", error)
            fallback()

    def _sent(self, bus, result, fallback):
        try:
            self.message_id, = bus.call_finish(result).unpack()
        except GLib.Error as error:
            logging.warning("Notification failed: %s", error)
            self.message_id = 0
            fallback()
            return
        if not self.message_id:
            fallback()
