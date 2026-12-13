from pathlib import Path
import shutil
import subprocess
from unittest.mock import Mock

import pytest


@pytest.fixture
def local(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "applications/acoros-software-center"))
    from acoros_store import local_deb
    return local_deb


@pytest.fixture
def archive(tmp_path):
    if not shutil.which("dpkg-deb") or not Path("/usr/bin/apt-get").exists():
        pytest.skip("Debian package tools required")
    folder = tmp_path / "source/DEBIAN"
    folder.mkdir(parents=True)
    (folder / "control").write_text(
        "Package: acoros-local-review-test\nVersion: 1.0\nArchitecture: all\n"
        "Maintainer: Test <test@example.org>\nDescription: Test\n")
    path = tmp_path / "Example #1.deb"
    subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(folder.parent), str(path)], check=True)
    return path


def test_local_review_and_apply(local, archive, monkeypatch):
    review = local.review(archive)
    assert review.plan.targets == ("acoros-local-review-test",)
    assert review.digest in review.describe()
    assert "Flatpak" not in review.describe()
    events = []
    monkeypatch.setattr(local.snapshots, "before_package_change", lambda *args: events.append("snapshot"))
    monkeypatch.setattr(local, "plan_for", lambda path: review.plan)

    def fake_run(cmd, **kwargs):
        assert "--no-remove" in cmd and cmd[-2] == "--"
        assert Path(cmd[-1]) != archive and Path(cmd[-1]).read_bytes() == archive.read_bytes()
        events.append("install")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(RuntimeError, match="plan changed"):
        local.install(archive, review.digest, "resolve:" + "0" * 64)
    assert not events
    local.install(archive, review.digest, review.plan.action)
    assert events == ["snapshot", "install"]


def test_replaced_deb_rejected_before_parsing(local, tmp_path, monkeypatch):
    path = tmp_path / "test.deb"
    path.write_bytes(b"new")
    simulate = Mock()
    monkeypatch.setattr(local, "plan_for", simulate)
    with pytest.raises(RuntimeError, match="package changed"):
        local.install(path, "0" * 64, "resolve:" + "0" * 64)
    simulate.assert_not_called()


def test_refuse_removal_or_repository_substitution(local, monkeypatch):
    for output in ("Remv other\nInst app (1 local-deb [all])", "Inst app (1 stable [all])"):
        monkeypatch.setattr(local.apt_resolution, "simulate", lambda args: subprocess.CompletedProcess([], 0, output))
        with pytest.raises(RuntimeError):
            local.plan_for(Path("/tmp/example.deb"))
