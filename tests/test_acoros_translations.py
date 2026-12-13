import ast
import builtins
import gettext
import importlib
from pathlib import Path
from string import Formatter

import pytest


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "applications/acoros-software-center"
PACKAGE = APP / "acoros_store"
LOCALES = ("en", "pt", "pt_BR", "es", "fr", "de", "it", "ru", "ja", "zh_CN", "ko")
DESKTOP_FILES = (
    *sorted((APP / "share/applications").glob("*.desktop")),
    ROOT / "configs/custom_files/autostart/acoros-welcome.desktop",
)


def _source_strings():
    paths = (
        *PACKAGE.rglob("*.py"),
        APP / "bin/acoros-apt-remove-plan",
        APP / "bin/acoros-apt-sources",
        ROOT / "configs/custom_files/usr/libexec/acoros-snapshot-recovery",
    )
    strings = set()
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_" and node.args):
                continue
            argument = node.args[0]
            assert isinstance(argument, ast.Constant) and isinstance(argument.value, str), path
            strings.add(argument.value)
    for desktop in DESKTOP_FILES:
        strings.update(line.split("=", 1)[1] for line in desktop.read_text().splitlines() if line.startswith(("Name=", "Comment=")))
    return strings


@pytest.mark.parametrize("language", LOCALES)
def test_catalog_covers_application_and_launcher_strings(language):
    catalog = gettext.translation("acoros_store", PACKAGE / "locale", languages=[language])

    def fields(text):
        return sorted(
            (name, spec, conversion) for _, name, spec, conversion in Formatter().parse(text) if name is not None
        )

    for message in _source_strings():
        assert message in catalog._catalog, (language, message)
        translated = catalog.gettext(message)
        assert translated.strip(), (language, message)
        if "{" in message:
            assert fields(translated) == fields(message), (language, message)


@pytest.mark.parametrize(("environment", "expected"), [
    ({"LANG": "pt_PT.UTF-8"}, "pt"),
    ({"LANG": "en_US.UTF-8", "LC_MESSAGES": "pt_BR.UTF-8"}, "pt_BR"),
    ({"LANG": "de_DE.UTF-8", "LANGUAGE": "zz:fr_CA:es"}, "fr"),
    ({"LANG": "zh_CN.UTF-8"}, "zh_CN"),
    ({"LANG": "en_US.UTF-8", "ACOROS_LANG": "ko_KR.UTF-8"}, "ko"),
    ({"LANG": "ja_JP.UTF-8", "LC_ALL": "C.UTF-8"}, "en"),
])
def test_catalog_follows_desktop_message_locale(monkeypatch, environment, expected):
    monkeypatch.syspath_prepend(str(APP))
    monkeypatch.setattr(builtins, "_", getattr(builtins, "_", str), raising=False)
    i18n = importlib.import_module("acoros_store.i18n")
    previous = i18n.get_current_language()
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG", "ACOROS_LANG"):
        monkeypatch.delenv(variable, raising=False)
    for variable, value in environment.items():
        monkeypatch.setenv(variable, value)
    try:
        i18n.setup_gettext()
        assert i18n.get_current_language() == expected
        catalog = gettext.translation(i18n.DOMAIN, PACKAGE / "locale", languages=[expected])
        assert builtins._("AçorOS System Tools") == catalog.gettext("AçorOS System Tools")
    finally:
        i18n.setup_gettext(previous)
