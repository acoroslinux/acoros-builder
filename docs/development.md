# Contributing to AçorOS

Use the `main` branch for source changes. The website is published separately.
Run commands below from the repository root. See [Getting started](getting-started.md)
for host requirements before attempting real image builds.

## Project map

| Area | Source |
| --- | --- |
| Command parsing and build coordination | `cli.py`, `deb_dev_builder/core/orchestrator.py` |
| Profile loading and validation | `deb_dev_builder/core/config_loader.py`, `configs/catalog.json` |
| Files applied to the target | `configs/base_customizations.json`, `configs/custom_files/`, `configs/assets/` |
| Desktop policies | `configs/desktops/`, `configs/display-managers/`, `configs/hooks/` |
| Desktop applications | `applications/acoros-software-center/acoros_store/` |
| Atlantic sign-in screens | `applications/acoros-lightdm/`, `configs/assets/atlantic-sddm/` |
| User and builder manuals | `docs/*.md`, `docs/index.rst`, `docs/_themes/atlantic/` |
| Public site | `website/` |

Keep project copy in English. Preserve native translations, upstream notices
and licensing when changing artwork or applications. Keep local credentials,
generated images, caches and temporary build trees out of commits.

## Run focused checks

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt -r docs/requirements.txt
pytest -q tests/test_manual.py
pytest -q tests/test_atlantic_lightdm.py tests/test_lxqt_defaults.py tests/test_thunar_actions.py
pytest -q tests/test_local_deb.py tests/test_apt_resolution.py tests/test_update_checks.py
pytest -q -rs
```

Check skip reasons. Optional runtime integrations can need system packages
outside a Python virtual environment. For example, the Flatpak integration
test needs Flatpak and its introspection bindings. See the [update test
plan](update-architecture.md) for private D-Bus tests. Use disposable VMs for
live login, package installation, disk repair and recovery tests.

## Maintain the manual

1. Edit the Markdown source in `docs/`. Use one top-level heading and
   relative links ending in `.md`. Add new pages to a group in `index.rst`.
2. Document the command, expected result and recovery path. Distinguish a
   configuration check from an observed boot. Keep dated research as
   historical evidence and link to the current instructions.
3. Check option names against `python3 cli.py --help` and profile names against
   `python3 cli.py --list-options`. Run each recipe with `--validate`.
4. Run the manual checks and preview the local result.

```bash
make -C docs check
python3 -m http.server 8000 --bind 127.0.0.1 --directory docs/_build/html
```

Visit `http://127.0.0.1:8000/`, or open `docs/_build/html/index.html`
directly. The Atlantic theme inherits Sphinx's basic theme. The template
defines the home cards, chapter navigation and local table of contents.
CSS and JavaScript live under `docs/_themes/atlantic/static/`. Website
artwork is shared through the Sphinx static path. The generated manual has
no external font or script requirement. Press **/** to focus search and use
the header button to switch reading modes. On a narrow screen, expand
**Browse chapters** to navigate.

Use `make -C docs html` for incremental edits. The `check` target regenerates
the documentation and checks local links, anchors and assets. It does not
contact external sites. Publish the generated files together with the site
using the [release checklist](release-checklist.md).
