from pathlib import Path
import runpy
from xml.etree import ElementTree

import pytest

from deb_dev_builder.core.chroot_manager import ChrootManager
from deb_dev_builder.core.customizer import SystemCustomizer

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("profile", ["etc/xdg", "desktops/xfce/.config"])
def test_xfce_shows_menu_icons(profile):
    settings = ROOT / "configs/custom_files" / profile / "xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"
    images = ElementTree.parse(settings).find("./property[@name='Gtk']/property[@name='MenuImages']")
    assert images is not None
    assert images.get("type") == "bool" and images.get("value") == "true"


def test_admin_actions_extend_xfce_only(tmp_path):
    defaults = tmp_path / "etc/xdg/Thunar/uca.xml"
    defaults.parent.mkdir(parents=True)
    defaults.write_text('<actions><action><name>Open Terminal Here</name>'
                        '<name xml:lang="fr">Terminal</name></action></actions>')
    target = tmp_path / "etc/skel/xfce/.config/Thunar/uca.xml"
    chroot = ChrootManager(tmp_path, mode="real")
    SystemCustomizer(chroot, {"desktop": "lxqt"}).configure_thunar_actions()
    assert not target.exists()
    xfce = SystemCustomizer(chroot, {"desktop": "xfce"})
    xfce.configure_thunar_actions()
    xfce.configure_thunar_actions()
    terminal, folder, text, checksum, iso, deb, copy, link, executable, search, shell = ElementTree.parse(target).findall("action")
    theme = ROOT / "configs/custom_files/icons/Yaru"
    for action in (folder, text, checksum, iso, deb, copy, link, executable, search, shell):
        icon = action.findtext("icon")
        assert icon
        assert any(theme.glob(f"16x16/*/{icon}.png")) or any(theme.glob(f"scalable/*/{icon}.svg"))
    for entry in (copy, link):
        assert entry.find("directories") is not None
        assert entry.find("image-files") is not None
    for entry in (search, shell):
        assert entry.find("directories") is not None
        assert entry.find("text-files") is None
        assert entry.find("other-files") is None
    assert search.findtext("command") == "/usr/bin/catfish --path %f"
    assert shell.findtext("command") == "/usr/libexec/acoros-thunar-file terminal %f"
    for entry in (checksum, iso, deb, executable):
        assert entry.findtext("range") == "1-1"
        assert entry.find("directories") is None
        assert entry.find("other-files") is not None
    assert checksum.findtext("patterns") == "*"
    assert iso.findtext("patterns") == "*.iso;*.ISO"
    assert iso.findtext("command") == "/usr/bin/gnome-disk-image-mounter %f"
    assert deb.findtext("patterns") == "*.deb;*.DEB"
    assert deb.findtext("command") == "/usr/bin/acoros-software-center --install-deb %f"
    assert len(terminal.findall("name")) == 2
    assert len(ElementTree.parse(defaults).findall("action")) == 1
    for action, mode, kind in [(folder, "open", "directories"), (text, "edit", "text-files")]:
        assert action.find(kind) is not None
        assert action.findtext("range") == "1-1"
        assert action.findtext("command") == f"/usr/libexec/acoros-thunar-admin {mode} %f"


@pytest.mark.parametrize("mode,program", [("open", "thunar"), ("edit", "mousepad")])
def test_admin_uri_is_one_literal_argument(mode, program):
    command = runpy.run_path(str(ROOT / "configs/assets/acoros-thunar-admin.py"))["command"]
    assert command(mode, "/etc/Açores #1%?.conf") == [
        f"/usr/bin/{program}", "admin:///etc/A%C3%A7ores%20%231%25%3F.conf",
    ]
    with pytest.raises(ValueError):
        command(mode, "sftp://example.org/file")


def test_sha256_comparison():
    compare = runpy.run_path(str(ROOT / "configs/assets/acoros-thunar-sha256.py"))["compare"]
    assert compare("", "a" * 64) == ""
    assert compare("A" * 64 + "  image.iso", "a" * 64) == "Checksums match."
    assert compare("b" * 64, "a" * 64) == "Checksums do not match."
    assert "64" in compare("incorrect", "a" * 64)


def test_file_actions(tmp_path, monkeypatch):
    import os
    from unittest.mock import Mock

    run = runpy.run_path(str(ROOT / "configs/assets/acoros-thunar-file.py"))["run"]
    path = tmp_path / "Açores #1; echo test.sh"
    path.write_text("test")
    path.chmod(0o640)
    run("executable", path, None)
    assert path.stat().st_mode & 0o777 == 0o740

    link = tmp_path / "My link"
    gtk = Mock()
    dialog = gtk.FileChooserDialog.return_value
    dialog.run.return_value = gtk.ResponseType.ACCEPT
    dialog.get_filename.return_value = str(link)
    run("link", path, gtk)
    assert link.readlink() == path
    with pytest.raises(OSError):
        run("executable", link, None)
    dialog.get_filename.return_value = str(path)
    with pytest.raises(FileExistsError):
        run("link", path, gtk)
    assert path.read_text() == "test"

    launch = Mock()
    monkeypatch.setattr("subprocess.run", launch)
    run("copy", path, None)
    launch.assert_called_once_with(["/usr/bin/xclip", "-selection", "clipboard"],
                                   input=os.fsencode(path), check=True)
    run("terminal", path.parent, None)
    args = launch.call_args.args[0]
    assert "--working-directory=" + str(path.parent) in args
    assert args[-4:] == ["/usr/bin/pkexec", "--keep-cwd", "/bin/bash", "-l"]
