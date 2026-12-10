"""Internationalization (i18n) for py-esol (English / German).

English strings in source code act as translation keys: ``tr("Cancel")``
returns the English string untouched in English mode and looks up the German
translation in ``locale/de.json`` in German mode. If an entry is missing, the
English source string is returned as a safe fallback.

Strings with format placeholders must be translated first and formatted
afterwards::

    tr("{n} file(s) validated").format(n=count)

Active language precedence (first match wins):

1. ``--lang en|de`` on the command line (CLI tools)
2. Environment variable ``PYESOL_LANG`` (``en`` / ``de``)
3. ``"language"`` in ``~/.pyesol_config.json`` (set via the GUI language button)
4. OS system locale (German OS -> ``de``, otherwise ``en``)

Translation catalogs are looked up next to the frozen executable
(``locale/de.json``) first, then inside the bundle, then in the repository root,
so translations can be updated without rebuilding the executable.
"""

from __future__ import annotations

import json
import locale
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SUPPORTED_LANGUAGES = ("en", "de")
DEFAULT_LANGUAGE = "en"
LANGUAGE_NAMES = {"en": "English", "de": "Deutsch"}

# Same path as theme.CONFIG_FILE — kept independent here so the validator and
# CLI tools do not pull in tkinter.
CONFIG_FILE = Path.home() / ".pyesol_config.json"

_language: Optional[str] = None
_catalogs: Dict[str, Dict[str, str]] = {}
_WS = re.compile(r"^(\s*)(.*?)(\s*)$", re.S)


def _normalize(lang: Optional[str]) -> Optional[str]:
    if not lang:
        return None
    lang = str(lang).strip().lower()[:2]
    return lang if lang in SUPPORTED_LANGUAGES else None


def _detect_system_language() -> str:
    """Detect the OS/environment UI language, returning ``'de'`` or ``'en'``."""
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(var, "").strip().lower()
        if val.startswith("de"):
            return "de"
        if val and not val.startswith(("c.", "posix", "c")):
            if val[:2] in SUPPORTED_LANGUAGES:
                return val[:2]

    try:
        loc, _ = locale.getlocale()
        if loc and (loc.lower().startswith("de") or "german" in loc.lower()):
            return "de"
    except Exception:
        pass

    if sys.platform == "win32":
        try:
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            # Primary language ID 0x07 is LANG_GERMAN
            if (lang_id & 0x3FF) == 0x07:
                return "de"
        except Exception:
            pass

    return DEFAULT_LANGUAGE


def _read_config() -> dict[str, Any]:
    try:
        if CONFIG_FILE.is_file():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _lang_from_argv() -> Optional[str]:
    """Read ``--lang xx`` / ``--lang=xx`` from ``sys.argv`` without mutating it."""
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            return _normalize(argv[i + 1])
        if arg.startswith("--lang="):
            return _normalize(arg.split("=", 1)[1])
    return None


def get_language() -> str:
    """Return the active UI/CLI language (``'en'`` or ``'de'``)."""
    global _language
    if _language is None:
        _language = (
            _lang_from_argv()
            or _normalize(os.environ.get("PYESOL_LANG"))
            or _normalize(_read_config().get("language"))
            or _detect_system_language()
        )
    return _language


def set_language(lang: str, persist: bool = True) -> str:
    """Set the active language for this process and optionally persist it."""
    global _language
    lang = _normalize(lang) or DEFAULT_LANGUAGE
    _language = lang
    if persist:
        try:
            data = {**_read_config(), "language": lang}
            CONFIG_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as e:  # pragma: no cover - filesystem error only
            print(f"Warning: Could not save language to {CONFIG_FILE}: {e}", file=sys.stderr)
    return lang


def get_saved_language() -> str:
    """Return the persisted language (ignoring ``PYESOL_LANG``), for the GUI toggle."""
    return _normalize(_read_config().get("language")) or _detect_system_language()


def add_lang_argument(parser: Any) -> None:
    """Register ``--lang`` on an ``argparse.ArgumentParser``."""
    parser.add_argument(
        "--lang",
        choices=SUPPORTED_LANGUAGES,
        help=tr("Output language (en/de). Default: GUI setting or system locale."),
    )


def consume_lang_arg(argv: Optional[List[str]] = None) -> None:
    """Strip ``--lang xx`` / ``--lang=xx`` from *argv* and apply it for this run."""
    argv = sys.argv if argv is None else argv
    i = 1
    while i < len(argv):
        arg = argv[i]
        if arg == "--lang" and i + 1 < len(argv):
            set_language(argv[i + 1], persist=False)
            del argv[i : i + 2]
            continue
        if arg.startswith("--lang="):
            set_language(arg.split("=", 1)[1], persist=False)
            del argv[i]
            continue
        i += 1


def _locale_dirs() -> List[Path]:
    from py_esol.paths import get_locale_dirs

    return get_locale_dirs()


def _catalog(lang: str) -> Dict[str, str]:
    if lang not in _catalogs:
        catalog: Dict[str, str] = {}
        for d in _locale_dirs():
            path = d / f"{lang}.json"
            if path.is_file():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    catalog = {k: v for k, v in raw.items() if isinstance(v, str) and v}
                    break
                except Exception as e:
                    print(f"Warning: Could not read {path}: {e}", file=sys.stderr)
        _catalogs[lang] = catalog
    return _catalogs[lang]


def reload_catalogs() -> None:
    """Clear cached translation catalogs so they are reloaded on next lookup."""
    _catalogs.clear()


def tr(text: str) -> str:
    """Translate an English source string into the active language."""
    if not text or not isinstance(text, str):
        return text
    lang = get_language()
    if lang == DEFAULT_LANGUAGE:
        return text
    catalog = _catalog(lang)
    hit = catalog.get(text)
    if hit is not None:
        return hit
    # Leading/trailing whitespace and newlines are omitted from the catalog:
    # "\nCancel " matches the catalog key "Cancel".
    match = _WS.match(text)
    if match:
        lead, core, trail = match.groups()
        if core and (lead or trail):
            hit = catalog.get(core)
            if hit is not None:
                return lead + hit + trail
    return text
