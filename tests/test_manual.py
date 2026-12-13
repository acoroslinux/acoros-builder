"""Keep the maintained reference lists synchronized with the builder."""

import json
from pathlib import Path
import re
import shlex
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def test_documented_desktops_and_artwork():
    profiles = {p.stem for p in (ROOT / "configs/desktops").glob("*.json")
                if json.loads(p.read_text()).get("desktop") == p.stem}
    catalog = (DOCS / "desktop-catalog.md").read_text()
    assert set(re.findall(r"^\| `([a-z0-9-]+)` \|", catalog, re.M)) == profiles
    assert f"{len(profiles)} selectable profiles" in catalog
    images = {p.name for p in (ROOT / "configs/custom_files/backgrounds").iterdir()
              if p.suffix in {".jpg", ".jpeg", ".png", ".webp"} and not p.is_symlink()}
    guide = (DOCS / "wallpaper-collection.md").read_text()
    assert set(re.findall(r"`([^\s/`]+\.(?:png|jpe?g|webp))`", guide)) == images
    assert f"{len(images)} images" in guide


def test_cli_reference():
    help_text = subprocess.check_output([sys.executable, "cli.py", "--help"], cwd=ROOT, text=True)
    reference = (DOCS / "commands.md").read_text()
    options = r"--[a-z][a-z-]+"
    assert set(re.findall(options, help_text)) == set(re.findall(options, reference))


def test_recipe_validation():
    commands = [s for s in (DOCS / "recipes.md").read_text().splitlines()
                if s.startswith("python3 cli.py ")]
    assert commands
    for line in commands:
        args = shlex.split(line)
        assert args[-1] == "--validate"
        subprocess.run([sys.executable, *args[1:]], cwd=ROOT, check=True, capture_output=True)
