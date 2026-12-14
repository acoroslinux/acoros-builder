"""Run with dbus-run-session on a private test bus, never on a desktop bus."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.skipif(os.environ.get("ACOROS_TEST_PRIVATE_BUS") != "1", reason="requires dbus-run-session")
def test_private_refresh_bus(monkeypatch, tmp_path):
    pytest.importorskip("gi.repository.Gio")
    app = Path(__file__).resolve().parents[1] / "applications/acoros-software-center"
    monkeypatch.syspath_prepend(str(app))
    from acoros_store import update_service as service


    Gio, GLib = service.Gio, service.GLib
    address = os.environ["DBUS_SESSION_BUS_ADDRESS"]
    monkeypatch.setenv("DBUS_SYSTEM_BUS_ADDRESS", address)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    daemon = service.Service()
    monkeypatch.setattr(service.automatic, "POLICY", tmp_path / "policy")
    monkeypatch.setattr(service.automatic, "allowed_session", lambda: True)
    def refresh(output):
        output("Hit:1 https://user:secret@example.com Debian")
        output("Reading package lists...")
        return "succeeded"

    monkeypatch.setattr(service, "refresh", refresh)
    monkeypatch.setattr(service, "scheduled_refresh", lambda output: "offline")
    authority = Gio.DBusNodeInfo.new_for_xml("""
    <node><interface name="org.freedesktop.PolicyKit1.Authority">
    <method name="CheckAuthorization">
      <arg type="(sa{sv})" direction="in"/><arg type="s" direction="in"/>
      <arg type="a{ss}" direction="in"/><arg type="u" direction="in"/>
      <arg type="s" direction="in"/><arg type="(bba{ss})" direction="out"/>
    </method></interface></node>""")
    decisions = iter([False, True, True, True])

    def authorize(connection, sender, path, interface, method, parameters, invocation):
        invocation.return_value(GLib.Variant("((bba{ss}))", ((next(decisions), False, {}),)))

    register = getattr(bus, "register_object_with_closures2", bus.register_object)
    register("/org/freedesktop/PolicyKit1/Authority", authority.interfaces[0], authorize)
    register(service.PATH, service.INTERFACE, daemon.handle)
    for name in ("org.freedesktop.PolicyKit1", service.NAME):
        reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "RequestName", GLib.Variant("(su)", (name, 4)), None, 0, 3000, None)
        assert reply.unpack() == (1,)
    loop = GLib.MainLoop()
    client = subprocess.Popen([sys.executable, "-c",
        "from acoros_store.core.refresh_client import request_refresh, set_automatic; "
        "lines = []; print(request_refresh(), request_refresh(output_callback=lines.append), "
        "request_refresh(scheduled=True)); print(*lines); set_automatic('apt', True)"],
        env=dict(os.environ, PYTHONPATH=str(app)), stdout=subprocess.PIPE, text=True, cwd=tmp_path)
    def done():
        if client.poll() is not None:
            loop.quit()
            return False
        return True
    GLib.timeout_add(50, done)
    GLib.timeout_add_seconds(10, loop.quit)
    loop.run()
    if client.poll() is None:
        client.kill()
    assert client.communicate()[0].strip() == "denied succeeded offline\nHit:1 https://example.com Debian Reading package lists..."
    assert (tmp_path / "policy/apt").is_file()


@pytest.mark.skipif(os.environ.get("ACOROS_TEST_PRIVATE_BUS") != "1", reason="requires dbus-run-session")
def test_plasma_notifications(monkeypatch):
    pytest.importorskip("gi.repository.Gio")
    pytest.importorskip("PySide6.QtWidgets")
    from gi.repository import Gio, GLib
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "applications/acoros-software-center"))
    from acoros_store.update_notifications import DesktopNotifications

    app = QApplication.instance() or QApplication([])
    name = "org.freedesktop.Notifications"
    path = "/org/freedesktop/Notifications"
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                          "RequestName", GLib.Variant("(su)", (name, 4)), None, 0, 3000, None)
    assert reply.unpack() == (1,)
    interface = Gio.DBusNodeInfo.new_for_xml("""
    <node><interface name="org.freedesktop.Notifications">
    <method name="Notify">
      <arg type="s"/><arg type="u"/><arg type="s"/><arg type="s"/>
      <arg type="s"/><arg type="as"/><arg type="a{sv}"/><arg type="i"/>
      <arg type="u" direction="out"/>
    </method></interface></node>""")
    received = []

    def notify(connection, sender, object_path, iface, method, parameters, invocation):
        received.append(parameters.unpack()[4])
        invocation.return_value(GLib.Variant("(u)", (42,)))
        bus.emit_signal(None, path, name, "ActionInvoked", GLib.Variant("(us)", (42, "default")))

    register = getattr(bus, "register_object_with_closures2", bus.register_object)
    registration = register(path, interface.interfaces[0], notify)
    def opened():
        received.append("opened")
        app.quit()

    notifications = DesktopNotifications(opened)
    notifications.send("AçorOS", "Updates (3)", lambda: received.append("fallback"))
    QTimer.singleShot(3000, app.quit)
    app.exec()
    bus.unregister_object(registration)
    app.shutdown()
    assert received == ["Updates (3)", "opened"]
