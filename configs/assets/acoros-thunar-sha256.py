#!/usr/bin/python3 -I
"""Compare a local file with a user-supplied SHA256 checksum."""

from gettext import gettext as _
import hashlib
from pathlib import Path
import re
import sys


def compare(expected, actual):
    expected = expected.strip().split()
    if not expected:
        return ""
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected[0]):
        return _("Enter a SHA256 checksum with 64 hexadecimal characters.")
    return _("Checksums match.") if expected[0].lower() == actual else _("Checksums do not match.")


def main(path):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    window = Gtk.Window(title=_("Verify SHA256"))
    window.set_icon_name("security-high")
    window.set_border_width(20)
    window.set_position(Gtk.WindowPosition.CENTER)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    window.add(box)
    box.add(Gtk.Label(label=path.name, xalign=0, wrap=True, max_width_chars=64))
    progress = Gtk.ProgressBar()
    box.add(progress)
    result = Gtk.Entry(editable=False, width_chars=68)
    box.add(result)
    expected = Gtk.Entry(placeholder_text=_("Paste the expected SHA256 checksum"))
    box.add(expected)
    status = Gtk.Label(label=_("Calculating checksum…"), xalign=0)
    box.add(status)
    button = Gtk.Button(label=_("Cancel"))
    box.add(button)
    button.connect("clicked", lambda *_: window.destroy())
    window.connect("destroy", Gtk.main_quit)
    window.show_all()
    expected.grab_focus()

    def calculate():
        digest = hashlib.sha256()
        try:
            if not path.is_file():
                raise ValueError(_("Select a regular file."))
            before = path.stat()
            with path.open("rb") as stream:
                while data := stream.read(1024 * 1024):
                    digest.update(data)
                    progress.set_fraction(min(1, stream.tell() / max(before.st_size, 1)))
                    yield True
            after = path.stat()
            if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
                raise ValueError(_("The file changed. Calculate the checksum again."))
            progress.set_fraction(1)
            actual = digest.hexdigest()
            result.set_text(actual)
            expected.connect("changed", lambda entry: status.set_text(compare(entry.get_text(), actual)))
            status.set_text(compare(expected.get_text(), actual))
        except (ValueError, OSError) as error:
            status.set_text(str(error))
        button.set_label(_("Close"))
        yield False

    GLib.idle_add(next, calculate())
    Gtk.main()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
