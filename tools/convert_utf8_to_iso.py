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

import argparse
import os
import sys
from pathlib import Path
from typing import List, Tuple
try:
    from i18n import add_lang_argument, tr
except ImportError:  # Skript direkt aus tools/ gestartet
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
    from i18n import add_lang_argument, tr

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


def main() -> None:
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description=tr("ESOL Encoding Converter — Konvertiert ESOL-Dateien von UTF-8 zu ISO-8859-1")
    )
    add_lang_argument(parser)
    parser.add_argument(
        "paths",
        nargs="*",
        help=tr("Dateien oder Ordner, die konvertiert werden sollen"),
    )
    parser.add_argument(
        "--dir",
        "-d",
        default=None,
        help=tr("Eingabeverzeichnis für Konvertierung"),
    )
    parser.add_argument(
        "--out-dir",
        "-o",
        default=None,
        help=tr("Zielverzeichnis für konvertierte Dateien"),
    )

    parser.add_argument(
        "--encoding",
        "-e",
        default="iso-8859-1",
        choices=["iso-8859-1", "cp1252"],
        help=tr("Ziel-Kodierung (Standard: iso-8859-1)"),
    )
    parser.add_argument(
        "--source-encoding",
        default="utf-8",
        help=tr("Quell-Kodierung (Standard: utf-8)"),
    )

    args = parser.parse_args()

    input_paths: List[Path] = []

    if args.dir:
        input_paths.append(Path(args.dir))

    for p in args.paths:
        input_paths.append(Path(p))

    if not input_paths:
        print(tr("Hinweis: Keine Pfade angegeben."))
        parser.print_help()
        sys.exit(0)

    all_files: List[Path] = []
    for ip in input_paths:
        all_files.extend(collect_files(ip))

    if not all_files:
        print(tr("Keine Dateien zur Konvertierung gefunden."))
        sys.exit(0)

    print(tr("Starte Konvertierung von {n_all_files} Datei(en) nach {v2}...").format(n_all_files=len(all_files), v2=args.encoding.upper()))
    print("=" * 65)

    converted_count = 0
    error_count = 0

    out_dir_path = Path(args.out_dir) if args.out_dir else None

    for index, src_file in enumerate(all_files, start=1):
        # Der Dateiname bleibt in JEDEM Fall unverändert. ESOL-Dateien tragen
        # bewusst keine Endung (ESOL0253) und der Name gehört zur Einreichung —
        # eine angehängte Endung würde die Datei beim Abrechnungszentrum
        # unbrauchbar machen. Zeigt das Ziel auf die Quelle, wird die Datei an
        # ihrem Platz ersetzt (convert_file schreibt dafür atomar).
        if out_dir_path:
            if input_paths and input_paths[0].is_file():
                rel = Path(src_file.name)
            else:
                try:
                    rel = src_file.relative_to(input_paths[0])
                except (ValueError, IndexError):
                    rel = Path(src_file.name)
            dst_file = out_dir_path / rel
            if dst_file.is_dir() or str(rel) == ".":
                dst_file = out_dir_path / src_file.name
        else:
            dst_file = src_file

        success, msg = convert_file(
            src_path=src_file,
            dst_path=dst_file,
            source_encoding=args.source_encoding,
            target_encoding=args.encoding,
        )

        if success:
            converted_count += 1
            print(tr("[{index}/{n_all_files}] OK: {src_file} -> {dst_file}").format(index=index, n_all_files=len(all_files), src_file=src_file, dst_file=dst_file))
        else:
            error_count += 1
            print(tr("[{index}/{n_all_files}] FEHLER: {msg}").format(index=index, n_all_files=len(all_files), msg=msg), file=sys.stderr)

    print("=" * 65)
    print(tr("Abgeschlossen: {converted_count} erfolgreich konvertiert, {error_count} Fehler.").format(converted_count=converted_count, error_count=error_count))


if __name__ == "__main__":
    main()
