# SPDX-License-Identifier: GPL-3.0-or-later
"""Blocking client for APT refreshes. Call only from a worker."""

import time

from gi.repository import Gio, GLib

NAME = "org.acoros.Updates1"
PATH = "/org/acoros/Updates1"


def set_automatic(scope, enabled):
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    bus.call_sync(NAME, PATH, NAME, "SetAutomatic", GLib.Variant("(sb)", (scope, enabled)),
                  GLib.VariantType.new("()"), Gio.DBusCallFlags.NONE, 130000, None)


def request_refresh(*, scheduled=False, output_callback=None):
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)

        def call(method, args, timeout):
            result = bus.call_sync(NAME, PATH, NAME, method, args, GLib.VariantType.new("(s)"),
                                   Gio.DBusCallFlags.NONE, timeout, None)
            return result.unpack()[0]

        job = call("ScheduledRefresh" if scheduled else "RequestRefresh", None, 130000)
        offset = 0
        deadline = time.monotonic() + 930
        while time.monotonic() < deadline:
            state = call("GetJob", GLib.Variant("(s)", (job,)), 5000)
            if output_callback and not scheduled:
                reply = bus.call_sync(NAME, PATH, NAME, "GetOutput", GLib.Variant("(su)", (job, offset)),
                                      GLib.VariantType.new("(as)"), Gio.DBusCallFlags.NONE, 5000, None)
                lines, = reply.unpack()
                for line in lines:
                    output_callback(line)
                offset += len(lines)
            if state != "running":
                return state
            time.sleep(1)
        return "timeout"
    except GLib.Error as error:
        if Gio.DBusError.get_remote_error(error) == NAME + ".Denied":
            return "denied"
        return "unavailable"
