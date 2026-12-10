#!/usr/bin/env python3
"""
ESOL File Encoding Converter — Konvertiert ESOL-Dateien von UTF-8 zu ISO-8859-1.

Der Dateiname bleibt dabei immer unverändert — ESOL-Dateien tragen bewusst keine
Endung und der Name ist Teil der Einreichung. Ohne --out-dir (oder wenn das
Zielverzeichnis dem Quellverzeichnis entspricht) wird die Datei an ihrem Platz
ersetzt; das Schreiben erfolgt atomar, damit ein Abbruch das Original nicht
beschädigt.

Nutzung:
  python convert_utf8_to_iso.py [Pfade ...] [Optionen]

Beispiele:
  python convert_utf8_to_iso.py ordner/                                  # ersetzt die Dateien im Ordner
  python convert_utf8_to_iso.py testdata/in/ESOL0253                      # ersetzt genau diese Datei
  python convert_utf8_to_iso.py datei1 datei2 --out-dir konvertiert/       # Kopien mit gleichem Namen
"""

import os
from pathlib import Path
from typing import List, Tuple

from py_esol.i18n import tr

# Namensmuster der temporären Schreibdatei, in die convert_file zuerst schreibt
_TMP_MARKER = ".convert-tmp-"


def convert_file(
    src_path: Path,
    dst_path: Path,
    source_encoding: str = "utf-8",
    target_encoding: str = "iso-8859-1",
    errors_strategy: str = "replace",
) -> Tuple[bool, str]:
    """
    Konvertiert eine einzelne Datei von Quell-Kodierung (UTF-8) zu Ziel-Kodierung (ISO-8859-1).
    Verwendet eine intelligente Dekodierungs-Logik, um bereits im Ziel-Encoding vorliegende
    oder UTF-8-kodierte Dateien ohne Zeichenverlust oder Formatierungsänderungen zu verarbeiten.

    Gibt (Erfolg: bool, Nachricht: str) zurück.
    """
    try:
        if not src_path.is_file():
            return False, f"Datei nicht gefunden: {src_path}"

        if dst_path.is_dir():
            dst_path = dst_path / src_path.name

        raw_bytes = src_path.read_bytes()

        # Intelligente Dekodierung mit Fehlererkennung
        content = None
        for enc in dict.fromkeys((source_encoding, target_encoding, "iso-8859-1")):
            try:
                content = raw_bytes.decode(enc)
                break
            except (UnicodeDecodeError, LookupError):
                pass

        if content is None:
            content = raw_bytes.decode(source_encoding, errors="replace")

        # Zielverzeichnis bei Bedarf erstellen
        dst_path.parent.mkdir(parents=True, exist_ok=True)

        ersetzt_original = dst_path.resolve() == src_path.resolve()

        # Erst in eine temporäre Datei im Zielverzeichnis schreiben und danach
        # atomar umbenennen. Das ist wichtig, weil die Datei üblicherweise an
        # ihrer Originalstelle ersetzt wird: bricht das Schreiben ab (voller
        # Datenträger, Virenscanner, Netzlaufwerk weg), bleibt die
        # Ursprungsdatei unversehrt statt halb überschrieben liegen zu bleiben.
        tmp_path = dst_path.with_name(f"{dst_path.name}{_TMP_MARKER}{os.getpid()}")
        try:
            # newline="" bewahrt die ursprünglichen Zeilenumbrüche (\r\n bzw. \n)
            with open(tmp_path, "w", encoding=target_encoding, errors=errors_strategy, newline="") as f:
                f.write(content)
            os.replace(tmp_path, dst_path)
        except Exception:
            try:
                tmp_path.unlink()
            except OSError:
                pass
            raise

        if ersetzt_original:
            return True, tr("Erfolgreich konvertiert (Original ersetzt): {dst_path}").format(dst_path=dst_path)
        return True, tr("Erfolgreich konvertiert -> {dst_path}").format(dst_path=dst_path)
    except Exception as e:
        return False, tr("Fehler bei Konvertierung von {src_path}: {e}").format(src_path=src_path, e=e)


def collect_files(path: Path, recurse: bool = True) -> List[Path]:
    """
    Sammelt alle Dateien aus einem Pfad oder Verzeichnis.
    Liegengebliebene temporäre Schreibdateien eines abgebrochenen Laufs
    werden übersprungen.
    """
    def brauchbar(p: Path) -> bool:
        return p.is_file() and _TMP_MARKER not in p.name

    if path.is_file():
        return [path] if brauchbar(path) else []
    elif path.is_dir():
        pattern = path.rglob("*") if recurse else path.glob("*")
        return sorted([p for p in pattern if brauchbar(p)])
    return []
