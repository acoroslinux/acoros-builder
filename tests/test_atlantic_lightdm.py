from pathlib import Path
import runpy
from unittest.mock import Mock

import pytest

from deb_dev_builder.core.orchestrator import BuildOrchestrator

ROOT = Path(__file__).resolve().parents[1]
Atlantic = runpy.run_path(str(ROOT / "applications/acoros-lightdm/greeter.py"))["Atlantic"]


@pytest.mark.parametrize("distro,desktop", [
    ("debian-13", "xfce"), ("devuan-6", "mate"), ("devuan-5", "lxde"),
    ("debian-12", "cinnamon"), ("debian-sid", "budgie"), ("debian-13", "kde"),
    ("devuan-6", "lxqt"), ("debian-13", "gnome"),
])
def test_greeter_profile(distro, desktop):
    config = BuildOrchestrator(distro=distro, desktop=desktop, variant="live", mode="mock").config
    files = {f["destination"]: f for f in config["custom_files"]}
    enabled = config["display_manager"] == "lightdm"
    assert ("gir1.2-lightdm-1" in config["software"]) == enabled
    assert ("usr/libexec/acoros-atlantic" in files) == enabled
    if enabled:
        assert {"python3-gi-cairo", "lightdm-gtk-greeter", "gir1.2-gtk-3.0"} <= set(config["software"])
        assert files["usr/libexec/acoros-atlantic"]["permissions"] == "0755"
        assert "usr/share/xgreeters/acoros-atlantic.desktop" in files
        assert "etc/lightdm/lightdm.conf.d/90-acoros-atlantic.conf" in files


@pytest.fixture
def ui():
    view = Atlantic.__new__(Atlantic)
    view.phase = "ready"
    for name in ("api", "greeter", "login", "password", "username", "session", "status"):
        setattr(view, name, Mock())
    view.username.get_text.return_value = "demo"
    view.session.get_active_id.return_value = "xfce"
    return view


def test_prompt_and_retry(ui):
    ui.password.get_text.return_value = "example"
    ui.submit()
    ui.submit()
    ui.greeter.authenticate.assert_called_once_with("demo")
    ui.greeter.respond.assert_not_called()
    ui.prompt(ui.greeter, "Password", ui.api.PromptType.SECRET)
    ui.greeter.respond.assert_called_once_with("example")
    ui.password.set_text.assert_called_with("")
    ui.greeter.get_is_authenticated.return_value = False
    ui.complete(ui.greeter)
    assert ui.phase == "ready"
    ui.greeter.start_session_sync.assert_not_called()
    ui.submit()
    ui.greeter.get_is_authenticated.return_value = True
    ui.complete(ui.greeter)
    ui.complete(ui.greeter)
    ui.greeter.start_session_sync.assert_called_once_with("xfce")


def test_visible_challenge_and_cancellation(ui):
    ui.submit()
    ui.prompt(ui.greeter, "Challenge", ui.api.PromptType.QUESTION)
    ui.greeter.respond.assert_not_called()
    ui.password.set_text.assert_called_with("")
    ui.password.set_visibility.assert_called_with(True)
    ui.phase = "cancel"
    ui.complete(ui.greeter)
    ui.password.set_visibility.assert_called_with(False)
    ui.greeter.start_session_sync.assert_not_called()


def test_session_failure_and_autologin(ui):
    ui.greeter.get_autologin_session_hint.return_value = "mate"
    ui.autologin(ui.greeter)
    ui.session.set_active_id.assert_called_once_with("mate")
    ui.greeter.authenticate_autologin.assert_called_once()
    ui.greeter.get_is_authenticated.return_value = True
    ui.greeter.start_session_sync.return_value = False
    ui.complete(ui.greeter)
    assert ui.phase == "ready"
    ui.login.set_sensitive.assert_called_with(True)
