from configparser import ConfigParser
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree

import pytest

from deb_dev_builder.core.customizer import SystemCustomizer

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "configs/custom_files"


@pytest.mark.parametrize("browser", ["firefox-esr", "firefox", None])
def test_lxqt_profile(tmp_path, browser):
    profile = tmp_path / "etc/skel/lxqt"
    shutil.copytree(ASSETS / "desktops/lxqt", profile)
    share = tmp_path / "usr/share"
    apps = share / "applications"
    apps.mkdir(parents=True)
    names = ["pcmanfm-qt", "qterminal"]
    if browser:
        names.insert(1, browser)
    for name in names:
        (apps / f"{name}.desktop").touch()
    index = share / "icons/Yaru-red-dark/index.theme"
    index.parent.mkdir(parents=True)
    shutil.copyfile(ASSETS / "icons/Yaru-red-dark/index.theme", index)
    shutil.copytree(ASSETS / "themes/AcorOS-Dark", share / "themes/AcorOS-Dark")
    xml = tmp_path / "etc/xdg/openbox/rc.xml"
    xml.parent.mkdir(parents=True)
    fonts = "".join(f'<font place="{place}"><name>Sans</name></font>' for place in
                    ("ActiveWindow", "InactiveWindow", "MenuHeader", "MenuItem", "OnScreenDisplay"))
    xml.write_text(f"<openbox_config><theme><name>Default</name>{fonts}</theme></openbox_config>")
    customizer = SystemCustomizer.__new__(SystemCustomizer)
    customizer.config = {"desktop": "lxqt"}
    customizer.target_root = tmp_path
    customizer.configure_qt_defaults()
    customizer.configure_qt_defaults()
    assert "Yaru-dark,breeze-dark,breeze,hicolor" in index.read_text()
    settings = profile / ".config"
    theme = ElementTree.parse(settings / "openbox/rc.xml").find("theme")
    assert theme.findtext("name") == "AcorOS-Dark"
    assert all(font.text == "Cantarell" for font in theme.findall("font/name"))
    panel = ConfigParser()
    panel.read_string("[General]\n" + (settings / "lxqt/panel.conf").read_text())
    assert panel.getboolean("mainmenu", "ownIcon")
    assert panel["mainmenu"]["icon"] == "/usr/share/pixmaps/acoros.png"
    assert {"tray", "statusnotifier"} <= set(panel["panel1"]["plugins"].split(","))
    launch = panel["quicklaunch"]
    assert launch.getint(r"apps\size") == len(names)
    for i, name in enumerate(names, 1):
        assert launch[rf"apps\{i}\desktop"] == f"/usr/share/applications/{name}.desktop"


@pytest.mark.parametrize("desktop,vendor", [("lxqt", "debian-maui"), ("kde", "breeze")])
def test_atlantic_sddm_matches_distribution_qt_version(tmp_path, desktop, vendor):
    source = tmp_path / "usr/share/sddm/themes" / vendor
    source.mkdir(parents=True)
    (source / "metadata.desktop").write_text("[SddmGreeterTheme]\nName=Maui\nTheme-Id=maui\nQtVersion=6\n")
    (source / "Main.qml").touch()
    (source / "theme.conf").write_text("[General]\nbackground=default.png\n")
    import json
    profile = json.loads((ROOT / f"configs/desktops/{desktop}.json").read_text())
    for item in profile["custom_files"]:
        shutil.copytree(ROOT / item["source"], tmp_path / item["destination"])
    hook = (ROOT / "configs/hooks/chroot/19-configure-acoros-sddm.sh").read_text()
    hook = hook.replace("/usr/share/sddm", str(tmp_path / "usr/share/sddm"))
    hook = hook.replace("/etc/sddm", str(tmp_path / "etc/sddm"))
    hook = "getent() { echo sddm:x:1:1::/nonexistent:/bin/false; }\n" + hook
    subprocess.run(["bash", "-c", hook], env={"BUILD_DESKTOP": desktop}, check=True)
    theme = source.parent / "acoros"
    assert "MainScript=Atlantic.qml" in (theme / "metadata.desktop").read_text()
    assert (theme / "Atlantic.qml").is_file()
    assert (theme / "ActionButton.qml").is_file()
    assert "QtVersion=6" in (theme / "metadata.desktop").read_text()
    assert "background=/usr/share/backgrounds/atlantic/acoros-yaru-dark-default.png" in (theme / "theme.conf").read_text()
    assert "Current=acoros" in (tmp_path / "etc/sddm.conf.d/90-acoros-theme.conf").read_text()


def test_lxqt_live_installer_trust(tmp_path):
    from deb_dev_builder.core.chroot_manager import ChrootManager

    root = tmp_path / "root"
    customizer = SystemCustomizer(ChrootManager(root, mode="real"), {"with_calamares": True})
    customizer.configure_calamares()
    helper = (root / "usr/local/bin/add-installer-desktop-icon.sh").read_text()
    (tmp_path / "cmdline").write_text("boot=live")
    helper = helper.replace("/proc/cmdline", str(tmp_path / "cmdline")).replace("/usr/bin/calamares", "/bin/true")
    desktop = tmp_path / "Live Desktop"
    desktop.mkdir()
    other = desktop / "other.desktop"
    other.write_text("untouched")
    commands = tmp_path / "commands"
    commands.mkdir()
    for name, body in {"xdg-user-dir": 'echo "$HOME/Live Desktop"', "gio": 'echo "$@" >> "$HOME/calls"'}.items():
        tool = commands / name
        tool.write_text("#!/bin/sh\n" + body + "\n")
        tool.chmod(0o755)
    env = {"HOME": str(tmp_path), "XDG_CURRENT_DESKTOP": "LXQt", "PATH": f"{commands}:/usr/bin:/bin"}
    subprocess.run(["sh", "-c", helper], env=env, check=True)
    icon = desktop / "install-acoros.desktop"
    assert icon.stat().st_mode & 0o100
    calls = (tmp_path / "calls").read_text()
    assert f"set --type=string {icon} metadata::trust true" in calls
    assert "other.desktop" not in calls
    assert other.read_text() == "untouched"


def test_lxqt_optional_applications_available_after_build(tmp_path):
    import json
    from deb_dev_builder.core.apt_manager import APTManager
    from deb_dev_builder.core.chroot_manager import ChrootManager

    profile = json.loads((ROOT / "configs/desktops/lxqt.json").read_text())
    manager = APTManager(ChrootManager(tmp_path, mode="real"), profile)
    pins = tmp_path / "etc/apt/preferences.d/99deb-dev-builder-excludes"
    optional = {"qmmp", "audacious", "clementine", "smplayer", "mpv", "mplayer",
                "hexchat", "irssi", "weechat"}

    def excluded():
        return {line.split()[1] for line in pins.read_text().splitlines() if line.startswith("Package:")}

    manager.install_packages([])
    assert optional <= excluded()
    assert "vlc" not in excluded()
    manager.remove_package_inputs()
    assert not optional.intersection(excluded())
    assert excluded() == set(profile["exclude_packages"])
