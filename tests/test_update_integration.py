"""Exercise the image hook with fake package tools and a private autostart directory."""

from configparser import ConfigParser
import json
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "configs/hooks/chroot/05-install-acoros-software-center.sh"


@pytest.mark.parametrize("plan,retire", [
    ("Remv packagekit [1]", True),
    ("Remv packagekit [1]\nRemv desktop-client [1]", False),
    ("Remv packagekit [1]\nInst replacement", False),
    ("error", False),
])
def test_indicator_replacement(tmp_path, plan, retire):
    script = HOOK.read_text().split("# Every XDG session", 1)[1].split("\n", 1)[1]
    script = script.split('rm -f "$package_file"', 1)[0]
    script = script.replace("/etc/xdg/autostart", str(tmp_path)).replace("/usr/bin/", str(tmp_path) + "/")
    old = tmp_path / "org.guido-berhoerster.code.package-update-indicator.desktop"
    old.write_text("[Desktop Entry]\nHidden=false\n")
    prefix = """
set -eu -o pipefail
dpkg-query() { echo installed; }
apt-get() {
    if [[ $1 == -s ]]; then
        [[ $PLAN != error ]] || return 1
        printf '%s\\n' "$PLAN"
    else
        echo "$*" > retired
    fi
}
"""
    subprocess.run(["bash", "-c", prefix + script], cwd=tmp_path, env={"PLAN": plan}, check=True)
    assert (tmp_path / "retired").exists() == retire
    assert old.read_text().splitlines() == ["[Desktop Entry]", "Hidden=true"]
    entry = ConfigParser()
    entry.read(tmp_path / "acoros-updates.desktop")
    assert entry["Desktop Entry"]["Exec"].endswith("/acoros-updates --indicator")
    assert "OnlyShowIn" not in entry["Desktop Entry"]


def test_desktops_share_indicator():
    packages = json.loads((ROOT / "configs/software/update-tools.json").read_text())["packages"]
    assert not {"package-update-indicator", "gnome-packagekit", "packagekit"}.intersection(packages)
    assert not list((ROOT / "configs/custom_files/desktops").glob("*/.config/autostart/acoros-updates.desktop"))
    gnome = json.loads((ROOT / "configs/desktops/gnome.json").read_text())
    assert "gnome-shell-extension-appindicator" in gnome["packages"]
    assert "ubuntu-appindicators@ubuntu.com" in (ROOT / "configs/assets/99_acoros-gnome.gschema.override").read_text()


@pytest.mark.parametrize("custom", [False, True])
def test_first_flatpak_launchers_are_visible_to_running_session(tmp_path, custom):
    system = tmp_path / "var/lib/flatpak/exports/share"
    home = tmp_path / "test home"
    env = {"HOME": str(home), "DISPLAY": ":1"}
    if custom:
        env.update(XDG_DATA_HOME=str(home / "custom data"),
                   XDG_DATA_DIRS=f"{system}/:/opt/share:/usr/share")
    user = Path(env.get("XDG_DATA_HOME", home / ".local/share")) / "flatpak/exports/share"
    hook = HOOK.read_text().split("# Start menu monitors", 1)[1].split("\n", 1)[1]
    hook = hook.split("install -d /etc/cron.d", 1)[0]
    hook = hook.replace("/var/lib/flatpak/exports/share", str(system)).replace("/etc/", f"{tmp_path}/etc/")
    subprocess.run(["bash", "-ec", hook], check=True)
    profile = tmp_path / "etc/profile.d/acoros-flatpak.sh"
    session = tmp_path / "etc/X11/Xsession.d/19acoros-flatpak"
    command = '. "$1"; . "$2"; printf "%s" "$XDG_DATA_DIRS"'
    result = subprocess.run(["sh", "-euc", command, "sh", profile, session],
                            env=env, capture_output=True, text=True, check=True)
    assert result.stdout.split(":") == [
        str(user), str(system) + ("/" if custom else ""),
        "/opt/share" if custom else "/usr/local/share", "/usr/share",
    ]
    for directory in (user, system):
        assert (directory / "applications").is_dir()
