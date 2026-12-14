"""Check Aurora progress and confirmation controls without changing packages."""

import importlib.util
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.skipif(not importlib.util.find_spec("aurora_ui"), reason="requires Aurora UI")
def test_operation_feedback(tmp_path):
    source = Path(__file__).resolve().parents[1] / "applications/acoros-software-center"
    env = dict(os.environ, HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path),
               QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", PYTHONPATH=str(source))
    subprocess.run([sys.executable, "-c", """
from acoros_store import app
from unittest.mock import Mock
from PySide6.QtGui import QGuiApplication

ui = app.ui.App(title="Preview", width=1180, height=800)
with ui:
    view = app.StoreView(catalog=app.PreviewCatalog(), preview=True)
app.build_centered(ui, "acoros-software-center")
try:
    view.reload = Mock()
    view._begin_operation("test")
    QGuiApplication.processEvents()
    view._queue_operation_output(0, "Hit:1 repository")
    view._updates_checked(2)
    assert view.operation_window.get("opened")
    assert view.operation_output.get("text").splitlines() == ["Hit:1 repository", view._update_summary(2)]
    view._apply_upgrade = Mock()
    view._review_upgrade(("old-codec:amd64",))
    assert "old-codec:amd64" in view.operation_prompt_message.get("text")
    view._clear_operation_confirmation()
    view._apply_upgrade.assert_not_called()
    view._review_upgrade(("old-codec:amd64",))
    view._accept_operation()
    view._apply_upgrade.assert_called_once_with(("old-codec:amd64",))
    for finish in (
        lambda: view._operation_finished(("install", "demo", "apt", 0)),
        lambda: view._operation_finished(("update", "demo", "flatpak", 0)),
        lambda: view._catalog_selection_installed(1, ({("demo", "apt")}, None)),
        lambda: view._catalog_selection_removed(1, ({("demo", "apt")}, None)),
        lambda: view._system_update_finished(0),
    ):
        view._begin_operation("test")
        view._queue_operation_output(0, "last line")
        finish()
        assert ui.get("notice_kind") == "success"
        assert view.operation_output.get("text").splitlines() == ["last line", ui.get("notice")]
    view._catalog_selection_installed(2, ({("demo", "apt")}, RuntimeError("partial failure")))
    assert ui.get("notice_kind") == "error"
finally:
    ui.dispose()
"""], cwd=tmp_path, env=env, check=True, timeout=20)
