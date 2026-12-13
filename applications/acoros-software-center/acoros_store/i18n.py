#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2023-2025 PeppermintOS Team
# (peppermintosteam@proton.me)
# SPDX-License-Identifier: GPL-3.0-or-later

"""
Internationalization for the AçorOS desktop applications.
"""

import gettext
import locale
import logging
import os
from pathlib import Path

# Supported languages
SUPPORTED_LANGUAGES = [
    "en",      # English
    "pt",      # Portuguese
    "pt_BR",   # Portuguese (Brazil)
    "es",      # Spanish
    "fr",      # French
    "de",      # German
    "it",      # Italian
    "ru",      # Russian
    "ja",      # Japanese
    "zh_CN",   # Chinese Simplified
    "ko",      # Korean
]
DOMAIN = "acoros_store"

_current_language = None
_translations = None
_LANGUAGE_BY_NORMALIZED = {language.lower(): language for language in SUPPORTED_LANGUAGES}


def _match_supported_language(value: str) -> str | None:
    """Map a locale value such as ``pt_BR.UTF-8`` to its canonical code."""
    normalized = value.split('.', 1)[0].split('@', 1)[0].replace('-', '_').strip().lower()
    if normalized in {"c", "posix"}:
        return "en"
    if not normalized:
        return None
    exact = _LANGUAGE_BY_NORMALIZED.get(normalized)
    if exact:
        return exact
    language = normalized.split('_', 1)[0]
    return "zh_CN" if normalized == "zh" else _LANGUAGE_BY_NORMALIZED.get(language)


def get_locale_dir() -> Path:
    """Get the locale directory path."""
    return Path(__file__).parent / "locale"


def detect_system_language() -> str:
    """Detect the desktop message language, then fall back to English."""
    for variable in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        for value in os.environ.get(variable, "").split(":"):
            language = _match_supported_language(value)
            if language:
                return language
    for category in (locale.LC_MESSAGES, locale.LC_CTYPE):
        try:
            value = locale.getlocale(category)[0]
        except ValueError:
            continue
        language = _match_supported_language(value or "")
        if language:
            return language
    return "en"


def setup_gettext(language: str | None = None) -> None:
    """
    Initialize gettext translations.
    
    Args:
        language: Language code (e.g., 'pt', 'es', 'en'). 
                 If None, auto-detect from system.
    
    Sets up the global translation function _() for use throughout the app.
    """
    global _current_language, _translations

    requested = language if language is not None else os.environ.get("ACOROS_LANG", "")
    _current_language = _match_supported_language(requested) or detect_system_language()
    try:
        _translations = (
            gettext.NullTranslations() if _current_language == "en" else
            gettext.translation(DOMAIN, get_locale_dir(), languages=[_current_language])
        )
    except (OSError, ValueError, UnicodeError) as error:
        logging.warning("Could not load AçorOS translations for %s: %s", _current_language, error)
        _translations = gettext.NullTranslations()
        _current_language = "en"
    _translations.install()


def get_current_language() -> str:
    """Get the currently active language code."""
    global _current_language
    if _current_language is None:
        _current_language = detect_system_language()
    return _current_language


def set_language(language: str) -> None:
    """
    Change the active language at runtime.
    
    Args:
        language: Language code (must be in SUPPORTED_LANGUAGES).
    """
    if language not in SUPPORTED_LANGUAGES:
        logging.warning(f"Unsupported language: {language}")
        return
    setup_gettext(language)


def get_supported_languages() -> list[str]:
    """Get list of all supported language codes."""
    return SUPPORTED_LANGUAGES.copy()


def get_language_name(lang_code: str) -> str:
    """Get human-readable name for a language code."""
    names = {
        'en': 'English',
        'pt': 'Português (Portugal)',
        'pt_BR': 'Português (Brasil)',
        'es': 'Español',
        'fr': 'Français',
        'de': 'Deutsch',
        'it': 'Italiano',
        'ru': 'Русский',
        'ja': '日本語',
        'zh_CN': '简体中文',
        'ko': '한국어',
    }
    return names.get(lang_code, lang_code)


# Initialize on import
setup_gettext()
