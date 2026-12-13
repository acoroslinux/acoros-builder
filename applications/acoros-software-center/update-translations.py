#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Refresh the AçorOS gettext sources and compile the catalogs shipped in the ISO."""

import argparse
import gettext
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[2]
APP = Path("applications/acoros-software-center")
LOCALE = APP / "acoros_store/locale"
TEMPLATE = LOCALE / "acoros_store.pot"
DESKTOP_FILES = (
    *sorted((ROOT / APP / "share/applications").glob("*.desktop")),
    ROOT / "configs/custom_files/autostart/acoros-welcome.desktop",
)


def command(*args):
    subprocess.run(args, cwd=ROOT, check=True)


def extract():
    python_sources = sorted(path.relative_to(ROOT) for path in (ROOT / APP / "acoros_store").rglob("*.py"))
    python_sources.extend((
        APP / "bin/acoros-apt-remove-plan",
        APP / "bin/acoros-apt-sources",
        Path("configs/custom_files/usr/libexec/acoros-snapshot-recovery"),
    ))
    command(
        "xgettext", "--from-code=UTF-8", "--language=Python", "--keyword=_",
        "--package-name=AçorOS desktop applications", "--output", TEMPLATE, *python_sources,
    )
    command(
        "xgettext", "--join-existing", "--from-code=UTF-8", "--language=Desktop", "--keyword=Name",
        "--keyword=Comment", "--output", TEMPLATE, *(path.relative_to(ROOT) for path in DESKTOP_FILES),
    )


def update_desktop_names(translations):
    localized = re.compile(r"(Name|Comment)\[([^]]+)\]=")
    for path in DESKTOP_FILES:
        lines = []
        for line in path.read_text().splitlines():
            match = localized.match(line)
            if match and match[2] in translations:
                continue
            lines.append(line)
            key, separator, value = line.partition("=")
            if separator and key in {"Name", "Comment"}:
                for language, catalog in translations.items():
                    translation = catalog.gettext(value)
                    if translation != value:
                        escaped = translation.replace("\\", "\\\\").replace("\n", "\\n")
                        lines.append(f"{key}[{language}]={escaped}")
        path.write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compile-only", action="store_true", help="Compile existing PO files without merging updates.")
    args = parser.parse_args()
    if not args.compile_only:
        extract()
    translations = {}
    for po in sorted((ROOT / LOCALE).glob("*/LC_MESSAGES/acoros_store.po")):
        if not args.compile_only:
            command("msgmerge", "--update", "--backup=none", "--no-fuzzy-matching", po, TEMPLATE)
        mo = po.with_suffix(".mo")
        command("msgfmt", "--check", "-o", mo, po)
        with mo.open("rb") as stream:
            translations[po.parent.parent.name] = gettext.GNUTranslations(stream)
    update_desktop_names(translations)


if __name__ == "__main__":
    main()
