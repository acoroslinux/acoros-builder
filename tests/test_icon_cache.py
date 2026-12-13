import importlib
from pathlib import Path
import subprocess

import pytest


@pytest.fixture
def icon_cache(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root / "applications/acoros-software-center"))
    return importlib.import_module("acoros_store.icon_cache")


def create_theme(root, name):
    theme = root / name
    places = theme / "16x16/places"
    places.mkdir(parents=True)
    (theme / "index.theme").write_text(
        f"[Icon Theme]\nName={name}\nDirectories=16x16/places\n\n"
        "[16x16/places]\nSize=16\nType=Fixed\nContext=Places\n",
        encoding="utf-8",
    )
    (places / "folder.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>', encoding="utf-8")
    return theme


def test_native_tool_creates_and_rebuilds_an_icon_cache(icon_cache, tmp_path):
    utility = icon_cache.cache_utility()
    if utility is None:
        pytest.skip("GTK icon cache utility is unavailable")
    theme = create_theme(tmp_path / "icons", "Example")
    cache = theme / "icon-theme.cache"
    for _ in range(2):
        assert icon_cache.rebuild_icon_caches(utility, (theme.parent,)) == {"updated": 1, "failures": []}
        assert cache.is_file()
        subprocess.run([utility, "--validate", str(theme)], check=True)
        cache.write_bytes(b"stale cache")


def test_rebuild_reports_failures_and_skips_linked_themes(icon_cache, tmp_path, monkeypatch):
    root = tmp_path / "icons"
    failed = create_theme(root, "A Broken Theme")
    valid = create_theme(root, "Working Theme")
    (root / "Linked Theme").symlink_to(create_theme(tmp_path / "outside", "Other"))
    (root / "Unindexed").mkdir()
    attempted = []

    def run(command, **_kwargs):
        attempted.append(Path(command[-1]))
        if attempted[-1] == failed:
            raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(icon_cache.subprocess, "run", run)
    assert icon_cache.rebuild_icon_caches("/usr/bin/gtk-update-icon-cache", (root, root)) == {
        "updated": 1, "failures": [failed.name],
    }
    assert attempted == [failed, valid]
