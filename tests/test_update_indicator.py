from pathlib import Path
import subprocess
import sys
import os

import pytest


def test_qt_menu_and_badges(tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    root = Path(__file__).resolve().parents[1]
    environment = dict(os.environ, XDG_STATE_HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path), QT_QPA_PLATFORM="offscreen",
                       XDG_CURRENT_DESKTOP="XFCE", DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent/acoros-test",
                       PYTHONPATH=str(root / "applications/acoros-software-center"))
    subprocess.run([sys.executable, "-c", """
from acoros_store.update_indicator import Indicator, QApplication, QIcon
from acoros_store.i18n import setup_gettext
from acoros_store.core.update_history import record
from acoros_store.core.updates import UpdateResult
from acoros_store.core import Package
from unittest.mock import patch, Mock
import time
from acoros_store.core import update_history
from acoros_store import automatic, update_indicator
automatic.last_attempt = Mock(return_value={})
stamp = int(time.time())
update_history.apt_refresh_time = lambda: stamp
send = Mock()
update_indicator.DesktopNotifications.send = send
setup_gettext('pt')
app = QApplication([])
record((UpdateResult('apt', (Package(name='demo'),)),))
logo = QIcon('configs/custom_files/usr/share/pixmaps/acoros.png')
with patch('acoros_store.update_indicator.QIcon', side_effect=lambda src: logo if isinstance(src, str) else QIcon(src)):
    indicator = Indicator()
assert not indicator.pending.isNull()
assert '1' in indicator.status.text()
assert '1' in send.call_args.args[1]
indicator.poll()
assert send.call_count == 1
record((UpdateResult('apt', error='offline'),))
indicator.poll()
assert len(indicator.log.actions()) == 2
assert '?' in indicator.sources.text()
assert send.call_count == 1
automatic.last_attempt.return_value = {"time": stamp, "status": "running"}
record((UpdateResult('apt'),))
indicator.poll()
assert send.call_count == 1
automatic.last_attempt.return_value = {"time": stamp, "status": "completed"}
with patch.object(indicator, "check") as check:
    indicator.poll()
    check.assert_called_once()
indicator.poll()
assert send.call_count == 2
assert send.call_args.args[1] == _("System is up to date.")
indicator.poll()
assert send.call_count == 2
import json
settings = update_history.settings_path()
settings.parent.mkdir(parents=True, exist_ok=True)
automatic.last_attempt.return_value = {}
with patch.object(indicator, "check") as check, patch.object(update_indicator, "history", return_value=[]):
    settings.write_text(json.dumps({"version": 1, "values": {update_history.INTERVAL_KEY: 0}}))
    indicator.poll()
    check.assert_not_called()
    assert indicator.check_action.isEnabled()
    settings.write_text(json.dumps({"version": 1, "values": {update_history.INTERVAL_KEY: 60}}))
    indicator.poll()
    check.assert_called_once()
    check.assert_called_once_with(scheduled=True)
indicator.tray.hide()
import os
os.environ["XDG_CURRENT_DESKTOP"] = "KDE"
send.reset_mock()
record((UpdateResult('apt', (Package(name='plasma-demo'),)),))
with patch.object(time, "monotonic", return_value=100) as clock:
    plasma = Indicator()
    plasma.tray = Mock()
    assert "1" in plasma.status.text()
    send.assert_not_called()
    clock.return_value = 110
    plasma.poll()
    assert send.call_count == 1
    send.call_args.args[2]()
    plasma.tray.showMessage.assert_not_called()
    plasma.poll()
    assert send.call_count == 1
    clock.return_value = 120
    plasma.poll()
    assert send.call_count == 2
    assert "1" in send.call_args.args[1]
    plasma.poll()
    assert send.call_count == 2
    record((UpdateResult('apt'),))
    plasma.poll()
    assert send.call_count == 3
    assert send.call_args.args[1] == _("System is up to date.")
"""], cwd=root, env=environment, timeout=15, check=True)
