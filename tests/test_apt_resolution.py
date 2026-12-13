from pathlib import Path
import subprocess
from unittest.mock import Mock

import pytest


@pytest.fixture
def resolver(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "applications/acoros-software-center"))
    monkeypatch.setattr("builtins._", str, raising=False)
    from acoros_store import apt_resolution
    return apt_resolution


def reply(output, code=0):
    return subprocess.CompletedProcess([], code, output)


def proposal(actions):
    return ("The following actions will resolve these dependencies:\n" + actions +
            "\nAccept this solution? [Y/n/q/?] ")


def test_select_validated_options(resolver, monkeypatch):
    from acoros_store.feature_packages import simulate_install
    from acoros_store import apt_transaction
    authorize = Mock()
    monkeypatch.setattr(apt_transaction, "run_privileged", authorize)
    keep = "Keep the following packages at their current version:\n1)   {} [Not Installed]"
    output = proposal(keep.format("mail-a")) + proposal(keep.format("mail-b"))
    output += proposal("Remove the following packages:\n1)   important [1.0]")
    output += proposal("Install the following packages:\n1)   --option [1.0]")
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs["env"]["LC_ALL"] == "C"
        if cmd[0] == "/usr/bin/aptitude":
            assert "-s" in cmd and set(kwargs["input"].split()) == {"n", "q"}
            return reply(output, 1)
        assert "--simulate" in cmd and "--no-remove" in cmd
        if "mail-a" in cmd and "mail-b" in cmd:
            return reply("E: Unmet dependencies.", 100)
        return reply("Inst " + cmd[-1] + " (1.0 stable [amd64])\nConf " + cmd[-1] + " (1.0 stable [amd64])")

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(resolver.Conflict) as exc:
        simulate_install(["mail-a", "mail-b"])
    first, second = exc.value.plans
    assert first.targets == ("mail-b",) and first.deferred == ("mail-a",)
    assert second.targets == ("mail-a",) and second.deferred == ("mail-b",)
    assert "mail-a" in resolver.describe(first) and "mail-b" in resolver.describe(first)
    assert len(calls) == 5
    authorize.assert_not_called()


@pytest.mark.parametrize("output", ["Remv critical", "Purg critical", "DOWNGRADED", "held packages will be changed"])
def test_unsafe_plans_rejected(resolver, output):
    assert not resolver.changes(reply("Inst app (2.0)\n" + output))


def test_revalidate_before_snapshot(resolver, monkeypatch):
    from acoros_store import apt_transaction
    line = "Inst demo (1.0 stable [amd64])"
    plan = resolver.Plan(("demo",), (), (line,), True)
    events = []
    monkeypatch.setattr(apt_transaction.snapshots, "before_package_change", lambda *args: events.append("snapshot"))
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: events.append(cmd))
    monkeypatch.setattr(resolver, "simulate", lambda *args: reply("Inst demo (2.0 stable [amd64])"))
    with pytest.raises(RuntimeError, match="plan changed"):
        apt_transaction.execute(plan.action, plan.targets)
    assert not events
    monkeypatch.setattr(resolver, "simulate", lambda *args: reply(line))
    apt_transaction.execute(plan.action, plan.targets)
    assert events == ["snapshot", ["/usr/bin/apt-get", "install", "-y", "--no-remove",
                                  "--no-install-recommends", "--", "demo"]]


def test_unrelated_errors_do_not_start_solver(resolver, monkeypatch):
    from acoros_store.feature_packages import simulate_install
    run = Mock(return_value=reply("Could not get lock", 100))
    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(RuntimeError, match="Could not get lock"):
        simulate_install(["example"])
    assert run.call_count == 1


def test_review_and_cancel_in_aurora(tmp_path):
    import importlib.util
    import os
    import sys

    if not importlib.util.find_spec("aurora_ui"):
        pytest.skip("Aurora UI is not installed")
    source = Path(__file__).resolve().parents[1] / "applications/acoros-software-center"
    env = dict(os.environ, HOME=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path),
               QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", PYTHONPATH=str(source))
    subprocess.run([sys.executable, "-c", """
from acoros_store import app, apt_resolution
from PySide6.QtGui import QGuiApplication
from unittest.mock import Mock

ui = app.ui.App(title="Preview", width=1180, height=800)
with ui:
    view = app.StoreView(catalog=app.PreviewCatalog(), preview=True)
app.build_centered(ui, "acoros-software-center")
try:
    view._begin_operation("test")
    QGuiApplication.processEvents()
    plans = [apt_resolution.Plan((n,), (), (f"Inst {n} (1.0)",), False) for n in ("alpha", "beta")]
    apply = Mock()
    view._apply_plan = apply
    view._operation_failed(apt_resolution.Conflict("problem", plans))
    assert view.next_plan.get("visible")
    assert "alpha" in view.operation_prompt_message.get("text")
    view._next_plan()
    assert "beta" in view.operation_prompt_message.get("text")
    view._clear_operation_confirmation()
    assert not view.next_plan.get("visible")
    assert view.pending_operation is None
    apply.assert_not_called()
    view._show_plan()
    view._accept_operation()
    apply.assert_called_once_with(plans[1])
finally:
    ui.dispose()
"""], cwd=tmp_path, env=env, check=True, timeout=20)
