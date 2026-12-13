#!/usr/bin/python3 -I
"""Handle one local Thunar selection without shell expansion."""

import os
from pathlib import Path
import stat
import subprocess
import sys


def make_executable(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        mode = os.fstat(fd).st_mode
        if not stat.S_ISREG(mode):
            raise ValueError("Select a regular file.")
        os.fchmod(fd, stat.S_IMODE(mode) | stat.S_IXUSR)
    finally:
        os.close(fd)


def create_link(path, gtk):
    dialog = gtk.FileChooserDialog(title="Create Symbolic Link", action=gtk.FileChooserAction.SAVE)
    dialog.add_buttons("Cancel", gtk.ResponseType.CANCEL, "Create Link", gtk.ResponseType.ACCEPT)
    dialog.set_local_only(True)
    dialog.set_current_folder(str(path.parent))
    dialog.set_current_name("Link to " + path.name)
    try:
        if dialog.run() == gtk.ResponseType.ACCEPT:
            Path(dialog.get_filename()).symlink_to(path)
    finally:
        dialog.destroy()


def run(action, path, gtk):
    if not path.is_absolute():
        raise ValueError("Select a local path.")
    if action == "copy":
        subprocess.run(["/usr/bin/xclip", "-selection", "clipboard"], input=os.fsencode(path), check=True)
    elif action == "link":
        create_link(path, gtk)
    elif action == "executable":
        make_executable(path)
    elif action == "terminal":
        subprocess.run(["/usr/bin/xfce4-terminal", "--disable-server", "--working-directory=" + str(path),
                        "--title=Administrator", "--execute", "/usr/bin/pkexec", "--keep-cwd",
                        "/bin/bash", "-l"], check=True)
    else:
        raise ValueError("Unknown file action.")


if __name__ == "__main__":
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk

    try:
        run(sys.argv[1], Path(sys.argv[2]), Gtk)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                                   text="The file action failed.")
        dialog.format_secondary_text(str(error))
        dialog.run()
        dialog.destroy()
        sys.exit(1)
