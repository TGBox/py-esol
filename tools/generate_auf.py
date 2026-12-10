#!/usr/bin/env python3
"""
ESOL Auftragsdatei Generator — Generiert eine GKV-Auftragsdatei (.auf, Version 01, 348 Bytes)
aus einer ESOL Nutzdatendatei.

Nutzung:
  python generate_auf.py <input-file> [output-file]

Beispiel:
  python generate_auf.py ESOL0179
  # Erzeugt: ESOL0179.auf
"""

import argparse
import re
import os
import sys
from pathlib import Path
from typing import Optional, Tuple

# Ensure project root is in sys.path when script is executed directly from tools directory
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from parser.segment_tokenizer import SegmentTokenizer
from rules.level3.content_helper import ContentHelper
try:
    from i18n import add_lang_argument, tr
except ImportError:  # Skript direkt aus tools/ gestartet
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    from i18n import add_lang_argument, tr


def create_auftragsdatei(
    file_path: Path,
    owner_ik: str,
    absender_ik: str,
    empfaenger_ik: str,
    logischer_name: str,
    timestamp: str,
    size: int,
    encoding_code: str = "I1",
) -> str:
    """
    Erstellt den 348-Byte String einer GKV-Auftragsdatei (Version 01).
    """
    # Stellen 20-27: Verfahrenskennung (5, z. B. "ESOL0") + Transfer-Nummer (3).
    # Beides zusammen ist der Dateiname, er muss also genau 8 Zeichen haben -
    # sonst verrutschen alle folgenden Felder (auch der Zeichensatz in 203-204).
    kurzel = file_path.name
    if not re.fullmatch(r"[A-Z]{4}[0-9]{4}", kurzel):
        raise ValueError(
            tr(
                "Dateiname '{kurzel}' passt nicht zum Auftragssatz: erwartet werden "
                "genau 8 Zeichen aus Verfahrenskennung und Transfer-Nummer, z. B. "
                "ESOL0156. Bitte die Datei entsprechend benennen."
            ).format(kurzel=kurzel)
        )
    clean_timestamp = str(timestamp).replace(":", "").strip()
    if len(clean_timestamp) == 12:
        clean_timestamp += "00"

    absender_padded = str(absender_ik).strip().ljust(15)
    empfaenger_padded = str(empfaenger_ik).strip().ljust(15)
    # Stellen 105-115: logischer Dateiname, 11 Zeichen
    logischer_name_str = str(logischer_name).strip()
    if len(logischer_name_str) > 11:
        raise ValueError(
            tr("Logischer Dateiname '{logischer_name_str}' ist länger als 11 Zeichen.").format(logischer_name_str=logischer_name_str)
        )
    logischer_name_str = logischer_name_str.ljust(11)

    buf = []
    buf.append("500000")                             # Identifikator (6)
    buf.append("01")                                 # Version (2)
    buf.append("00000348")                           # Länge der Auftragsdatei (8)
    buf.append("000")                                # Sequenznummer (3)
    buf.append(kurzel)                               # Verfahrenskennung / Dateiname
    buf.append("     ")                              # Spezifikation (5 Leerzeichen)
    buf.append(absender_padded)                      # Absender IK Eigner (15)
    buf.append(absender_padded)                      # Absender IK Physikalisch (15)
    buf.append(empfaenger_padded)                    # Empfänger IK (15)
    buf.append(empfaenger_padded)                    # Empfänger IK (15)
    buf.append("000000")                             # Fehler-Nummer (6)
    buf.append("000000")                             # Fehler-Maßnahme (6)
    buf.append(logischer_name_str)                   # Logischer Dateiname
    buf.append(clean_timestamp)                      # Datum/Zeit Erstellung JHJJMMTThhmmss (14)
    buf.append(clean_timestamp)                      # Datum/Zeit Gesendet JHJJMMTThhmmss (14)
    buf.append("00000000000000")                     # Datum/Zeit Empfangen 1 (14)
    buf.append("00000000000000")                     # Datum/Zeit Empfangen 2 (14)
    buf.append("000000")                             # Version (6)
    buf.append("0")                                  # Korrektur (1)
    buf.append(f"{size:012d}")                       # Dateigröße Nutzdaten (12)
    buf.append(f"{size:012d}")                       # Dateigröße komprimiert (12)
    buf.append(encoding_code.ljust(2)[:2])          # Zeichensatz (Stellen 203-204): I1=ISO-8859-1, I5=ISO-8859-15
    buf.append("00")                                 # Komprimierung (2)
    buf.append("00")                                 # Verschlüsselung (2)
    buf.append("00")                                 # Elektronische Unterschrift (2)
    buf.append("   ")                                # Satzformat (3)
    buf.append("00000")                              # Satzlänge (5)
    buf.append("00000000")                           # Blocklänge (8)
    buf.append("0")                                  # Flag (1)
    buf.append("00")                                 # Wiederholung (2)
    buf.append("5")                                  # Übertragungsweg (1)
    buf.append("0000000000")                         # Verzögerter Versand (10)
    buf.append("000000")                             # Status (6)
    buf.append(" " * 28)                             # Infofeld 1 (28)
    buf.append(" " * 44)                             # Infofeld 2 (44)
    buf.append(" " * 30)                             # Infofeld 3 (30)

    satz = "".join(buf)
    if len(satz) != 348:
        raise ValueError(tr("Auftragssatz hat {n_satz} statt 348 Zeichen.").format(n_satz=len(satz)))
    return satz


def parse_esol_file(file_path: Path) -> Tuple[str, str, str, str, str, int]:
    """
    Liest eine ESOL-Datei und extrahiert UNB- und FKT-Felder.
    Rückgabe: (my_ik, sender_ik, recver_ik, logischer_name, timestamp, size)
    """
    size = file_path.stat().st_size
    raw_content = file_path.read_text(encoding="iso-8859-1", errors="replace")

    tokenizer = SegmentTokenizer()
    raw_segments = tokenizer.tokenize_segments(raw_content)
    parsed_segments = [tokenizer.parse_segment(raw) for raw in raw_segments]

    unb_seg = next((s for s in parsed_segments if s.get("tag") == "UNB"), None)
    fkt_seg = next((s for s in parsed_segments if s.get("tag") == "FKT"), None)

    if not unb_seg:
        raise ValueError(tr("Kein UNB-Segment in {file_path} gefunden.").format(file_path=file_path))

    sender_ik = ContentHelper.get_field(unb_seg, 1) or ""
    recver_ik = ContentHelper.get_field(unb_seg, 2) or ""

    datum = ContentHelper.get_field(unb_seg, 3, 0) or ""
    uhrzeit = ContentHelper.get_field(unb_seg, 3, 1) or ""
    timestamp = f"{datum}{uhrzeit}"

    logischer_name = ContentHelper.get_field(unb_seg, 6) or ""

    my_ik = ""
    if fkt_seg:
        my_ik = ContentHelper.get_field(fkt_seg, 2) or ""

    return my_ik, sender_ik, recver_ik, logischer_name, timestamp, size


def generate_auf(
    input_path: Path,
    output_path: Optional[Path] = None,
    out_dir: Optional[Path] = None,
) -> Path:
    """
    Generiert die .auf Auftragsdatei für eine gegebene ESOL-Datei.
    """
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        output_path = out_dir / f"{input_path.name}.auf"
    elif not output_path:
        output_path = Path(f"{input_path}.auf")

    my_ik, sender_ik, recver_ik, logischer_name, timestamp, size = parse_esol_file(input_path)

    auf_content = create_auftragsdatei(
        file_path=input_path,
        owner_ik=my_ik,
        absender_ik=sender_ik,
        empfaenger_ik=recver_ik,
        logischer_name=logischer_name,
        timestamp=timestamp,
        size=size,
    )

    output_path.write_text(auf_content, encoding="iso-8859-1")
    return output_path


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL Auftragsdatei Generator — Generiert .auf Auftragsdateien")
    )
    add_lang_argument(parser)
    parser.add_argument(
        "input_file",
        help=tr("Pfad zur ESOL Nutzdatendatei"),
    )
    parser.add_argument(
        "output_file",
        nargs="?",
        default=None,
        help=tr("Optionaler Pfad für die Ausgabedatei (Standard: <input_file>.auf)"),
    )
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Zielverzeichnis für generierte .auf-Datei"),
    )

    args = parser.parse_args()
    input_path = Path(args.input_file)

    if not input_path.is_file():
        print(tr("Fehler: Datei nicht gefunden: {input_path}").format(input_path=input_path), file=sys.stderr)
        sys.exit(1)

    output_path = Path(args.output_file) if args.output_file else None
    out_dir = Path(args.out_dir) if args.out_dir else None

    try:
        res_path = generate_auf(input_path, output_path, out_dir=out_dir)
        print(tr("Auftragsdatei erfolgreich erstellt: {res_path}").format(res_path=res_path))
    except Exception as e:
        print(tr("Fehler beim Erstellen der Auftragsdatei: {e}").format(e=e), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
