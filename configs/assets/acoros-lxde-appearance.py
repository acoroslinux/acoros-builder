"""Publish LXSession theme changes to applications using GSettings or portals."""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk


def sync_theme():
    theme = settings.get_property("gtk-theme-name")
    if not theme:
        return
    # Compare theme colors for dark variants without a suffix in their name.
    style = probe.get_style_context()
    has_bg, bg = style.lookup_color("theme_bg_color")
    has_fg, fg = style.lookup_color("theme_fg_color")
    if has_bg and has_fg:
        dark = bg.red + 2 * bg.green + bg.blue < fg.red + 2 * fg.green + fg.blue
    else:
        dark = "dark" in theme.casefold() or theme.casefold() == "highcontrastinverse"
    scheme = "prefer-dark" if dark else "prefer-light"
    for key, value in (("gtk-theme", theme), ("color-scheme", scheme)):
        if interface.get_string(key) != value:
            interface.set_string(key, value)


if __name__ == "__main__":
    interface = Gio.Settings.new("org.gnome.desktop.interface")
    settings = Gtk.Settings.get_default()
    probe = Gtk.Label()
    # Let GTK reload its style provider before sampling the new palette.
    settings.connect("notify::gtk-theme-name", lambda *_: GLib.idle_add(sync_theme))
    sync_theme(settings)
    Gtk.main()
