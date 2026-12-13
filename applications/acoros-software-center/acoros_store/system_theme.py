# SPDX-FileCopyrightText: 2026 Manuel Rosa
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read desktop appearance preferences and synchronize Aurora's palette."""

from __future__ import annotations

import configparser
from functools import lru_cache
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPalette


@dataclass(frozen=True)
class Appearance:
    mode: str
    accent: str
    colors: dict[str, str]
    high_contrast: bool = False


def _config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


def _run_setting(*arguments: str) -> str:
    try:
        result = subprocess.run(arguments, check=False, capture_output=True, text=True, timeout=1.5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return result.stdout.strip().strip("'").strip('"') if result.returncode == 0 else ""


def _xsettings_preferences() -> tuple[str, str]:
    """Read XSettings from common desktop daemons and standalone WMs."""
    theme = ""
    prefer_dark = ""
    xfconf_file = _config_home() / "xfce4/xfconf/xfce-perchannel-xml/xsettings.xml"
    try:
        root = ET.parse(xfconf_file).getroot()
        for prop in root.iter("property"):
            name = prop.get("name", "")
            if name == "ThemeName":
                theme = prop.get("value", "")
            elif name == "PreferDarkTheme":
                prefer_dark = prop.get("value", "")
    except (OSError, ET.ParseError):
        pass

    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold()
    if "lxde" in desktop and not theme:
        settings = configparser.ConfigParser(interpolation=None)
        for path in (
            _config_home() / "lxsession/LXDE/desktop.conf",
            Path("/etc/xdg/lxsession/LXDE/desktop.conf"),
        ):
            try:
                settings.read(path, encoding="utf-8")
            except OSError:
                continue
            theme = settings.get("GTK", "sNet/ThemeName", fallback="")
            if theme:
                break

    if "xfce" in desktop and (not theme or not prefer_dark):
        theme = theme or _run_setting("xfconf-query", "-c", "xsettings", "-p", "/Net/ThemeName")
        prefer_dark = prefer_dark or _run_setting("xfconf-query", "-c", "xsettings", "-p", "/Gtk/PreferDarkTheme")

    for path in (Path.home() / ".xsettingsd", _config_home() / "xsettingsd/xsettingsd.conf"):
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if not theme:
            match = re.search(r'^\s*Net/ThemeName\s+(?:"([^"]+)"|\'([^\']+)\'|(\S+))', content, re.MULTILINE)
            if match:
                theme = next(value for value in match.groups() if value)
        if not prefer_dark:
            match = re.search(r"^\s*Gtk/PreferDarkTheme\s+(\S+)", content, re.MULTILINE)
            if match:
                prefer_dark = match.group(1)
    scheme = "prefer-dark" if prefer_dark.casefold() in {"true", "1", "yes"} else ""
    return theme, scheme


@lru_cache(maxsize=1)
def _available_gsettings_schemas() -> frozenset[str]:
    output = _run_setting("gsettings", "list-schemas")
    return frozenset(output.splitlines())


def _gsettings_preferences() -> tuple[str, str]:
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold()
    preferred = []
    if "mate" in desktop:
        preferred.append(("org.mate.interface", "gtk-theme", "gtk-color-scheme"))
    if "cinnamon" in desktop:
        preferred.append(("org.cinnamon.desktop.interface", "gtk-theme", "color-scheme"))
    if any(name in desktop for name in ("gnome", "budgie", "unity", "pantheon")):
        preferred.append(("org.gnome.desktop.interface", "gtk-theme", "color-scheme"))
    candidates = (
        ("org.gnome.desktop.interface", "gtk-theme", "color-scheme"),
        ("org.cinnamon.desktop.interface", "gtk-theme", "color-scheme"),
        ("org.mate.interface", "gtk-theme", "gtk-color-scheme"),
    )
    if preferred:
        schemas = preferred
    elif any(name in desktop for name in ("xfce", "lxde", "lxqt", "kde", "plasma")):
        schemas = []
    else:
        schemas = [candidate for candidate in candidates if candidate[0] in _available_gsettings_schemas()]
    for schema, theme_key, scheme_key in schemas:
        theme = _run_setting("gsettings", "get", schema, theme_key)
        scheme = _run_setting("gsettings", "get", schema, scheme_key)
        if theme or scheme:
            normalized = scheme.casefold()
            if normalized not in {"prefer-dark", "prefer-light", "dark", "light"}:
                scheme = ""
            return theme, scheme
    return "", ""


def _gtk_preferences() -> tuple[str, str]:
    gtk_override = os.environ.get("GTK_THEME", "")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold()
    settings_managed_desktop = any(
        name in desktop for name in ("gnome", "budgie", "unity", "pantheon", "cinnamon", "mate")
    )
    theme, _, variant = gtk_override.partition(":")
    scheme = "prefer-dark" if "dark" in variant.casefold() else "prefer-light" if "light" in variant.casefold() else ""
    xsettings_theme, xsettings_scheme = _xsettings_preferences()
    gsettings_theme, gsettings_scheme = _gsettings_preferences()
    if not theme:
        theme = xsettings_theme or (gsettings_theme if settings_managed_desktop else "")
    if not scheme and not gtk_override:
        scheme = xsettings_scheme or (gsettings_scheme if settings_managed_desktop else "")

    settings_paths = (
        _config_home() / "gtk-3.0/settings.ini",
        _config_home() / "gtk-4.0/settings.ini",
    )
    for path in settings_paths:
        settings = configparser.ConfigParser(interpolation=None)
        try:
            settings.read(path, encoding="utf-8")
        except OSError:
            continue
        if not theme:
            theme = settings.get("Settings", "gtk-theme-name", fallback="")
        if not scheme:
            if settings.getboolean("Settings", "gtk-application-prefer-dark-theme", fallback=False):
                scheme = "prefer-dark"
        if theme and scheme:
            break

    if not theme:
        try:
            gtkrc = (_config_home() / "gtk-2.0/gtkrc").read_text(encoding="utf-8", errors="replace")
        except OSError:
            gtkrc = ""
        match = re.search(r'^\s*gtk-theme-name\s*=\s*["\']?([^"\'\s]+)', gtkrc, re.MULTILINE)
        if match:
            theme = match.group(1)
    if not theme:
        theme = gsettings_theme
    if not scheme and not xsettings_theme and not gtk_override:
        scheme = gsettings_scheme
    return theme, scheme


def _gtk_colors(theme: str, mode: str) -> dict[str, str]:
    if not theme:
        return {}
    roots = [
        Path("/usr/share/themes"),
        Path.home() / ".themes",
        Path.home() / ".local/share/themes",
        _config_home() / "themes",
    ]
    files = []
    for root in roots:
        directory = root / theme
        variants = ("gtk-dark.css", "gtk-contained-dark.css") if mode == "dark" else ("gtk.css", "gtk-contained.css")
        relatives = ["gtk-4.0/gtk.css", "gtk-3.0/gtk.css"]
        relatives.extend(f"gtk-4.0/{name}" for name in variants if name == "gtk-dark.css" or name == "gtk.css")
        relatives.extend(f"gtk-3.0/{name}" for name in variants)
        for relative in relatives:
            path = directory / relative
            if path.is_file():
                files.append(path)
    definitions: dict[str, str] = {}
    pattern = re.compile(r"@define-color\s+([\w-]+)\s+([^;]+);", re.IGNORECASE)
    for path in files:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name, value in pattern.findall(content):
            definitions[name.lower()] = value.strip()

    def resolve(*names: str) -> str:
        for name in names:
            value = definitions.get(name)
            if not value:
                continue
            alias = re.fullmatch(r"@([\w-]+)", value)
            if alias:
                value = definitions.get(alias.group(1).lower(), "")
            match = re.fullmatch(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})", value)
            if match:
                return "#" + match.group(1)[:6]
            rgb = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*[\d.]+)?\s*\)", value)
            if rgb:
                return "#" + "".join(f"{min(255, int(channel)):02x}" for channel in rgb.groups())
        return ""

    values = {
        "bg": resolve("window_bg_color", "theme_bg_color"),
        "surface": resolve("window_bg_color", "theme_bg_color"),
        "raised": resolve("headerbar_bg_color", "theme_unfocused_bg_color"),
        "field": resolve("view_bg_color", "theme_base_color"),
        "border": resolve("borders", "borders_color", "theme_unfocused_borders"),
        "text": resolve("window_fg_color", "theme_fg_color"),
        "muted": resolve("insensitive_fg_color", "secondary_sidebar_fg_color"),
        "accent": resolve("accent_bg_color", "accent_color", "theme_selected_bg_color", "selected_bg_color"),
    }
    return {key: value for key, value in values.items() if value}


def _kde_colors() -> tuple[str, dict[str, str]]:
    path = _config_home() / "kdeglobals"
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(path, encoding="utf-8")
    except OSError:
        return "", {}
    scheme_name = parser.get("General", "ColorScheme", fallback="")
    colors = {}
    if scheme_name:
        for root in (Path.home() / ".local/share/color-schemes", Path("/usr/share/color-schemes")):
            candidate = root / f"{scheme_name}.colors"
            if candidate.is_file():
                try:
                    colors_parser = configparser.ConfigParser(interpolation=None)
                    colors_parser.read(candidate, encoding="utf-8")
                    parser = colors_parser
                except OSError:
                    pass
                break

    def color(section: str, key: str) -> str:
        value = parser.get(section, key, fallback="")
        match = re.fullmatch(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*", value)
        if not match:
            return ""
        return "#" + "".join(f"{min(255, int(channel)):02x}" for channel in match.groups())

    mapped = {
        "bg": color("Colors:Window", "BackgroundNormal"),
        "surface": color("Colors:View", "BackgroundNormal"),
        "raised": color("Colors:Button", "BackgroundNormal"),
        "field": color("Colors:View", "BackgroundNormal"),
        "border": color("Colors:Window", "ForegroundInactive"),
        "text": color("Colors:Window", "ForegroundNormal"),
        "muted": color("Colors:Window", "ForegroundInactive"),
    }
    return color("Colors:Selection", "BackgroundNormal"), {key: value for key, value in mapped.items() if value}


def _qt_colors() -> tuple[str, str, dict[str, str]]:
    application = QGuiApplication.instance()
    if application is None:
        return "", "", {}
    native = application.palette()

    def value(role):
        return native.color(role).name()

    hints = application.styleHints()
    scheme = hints.colorScheme().name.lower()
    accent_role = getattr(QPalette.ColorRole, "Accent", QPalette.ColorRole.Highlight)
    colors = {
        "bg": value(QPalette.ColorRole.Window),
        "surface": value(QPalette.ColorRole.Button),
        "raised": value(QPalette.ColorRole.AlternateBase),
        "field": value(QPalette.ColorRole.Base),
        "border": value(QPalette.ColorRole.Mid),
        "text": value(QPalette.ColorRole.WindowText),
        "muted": value(QPalette.ColorRole.PlaceholderText),
    }
    return scheme, value(accent_role), colors


def _luminance(color: str) -> float:
    value = QColor(color)
    channels = [value.redF(), value.greenF(), value.blueF()]
    linear = [channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4 for channel in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(first: str, second: str) -> float:
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


def _blend(first: str, second: str, amount: float) -> str:
    base, tint = QColor(first), QColor(second)
    return QColor.fromRgbF(
        *(a * (1 - amount) + b * amount for a, b in zip(base.getRgbF()[:3], tint.getRgbF()[:3]))
    ).name()


def _refine_palette(mode: str, colors: dict[str, str]) -> dict[str, str]:
    result = dict(colors)
    background = result.get("bg", "#10131b" if mode == "dark" else "#f2f4f9")
    foreground = result.get("text", "#f0f1fa" if mode == "dark" else "#202438")
    tint = "#ffffff" if mode == "dark" else "#000000"
    if mode == "dark" and _luminance(background) > 0.035:
        background = _blend(background, "#000000", 0.24)
        result["bg"] = background
    surface = result.get("surface", background)
    raised = result.get("raised", surface)
    field = result.get("field", background)
    border = result.get("border", background)
    if _contrast(background, surface) < 1.16 or (
        mode == "dark" and _luminance(surface) <= _luminance(background)
    ):
        result["surface"] = _blend(background, tint, 0.09)
    surface = result.get("surface", surface)
    if _contrast(surface, raised) < 1.10:
        result["raised"] = _blend(surface, tint, 0.08)
    if _contrast(background, field) < 1.10 or (
        (mode == "dark" and _luminance(field) >= _luminance(background))
        or (mode != "dark" and _luminance(field) <= _luminance(background))
    ):
        result["field"] = _blend(background, "#000000" if mode == "dark" else "#ffffff", 0.12)
    if _contrast(background, border) < 1.24:
        result["border"] = _blend(background, tint, 0.12)
    if "muted" not in result or min(_contrast(result["muted"], panel) for panel in (background, surface)) < 4.5:
        muted = _blend(foreground, background, 0.28)
        result["muted"] = muted if _contrast(muted, surface) >= 4.5 else foreground
    return result


def _adwaita_colors(mode: str) -> dict[str, str]:
    if mode == "dark":
        return {
            "bg": "#242424",
            "surface": "#303030",
            "raised": "#383838",
            "field": "#1e1e1e",
            "border": "#454545",
            "text": "#ffffff",
            "muted": "#c0bfbc",
        }
    return {
        "bg": "#f6f5f4",
        "surface": "#ffffff",
        "raised": "#ebebeb",
        "field": "#ffffff",
        "border": "#deddda",
        "text": "#2e3436",
        "muted": "#5e5c64",
    }


def detect_appearance(qt_preferences: tuple[str, str, dict[str, str]] | None = None) -> Appearance:
    gtk_theme, gtk_scheme = _gtk_preferences()
    kde_accent, kde = _kde_colors()
    qt_mode, qt_accent, qt = _qt_colors() if qt_preferences is None else qt_preferences
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").casefold()
    use_kde = "kde" in desktop or "plasma" in desktop
    use_qt = use_kde or any(name in desktop for name in ("lxqt", "deepin", "ukui")) or bool(
        os.environ.get("QT_QPA_PLATFORMTHEME") or os.environ.get("QT_STYLE_OVERRIDE")
    )

    if use_kde and kde:
        background = kde.get("bg", "#ffffff")
        mode = "dark" if _luminance(background) < 0.35 else "light"
    elif use_qt and qt_mode in {"dark", "light"}:
        mode = qt_mode
    elif use_qt and qt:
        mode = "dark" if _luminance(qt.get("bg", "#ffffff")) < 0.35 else "light"
    elif gtk_scheme in {"prefer-dark", "dark"}:
        mode = "dark"
    elif gtk_scheme in {"prefer-light", "light"}:
        mode = "light"
    elif "highcontrastinverse" in gtk_theme.casefold().replace("-", "").replace("_", ""):
        mode = "dark"
    elif gtk_theme:
        mode = "dark" if "dark" in gtk_theme.casefold() else "light"
    elif "dark" in qt_mode:
        mode = "dark"
    elif "light" in qt_mode:
        mode = "light"
    else:
        mode = "dark" if "dark" in os.environ.get("QT_QPA_PLATFORMTHEME", "").casefold() else "light"

    gtk = _gtk_colors(gtk_theme, mode)
    if use_kde and kde:
        system_colors = kde
    elif use_qt and qt:
        system_colors = qt
    else:
        system_colors = gtk or qt or kde
    if not gtk and gtk_theme.casefold().startswith("adwaita"):
        system_colors = _adwaita_colors(mode)
    if use_kde and kde:
        accent = kde_accent
    elif use_qt and qt:
        accent = qt_accent
    elif gtk:
        accent = gtk.pop("accent", "")
    elif kde:
        accent = kde_accent
    else:
        accent = qt_accent
    if not accent:
        accent = "#d83d59"
    background = system_colors.get("surface", system_colors.get("bg", "#ffffff" if mode == "light" else "#10131b"))
    if _contrast(accent, background) < 1.8:
        accent = "#d83d59"
    high_contrast = "highcontrast" in gtk_theme.casefold().replace("-", "").replace("_", "")
    return Appearance(
        mode=mode,
        accent=accent,
        colors={} if high_contrast else _refine_palette(mode, system_colors),
        high_contrast=high_contrast,
    )


class SystemThemeAdapter:
    """Apply desktop colors while the store is open and follow live changes."""

    def __init__(self, app):
        self.app = app
        self._appearance: Appearance | None = None
        self._refreshing = False
        self.timer = QTimer(app.qt_app)
        self.timer.setInterval(5000)
        self.timer.timeout.connect(self.refresh)

    def refresh(self):
        if self._refreshing:
            return
        qt_preferences = _qt_colors()
        self._refreshing = True
        self.app.run_task(
            lambda: detect_appearance(qt_preferences),
            on_success=self._apply,
            on_error=self._refresh_failed,
        )

    def _refresh_failed(self, _error):
        self._refreshing = False

    def _apply(self, appearance):
        self._refreshing = False
        if appearance == self._appearance:
            return
        self._appearance = appearance
        self.app.set(
            theme=appearance.mode,
            accent=appearance.accent,
            colors=appearance.colors,
            high_contrast=appearance.high_contrast,
        )

    def start(self):
        self.refresh()
        self.timer.start()
