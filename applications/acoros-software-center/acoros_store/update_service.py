# SPDX-License-Identifier: GPL-3.0-or-later
"""D-Bus activated APT metadata service. Run as an isolated script."""

import os
import re
import sys
import threading
import time
import uuid
from pathlib import Path

from gi.repository import Gio, GLib

if __name__ == "__main__" and sys.flags.isolated:
    sys.path.insert(0, "/usr/lib/acoros-software-center")

from acoros_store import automatic
from acoros_store.core.process import run_process

NAME = "org.acoros.Updates1"
PATH = "/org/acoros/Updates1"
STAMP = Path("/var/lib/apt/acoros-update-success-stamp")
ATTEMPT = Path("/run/acoros-apt-refresh-attempt")
INTERFACE = Gio.DBusNodeInfo.new_for_xml(f"""
<node>
  <interface name="{NAME}">
    <method name="RequestRefresh"><arg type="s" direction="out" name="job"/></method>
    <method name="ScheduledRefresh"><arg type="s" direction="out" name="job"/></method>
    <method name="SetAutomatic">
      <arg type="s" direction="in" name="scope"/>
      <arg type="b" direction="in" name="enabled"/>
    </method>
    <method name="GetJob">
      <arg type="s" direction="in" name="job"/>
      <arg type="s" direction="out" name="state"/>
    </method>
    <method name="GetOutput">
      <arg type="s" direction="in" name="job"/>
      <arg type="u" direction="in" name="offset"/>
      <arg type="as" direction="out" name="lines"/>
    </method>
  </interface>
</node>
""").interfaces[0]


def refresh(output_callback=None):
    try:
        success, _output = run_process(
            ["/usr/bin/apt-get", "--error-on=any", "update"],
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "HOME": "/root"},
            cwd="/", timeout=900, output_callback=output_callback,
        )
        if not success:
            return "failed"
        STAMP.touch(mode=0o644)
        return "succeeded"
    except OSError:
        return "failed"


def scheduled_refresh(output_callback=None):
    """Bound downloads across sessions and D-Bus service restarts."""
    try:
        now = time.time()
        if STAMP.exists() and 0 <= now - STAMP.stat().st_mtime < 1800:
            return "succeeded"
        if ATTEMPT.exists() and 0 <= now - ATTEMPT.stat().st_mtime < 300:
            return "deferred"
        ATTEMPT.touch(mode=0o600)
        if not Gio.NetworkMonitor.get_default().get_network_available():
            return "offline"
        return refresh(output_callback)
    except (OSError, GLib.Error):
        return "failed"


class Service:
    def __init__(self):
        self.jobs = {}
        self.logs = {}
        self.readers = {}
        self.current = None
        self.pending = set()
        self.idle_since = time.monotonic()

    def handle(self, bus, sender, path, interface, method, parameters, invocation):
        if method == "GetOutput":
            job, offset = parameters.unpack()
            if sender not in self.readers.get(job, ()):
                invocation.return_dbus_error(NAME + ".Denied", "Output unavailable")
                return
            invocation.return_value(GLib.Variant("(as)", (self.logs[job][offset:],)))
            return
        if method == "GetJob":
            job, = parameters.unpack()
            invocation.return_value(GLib.Variant("(s)", (self.jobs.get(job, "unknown"),)))
            return
        scheduled = method == "ScheduledRefresh"
        if method not in ("RequestRefresh", "ScheduledRefresh", "SetAutomatic") or sender in self.pending or len(self.pending) >= 8:
            invocation.return_dbus_error(NAME + ".Busy", "Request unavailable")
            return
        action = "org.acoros.updates.scheduled-refresh" if scheduled else "org.acoros.updates.refresh"
        change = None
        if method == "SetAutomatic":
            change = parameters.unpack()
            if change[0] not in automatic.SYSTEM:
                invocation.return_dbus_error(NAME + ".Invalid", "Unknown update scope")
                return
            action = "org.acoros.updates.configure"
        self.pending.add(sender)
        subject = ("system-bus-name", {"name": GLib.Variant("s", sender)})
        args = GLib.Variant("((sa{sv})sa{ss}us)", (subject, action, {}, 0 if scheduled else 1, ""))
        bus.call("org.freedesktop.PolicyKit1", "/org/freedesktop/PolicyKit1/Authority",
                 "org.freedesktop.PolicyKit1.Authority", "CheckAuthorization", args,
                 GLib.VariantType.new("((bba{ss}))"), Gio.DBusCallFlags.NONE, 120000,
                 None, self.authorized, (sender, invocation, change, scheduled))

    def authorized(self, bus, result, request):
        sender, invocation, change, scheduled = request
        self.pending.discard(sender)
        self.idle_since = time.monotonic()
        try:
            allowed = bus.call_finish(result).unpack()[0][0]
        except GLib.Error:
            allowed = False
        if not allowed:
            invocation.return_dbus_error(NAME + ".Denied", "Authorization failed")
            return
        if change is not None:
            try:
                automatic.set_enabled(*change)
            except (OSError, RuntimeError):
                invocation.return_dbus_error(NAME + ".Failed", "Could not save update policy")
            else:
                invocation.return_value(GLib.Variant("()", ()))
            return
        if self.current is None:
            self.current = uuid.uuid4().hex
            self.jobs[self.current] = "running"
            self.logs[self.current] = []
            self.readers[self.current] = set()
            if len(self.jobs) > 32:
                oldest = next(iter(self.jobs))
                for records in (self.jobs, self.logs, self.readers):
                    del records[oldest]
            threading.Thread(target=self.worker, args=(scheduled,), daemon=True).start()
        if not scheduled:
            self.readers[self.current].add(sender)
        invocation.return_value(GLib.Variant("(s)", (self.current,)))

    def worker(self, scheduled):
        lines = self.logs[self.current]

        def record(line):
            # One writer per job. Strip URI credentials and bound D-Bus replies.
            if len(lines) < 1000:
                line = re.sub(r"(://)[^\s/]+@", r"\1", line.replace("\x00", ""))
                lines.append(line[:2048])

        GLib.idle_add(self.finished, scheduled_refresh(record) if scheduled else refresh(record))

    def finished(self, state):
        self.jobs[self.current] = state
        self.current = None
        self.idle_since = time.monotonic()

    def idle(self, loop):
        if not self.current and not self.pending and time.monotonic() - self.idle_since >= 60:
            loop.quit()
            return False
        return True


def main():
    if os.geteuid() != 0:
        raise SystemExit("System service requires root")
    loop = GLib.MainLoop()
    service = Service()
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    register = getattr(bus, "register_object_with_closures2", bus.register_object)
    register(PATH, INTERFACE, service.handle, None, None)
    Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.DO_NOT_QUEUE,
                                   None, lambda *_: loop.quit())
    GLib.timeout_add_seconds(10, service.idle, loop)
    loop.run()


if __name__ == "__main__":
    main()
