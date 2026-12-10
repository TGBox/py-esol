#!/usr/bin/env python3
"""
Prüft die englische Übersetzung (locale/en.json) gegen den Code.

Sammelt alle Texte, die im Code als ``tr("...")`` stehen, und meldet

* Texte ohne Eintrag in locale/en.json (erscheinen auf Englisch deutsch),
* Einträge, deren Platzhalter ({name}, {betrag:.2f} ...) nicht zum deutschen
  Text passen (würden beim .format() abstürzen),
* Einträge, zu denen es im Code keinen Text mehr gibt (nur mit --verwaist).

Exit-Code 1, wenn etwas fehlt oder ein Platzhalter nicht passt.

Nutzung:
  python tools/pruefe_uebersetzungen.py [--verwaist]
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Set

from py_esol.paths import PROJECT_ROOT

PROJEKT = PROJECT_ROOT
KATALOG = PROJEKT / "locale" / "en.json"

# Nicht durchsuchen: Tests, Build-Ergebnisse, Ablagen
_AUSGESCHLOSSEN = ("tests", "build", "dist", "scratch", "Claude outputs", ".venv", ".agents", ".git")

# Werte, die das Programm dynamisch übersetzt (tr(befund.stufe) im Auftragssatz)
_DYNAMISCH = {"FEHLER", "WARNUNG", "HINWEIS"}

_PLATZHALTER = re.compile(r"\{[^{}]*\}")
_RAND = re.compile(r"^(\s*)(.*?)(\s*)$", re.S)


def texte_im_code(wurzel: Path = PROJEKT / "src" / "py_esol") -> Dict[str, List[str]]:
    """Alle tr("...")-Literale -> Liste der Fundstellen (datei:zeile)."""
    fund: Dict[str, List[str]] = {}
    for pfad in sorted(wurzel.rglob("*.py")):
        rel = pfad.relative_to(wurzel)
        if rel.parts and rel.parts[0] in _AUSGESCHLOSSEN:
            continue
        try:
            baum = ast.parse(pfad.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for knoten in ast.walk(baum):
            if (isinstance(knoten, ast.Call) and isinstance(knoten.func, ast.Name)
                    and knoten.func.id == "tr" and knoten.args
                    and isinstance(knoten.args[0], ast.Constant)
                    and isinstance(knoten.args[0].value, str)):
                kern = _RAND.match(knoten.args[0].value).group(2)
                if kern:
                    fund.setdefault(kern, []).append(f"{rel.as_posix()}:{knoten.lineno}")
    return fund


def platzhalter(text: str) -> List[str]:
    return sorted(_PLATZHALTER.findall(text))


def pruefe(katalog: Dict[str, str], code: Dict[str, List[str]]):
    fehlend = sorted(t for t in code if t not in katalog)
    falsch = sorted(
        t for t, en in katalog.items() if platzhalter(t) != platzhalter(en)
    )
    verwaist: Set[str] = set(katalog) - set(code) - _DYNAMISCH
    return fehlend, falsch, sorted(verwaist)


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Prüft locale/en.json gegen die tr()-Texte im Code.")
    parser.add_argument("--verwaist", action="store_true",
                        help="Auch Einträge ohne Verwendung im Code auflisten.")
    args = parser.parse_args()

    katalog = json.loads(KATALOG.read_text(encoding="utf-8")) if KATALOG.is_file() else {}
    code = texte_im_code()
    fehlend, falsch, verwaist = pruefe(katalog, code)

    print(f"{len(code)} Texte im Code, {len(katalog)} Einträge in {KATALOG.relative_to(PROJEKT)}")
    if fehlend:
        print(f"\n{len(fehlend)} ohne englischen Eintrag:")
        for text in fehlend:
            print(f"  {json.dumps(text, ensure_ascii=False)}   ({code[text][0]})")
    if falsch:
        print(f"\n{len(falsch)} mit abweichenden Platzhaltern:")
        for text in falsch:
            print(f"  {json.dumps(text, ensure_ascii=False)}")
            print(f"    -> {json.dumps(katalog[text], ensure_ascii=False)}")
    if args.verwaist and verwaist:
        print(f"\n{len(verwaist)} Einträge ohne Verwendung im Code:")
        for text in verwaist:
            print(f"  {json.dumps(text, ensure_ascii=False)}")
    if not fehlend and not falsch:
        print("Alles übersetzt.")
    sys.exit(1 if (fehlend or falsch) else 0)


if __name__ == "__main__":
    main()
