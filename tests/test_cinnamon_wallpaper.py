from pathlib import Path
from xml.etree import ElementTree

from deb_dev_builder.core.chroot_manager import ChrootManager
from deb_dev_builder.core.customizer import SystemCustomizer


def test_cinnamon_registers_wallpaper_files_without_default_alias(tmp_path):
    backgrounds = tmp_path / "usr/share/backgrounds/atlantic"
    backgrounds.mkdir(parents=True)
    (backgrounds / "atlantic-coast.jpg").touch()
    (backgrounds / "credits.txt").touch()

    customizer = SystemCustomizer(ChrootManager(tmp_path, mode="real"), {"desktop": "cinnamon"})
    collection = tmp_path / "usr/share/gnome-background-properties/atlantic.xml"
    collection.parent.mkdir(parents=True)
    vendor_catalog = collection.with_name("gnome-adwaita.xml")
    vendor_catalog.touch()
    customizer.configure_artwork()
    original = collection.read_bytes()
    customizer.configure_artwork()

    assert collection.read_bytes() == original
    assert not vendor_catalog.exists()
    wallpapers = ElementTree.fromstring(original).findall("wallpaper")
    filenames = [Path(wallpaper.findtext("filename")) for wallpaper in wallpapers]
    assert filenames == [
        Path("/usr/share/backgrounds/atlantic/acoros-yaru-dark-default.png"),
        Path("/usr/share/backgrounds/atlantic/atlantic-coast.jpg"),
    ]
    assert all(wallpaper.findtext("options") == "zoom" for wallpaper in wallpapers)
