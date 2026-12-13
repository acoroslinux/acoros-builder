# SPDX-License-Identifier: GPL-3.0-or-later
"""Open project links in a small GTK WebKit window."""

import argparse
import builtins
from pathlib import Path
from urllib.parse import urlsplit

from .i18n import setup_gettext
from .window_placement import centered_origin


def _(text):
    return builtins._(text)


def _require_webkit():
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")


def is_available():
    try:
        _require_webkit()
    except (ImportError, ValueError):
        return False
    return True


def _web_address(address):
    try:
        parts = urlsplit(address)
        return parts.scheme in {"http", "https"} and bool(parts.hostname) and parts.username is None
    except ValueError:
        return False


def main(argv=None):
    setup_gettext()
    parser = argparse.ArgumentParser(description=_("AçorOS Link Viewer"))
    parser.add_argument("url")
    args = parser.parse_args(argv)
    if not _web_address(args.url):
        parser.error(_("Enter a valid HTTP or HTTPS address."))
    if not is_available():
        parser.error(_("The Link Viewer requires GTK 3 and WebKitGTK 4.1."))
    import gi

    gi.require_version("GdkX11", "3.0")
    from gi.repository import GLib

    GLib.set_prgname("acoros-link-viewer")
    from gi.repository import Gdk, GdkX11, Gtk, WebKit2

    window = Gtk.Window(title=_("AçorOS Link Viewer"))
    window.set_default_size(1024, 720)
    display = Gdk.Display.get_default()
    if isinstance(display, GdkX11.X11Display):
        screen = display.get_primary_monitor()
        if screen is not None:
            area = screen.get_workarea()
            width, height = window.get_default_size()
            window.move(*centered_origin(area.x, area.y, area.width, area.height, width, height))
    window.set_icon_name("acoros-link-viewer")
    window.connect("destroy", Gtk.main_quit)
    header = Gtk.HeaderBar(title=_("AçorOS Link Viewer"), show_close_button=True)
    window.set_titlebar(header)

    context = WebKit2.WebContext.new_ephemeral()
    view = WebKit2.WebView.new_with_context(context)
    window.add(view)

    back = Gtk.Button.new_from_icon_name("go-previous-symbolic", Gtk.IconSize.BUTTON)
    back.set_tooltip_text(_("Back"))
    back.set_sensitive(False)
    back.connect("clicked", lambda _button: view.go_back())
    header.pack_start(back)
    reload_button = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
    reload_button.set_tooltip_text(_("Reload"))
    reload_button.connect("clicked", lambda _button: view.reload())
    header.pack_start(reload_button)
    view.get_back_forward_list().connect("changed", lambda *_args: back.set_sensitive(view.can_go_back()))
    view.connect("notify::title", lambda *_args: header.set_title(view.get_title() or _("AçorOS Link Viewer")))

    def decide_policy(webview, decision, kind):
        if kind in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            action = decision.get_navigation_action()
            address = action.get_request().get_uri()
            if not _web_address(address):
                decision.ignore()
                return True
            if kind == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
                decision.ignore()
                if action.is_user_gesture():
                    webview.load_uri(address)
                return True
        elif kind == WebKit2.PolicyDecisionType.RESPONSE and not decision.is_mime_type_supported():
            decision.download()
            return True
        return False

    def choose_download_destination(download, filename):
        chooser = Gtk.FileChooserNative.new(
            _("Save download"), window, Gtk.FileChooserAction.SAVE, _("Save"), _("Cancel"),
        )
        chooser.set_current_name(Path(filename).name)
        chooser.set_do_overwrite_confirmation(True)
        try:
            if chooser.run() == Gtk.ResponseType.ACCEPT:
                download.set_allow_overwrite(True)
                download.set_destination(chooser.get_uri())
            else:
                download.cancel()
        finally:
            chooser.destroy()
        return True

    view.connect("decide-policy", decide_policy)
    context.connect("download-started", lambda _context, download:
                    download.connect("decide-destination", choose_download_destination))
    view.load_uri(args.url)
    window.show_all()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
