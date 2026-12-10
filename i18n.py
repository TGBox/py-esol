"""
Sprachumschaltung für py-esol (Deutsch / Englisch).

Der deutsche Text im Code ist zugleich der Schlüssel: ``tr("Datei öffnen")``
liefert im deutschen Modus den Text unverändert, im englischen Modus den
Eintrag aus ``locale/en.json``. Fehlt ein Eintrag, erscheint der deutsche
Text — die Oberfläche bleibt also immer bedienbar.

Texte mit Platzhaltern werden erst übersetzt und dann formatiert::

    tr("{n} Datei(en) geprüft").format(n=anzahl)

Welche Sprache gilt (erste Fundstelle gewinnt):

1. ``--lang de|en`` auf der Kommandozeile (CLI-Werkzeuge)
2. Umgebungsvariable ``PYESOL_LANG`` (``de`` / ``en``)
3. ``"language"`` in ``~/.pyesol_config.json`` (in der GUI per
   Sprach-Button gesetzt; gilt auch für die CLI-Werkzeuge)
4. Deutsch

``--lang`` wird schon beim ersten Aufruf von :func:`tr` ausgewertet, also auch
für Texte, die beim Import entstehen. Die Werkzeuge melden die Option zusätzlich
bei ``argparse`` an (:func:`add_lang_argument`), damit sie in ``--help``
erscheint und nicht als unbekannt abgelehnt wird.

Die Kataloge werden wie die Nachschlagetabellen in ``data/`` zuerst neben der
EXE (``locale/en.json``) gesucht und erst danach im Bundle — Übersetzungen
lassen sich so ohne Neu-Build korrigieren.
"""

import json
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional

SUPPORTED_LANGUAGES = ("de", "en")
DEFAULT_LANGUAGE = "de"
LANGUAGE_NAMES = {"de": "Deutsch", "en": "English"}

# Gleiche Datei wie theme_manager.CONFIG_FILE — hier bewusst ohne Import,
# damit Validator und CLI-Werkzeuge nicht von tkinter abhängen.
CONFIG_FILE = Path.home() / ".pyesol_config.json"

_language: Optional[str] = None
_catalogs: Dict[str, Dict[str, str]] = {}
_WS = re.compile(r"^(\s*)(.*?)(\s*)$", re.S)


def _normalize(lang: Optional[str]) -> Optional[str]:
    if not lang:
        return None
    lang = str(lang).strip().lower()[:2]
    return lang if lang in SUPPORTED_LANGUAGES else None


def _read_config() -> dict:
    try:
        if CONFIG_FILE.is_file():
            return json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _lang_from_argv() -> Optional[str]:
    """``--lang xx`` / ``--lang=xx`` in sys.argv (nur lesen, nicht entfernen)."""
    argv = sys.argv[1:]
    for i, arg in enumerate(argv):
        if arg == "--lang" and i + 1 < len(argv):
            return _normalize(argv[i + 1])
        if arg.startswith("--lang="):
            return _normalize(arg.split("=", 1)[1])
    return None


def get_language() -> str:
    """Aktive Sprache ('de' oder 'en')."""
    global _language
    if _language is None:
        _language = (
            _lang_from_argv()
            or _normalize(os.environ.get("PYESOL_LANG"))
            or _normalize(_read_config().get("language"))
            or DEFAULT_LANGUAGE
        )
    return _language


def set_language(lang: str, persist: bool = True) -> str:
    """Sprache für diesen Prozess setzen und optional dauerhaft speichern."""
    global _language
    lang = _normalize(lang) or DEFAULT_LANGUAGE
    _language = lang
    if persist:
        try:
            data = {**_read_config(), "language": lang}
            CONFIG_FILE.write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as e:  # pragma: no cover - nur Dateisystemfehler
            print(f"Warning: Could not save language to {CONFIG_FILE}: {e}", file=sys.stderr)
    return lang


def get_saved_language() -> str:
    """Gespeicherte Sprache (ohne Umgebungsvariable) — für den Sprach-Button."""
    return _normalize(_read_config().get("language")) or DEFAULT_LANGUAGE


def add_lang_argument(parser) -> None:
    """``--lang`` bei einem argparse-Parser anmelden (Wert wirkt bereits)."""
    parser.add_argument(
        "--lang",
        choices=SUPPORTED_LANGUAGES,
        help=tr("Sprache der Ausgabe (de/en). Standard: Einstellung der GUI bzw. de."),
    )


def consume_lang_arg(argv: Optional[List[str]] = None) -> None:
    """``--lang xx`` / ``--lang=xx`` aus argv entfernen und für diesen Lauf setzen.

    Wird vor ``argparse`` aufgerufen, damit auch Hilfetexte schon in der
    gewünschten Sprache erscheinen. Gespeichert wird nichts.
    """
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
    dirs: List[Path] = []
    if getattr(sys, "frozen", False):
        dirs.append(Path(sys.executable).resolve().parent / "locale")
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        dirs.append(Path(meipass) / "locale")
    dirs.append(Path(__file__).resolve().parent / "locale")
    return dirs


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
    """Kataloge beim nächsten Zugriff neu einlesen."""
    _catalogs.clear()


def tr(text: str) -> str:
    """Deutschen Text in die aktive Sprache übersetzen."""
    if not text or not isinstance(text, str):
        return text
    lang = get_language()
    if lang == DEFAULT_LANGUAGE:
        return text
    catalog = _catalog(lang)
    hit = catalog.get(text)
    if hit is not None:
        return hit
    # Führende/abschließende Leerzeichen und Zeilenumbrüche gehören nicht in
    # den Katalog — "\nFertig.\n" findet den Eintrag "Fertig.".
    lead, core, trail = _WS.match(text).groups()
    if core and (lead or trail):
        hit = catalog.get(core)
        if hit is not None:
            return lead + hit + trail
    return text
