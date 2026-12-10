"""
Auftragssatz (.auf) lesen, prüfen und den Versandweg bestimmen.

Zu jeder ESOL-Nutzdatendatei gehört ein Auftragssatz mit 348 Zeichen
(Richtlinien für den Datenaustausch im Gesundheits- und Sozialwesen). Steht
darin etwas anderes als in der Nutzdatendatei, weist die Annahmestelle die
Lieferung ab, bevor der Inhalt überhaupt geprüft wird. Dieses Modul zeigt die
Felder im Klartext und prüft:

  - Länge und Kennung des Auftragssatzes,
  - Dateiname und logischen Dateinamen gegen die Nutzdatendatei,
  - Dateigröße im Auftragssatz gegen die tatsächliche Datei,
  - Absender und Empfänger gegen den UNB (auch: vertauscht),
  - Empfänger gegen die Datenannahmestelle laut Kostenträgerdatei,

und gibt aus, an welche Annahmestelle und Mailadresse die Datei gehen müsste.

Das Feld-Layout ist dasselbe, das tools/generate_auf.py schreibt.
Nur Codes, deren Bedeutung belegt ist, bekommen einen Klartext; alles andere
wird roh angezeigt statt geraten.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from py_esol.core import code_lists as codelisten
from py_esol.parser.segment_tokenizer import SegmentTokenizer
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.i18n import tr

SATZLAENGE = 348

FEHLER = "ERROR"
WARNUNG = "WARNING"
HINWEIS = "NOTE"
OK = "OK"

# (Schlüssel, erste Stelle, Länge, Beschriftung) — Stellen ab 1 gezählt
FELDER: List[Tuple[str, int, int, str]] = [
    ("kennung", 1, 6, tr("Identifier")),
    ("version", 7, 2, tr("Version")),
    ("laenge", 9, 8, tr("Length of the order record")),
    ("sequenz", 17, 3, tr("Sequence number")),
    ("dateiname", 20, 8, tr("File name (procedure + transfer no.)")),
    ("spezifikation", 28, 5, tr("Specification")),
    ("absender_eigner", 33, 15, tr("Sender (owner)")),
    ("absender_physisch", 48, 15, tr("Sender (physical)")),
    ("empfaenger_nutzer", 63, 15, tr("Recipient (user)")),
    ("empfaenger_physisch", 78, 15, tr("Recipient (physical)")),
    ("fehler_nummer", 93, 6, tr("Error number")),
    ("fehler_massnahme", 99, 6, tr("Error action")),
    ("logischer_name", 105, 11, tr("Logical file name")),
    ("erstellt", 116, 14, tr("Created")),
    ("gesendet", 130, 14, tr("Sent")),
    ("empfangen_1", 144, 14, tr("Received (start)")),
    ("empfangen_2", 158, 14, tr("Received (end)")),
    ("dateiversion", 172, 6, tr("File version")),
    ("korrektur", 178, 1, tr("Correction")),
    ("groesse_nutzdaten", 179, 12, tr("File size payload")),
    ("groesse_uebertragen", 191, 12, tr("File size transferred")),
    ("zeichensatz", 203, 2, tr("Character set")),
    ("komprimierung", 205, 2, tr("Compression")),
    ("verschluesselung", 207, 2, tr("Encryption")),
    ("signatur", 209, 2, tr("Electronic signature")),
    ("uebertragungsweg", 230, 1, tr("Transfer route")),
]

# Felder, die in der Klartextanzeige erscheinen (der Rest ist Technik)
ANZEIGE = [
    "dateiname", "absender_eigner", "absender_physisch", "empfaenger_nutzer",
    "empfaenger_physisch", "logischer_name", "erstellt", "gesendet",
    "groesse_nutzdaten", "groesse_uebertragen", "zeichensatz",
    "komprimierung", "verschluesselung", "fehler_nummer",
]

# Belegt durch die Richtlinien bzw. tools/generate_auf.py
_ZEICHENSATZ = {"I1": "ISO-8859-1", "I5": "ISO-8859-15"}
_KEINE = {"00": tr("none")}

_IK_FELDER = ("absender_eigner", "absender_physisch",
              "empfaenger_nutzer", "empfaenger_physisch")


@dataclass
class Befund:
    stufe: str
    text: str


@dataclass
class Bericht:
    auf_pfad: Path
    nutz_pfad: Optional[Path]
    felder: Dict[str, str] = field(default_factory=dict)
    befunde: List[Befund] = field(default_factory=list)
    versand: List[str] = field(default_factory=list)

    def add(self, stufe: str, text: str) -> None:
        self.befunde.append(Befund(stufe, text))

    @property
    def hat_fehler(self) -> bool:
        return any(b.stufe == FEHLER for b in self.befunde)


# ---------------------------------------------------------------------------
# Dateien finden und lesen
# ---------------------------------------------------------------------------

def finde_auftragssatz(nutz_pfad: Path) -> Optional[Path]:
    """`<Datei>.auf` neben der Nutzdatendatei, Groß-/Kleinschreibung egal."""
    nutz_pfad = Path(nutz_pfad)
    gesucht = (nutz_pfad.name + ".auf").lower()
    try:
        for kandidat in nutz_pfad.parent.iterdir():
            if kandidat.name.lower() == gesucht and kandidat.is_file():
                return kandidat
    except OSError:
        return None
    return None


def finde_nutzdatei(auf_pfad: Path) -> Optional[Path]:
    """Die Nutzdatendatei zu `<Datei>.auf` (Endung abschneiden)."""
    auf_pfad = Path(auf_pfad)
    if auf_pfad.suffix.lower() != ".auf":
        return None
    kandidat = auf_pfad.with_suffix("")
    return kandidat if kandidat.is_file() else None


def lese_felder(roh: bytes) -> Dict[str, str]:
    text = roh.decode("iso-8859-1")
    return {name: text[start - 1:start - 1 + laenge]
            for name, start, laenge, _ in FELDER}


def _zahl(wert: str) -> Optional[int]:
    wert = wert.strip()
    return int(wert) if wert.isdigit() else None


def _zeit(wert: str) -> str:
    """JHJJMMTThhmmss -> TT.MM.JJJJ hh:mm:ss; Nullen = leer."""
    w = wert.strip()
    if not w.strip("0"):
        return ""
    if len(w) == 14 and w.isdigit():
        return f"{w[6:8]}.{w[4:6]}.{w[0:4]} {w[8:10]}:{w[10:12]}:{w[12:14]}"
    return w


def _code(wert: str, tabelle: Dict[str, str]) -> str:
    w = wert.strip()
    if w in tabelle:
        return f"{w} ({tabelle[w]})"
    return tr("{w} (meaning not available)").format(w=w) if w else "—"


def klartext(name: str, wert: str) -> str:
    if name in _IK_FELDER:
        return codelisten.describe_ik(wert.strip())
    if name in ("erstellt", "gesendet"):
        return _zeit(wert) or "—"
    if name in ("groesse_nutzdaten", "groesse_uebertragen"):
        zahl = _zahl(wert)
        return f"{zahl} Bytes" if zahl is not None else repr(wert)
    if name == "zeichensatz":
        return _code(wert, _ZEICHENSATZ)
    if name in ("komprimierung", "verschluesselung"):
        return _code(wert, _KEINE)
    if name == "fehler_nummer":
        return wert.strip() if wert.strip("0 ") else "—"
    return wert.strip() or "—"


# ---------------------------------------------------------------------------
# Nutzdatendatei
# ---------------------------------------------------------------------------

@dataclass
class _Nutzdaten:
    groesse: int
    crlf: int
    unb_absender: str
    unb_empfaenger: str
    unb_zeit: str
    logischer_name: str
    le_ik: str
    kostentraeger: List[str]


def _lese_nutzdaten(pfad: Path) -> _Nutzdaten:
    roh = pfad.read_bytes()
    text = roh.decode("iso-8859-1")
    tok = SegmentTokenizer()
    segmente = [tok.parse_segment(s) for s in tok.tokenize_segments(text)]
    unb = next((s for s in segmente if s.get("tag") == "UNB"), None)
    if unb is None:
        raise ValueError(tr("No UNB segment in the payload file."))
    g = ContentHelper.get_field
    kostentraeger: List[str] = []
    le_ik = ""
    for seg in segmente:
        if seg.get("tag") != "FKT":
            continue
        le_ik = le_ik or (g(seg, 2) or "").strip()
        ik = (g(seg, 3) or "").strip()
        if ik and ik not in kostentraeger:
            kostentraeger.append(ik)
    return _Nutzdaten(
        groesse=len(roh),
        crlf=roh.count(b"\r\n"),
        unb_absender=(g(unb, 1) or "").strip(),
        unb_empfaenger=(g(unb, 2) or "").strip(),
        unb_zeit=f"{g(unb, 3, 0) or ''}{g(unb, 3, 1) or ''}".strip(),
        logischer_name=(g(unb, 6) or "").strip(),
        le_ik=le_ik,
        kostentraeger=kostentraeger,
    )


# ---------------------------------------------------------------------------
# Versandweg laut Kostenträgerdatei
# ---------------------------------------------------------------------------

def datenannahmestelle(kostentraeger_ik: str, max_schritte: int = 4
                       ) -> Tuple[Dict[str, str], List[str]]:
    """
    DFÜ-Annahmestelle zu einem Kostenträger-IK.

    Viele Kassen-IKs haben in der Kostenträgerdatei keine eigene Annahmestelle,
    sondern verweisen auf ein anderes Kostenträger-IK (Verknüpfung "Zahlung"),
    das sie dann hat — z. B. BARMER 104080005 -> 104940005 -> DDG. Dem Verweis
    wird hier gefolgt. Rückgabe: (Annahmestelle, Weg der IKs).
    """
    weg = [kostentraeger_ik]
    ik = kostentraeger_ik
    for _ in range(max_schritte):
        stelle = codelisten.annahmestelle(ik, "dfu")
        if stelle.get("ik"):
            return stelle, weg
        naechstes = codelisten.annahmestelle(ik, "zahlung").get("ik", "")
        if not naechstes or naechstes in weg:
            break
        weg.append(naechstes)
        ik = naechstes
    return {}, weg


def _versand_zeilen(kostentraeger_ik: str, stelle: Dict[str, str],
                    weg: List[str]) -> List[str]:
    zeilen = [tr("Payer: {v2}").format(v2=codelisten.describe_ik(kostentraeger_ik))]
    if len(weg) > 1:
        zeilen.append(tr("  refers in the payer file to: {liste}").format(liste=" -> ".join(weg[1:])))
    if not stelle:
        zeilen.append(tr(
            "  No data receiving office found in the payer file — please check the current payer file."
        ))
        return zeilen
    text = codelisten.describe_ik(stelle["ik"])
    if stelle.get("art_text"):
        text += f" [{stelle['art_text']}]"
    zeilen.append(tr("  Data receiving office (DFÜ): {text}").format(text=text))
    eintrag = codelisten.kostentraeger(stelle["ik"])
    if eintrag.get("email"):
        zeilen.append(tr("  E-mail address: {email}").format(email=eintrag['email']))
    else:
        zeilen.append(tr("  E-mail address: not in the payer file"))
    anschrift = ", ".join(p for p in [
        str(eintrag.get("strasse", "")).strip(),
        f"{eintrag.get('plz', '')} {eintrag.get('ort', '')}".strip(),
    ] if p)
    if anschrift:
        zeilen.append(tr("  Address: {anschrift}").format(anschrift=anschrift))
    return zeilen


# ---------------------------------------------------------------------------
# Prüfung
# ---------------------------------------------------------------------------

def _pruefe_groesse(b: Bericht, nutz: _Nutzdaten, nutz_pfad: Path) -> None:
    f = b.felder
    soll_nutz = _zahl(f["groesse_nutzdaten"])
    soll_ueb = _zahl(f["groesse_uebertragen"])
    ist = nutz.groesse
    if soll_nutz is None or soll_ueb is None:
        b.add(FEHLER, tr(
            "File size in the order record is not a number ({groesse_nutzdaten!r} / {groesse_uebertragen!r})."
        ).format(groesse_nutzdaten=f['groesse_nutzdaten'], groesse_uebertragen=f['groesse_uebertragen']))
        return

    unveraendert = (f["verschluesselung"].strip() in ("00", "")
                    and f["komprimierung"].strip() in ("00", ""))
    if unveraendert:
        if soll_nutz == ist and soll_ueb == ist:
            b.add(OK, tr("File size matches ({ist} bytes).").format(ist=ist))
            return
        laut_auf = (f"{soll_nutz}" if soll_nutz == soll_ueb
                    else f"{soll_nutz} / {soll_ueb}")
        b.add(FEHLER, tr(
            "File size does not match: order record {laut_auf} bytes, file {ist} bytes (difference {v2:+d})."
        ).format(laut_auf=laut_auf, ist=ist, v2=ist - soll_nutz))
        if nutz.crlf and soll_nutz == ist - nutz.crlf:
            b.add(HINWEIS, tr(
                "The file is larger by exactly the number of its Windows line breaks (CR LF). It was probably saved in an editor after the order record was created."
            ))
        elif soll_nutz != soll_ueb:
            b.add(HINWEIS, tr(
                "The two size fields differ although according to the order record the file was neither compressed nor encrypted."
            ))
        _hinweis_juenger(b, nutz_pfad)
        return

    # Verschlüsselt oder komprimiert: Nutzdaten = Original, übertragen = Datei
    if ist == soll_ueb:
        b.add(OK, tr(
            "File size matches the transferred size ({ist} bytes; unencrypted {soll_nutz} bytes)."
        ).format(ist=ist, soll_nutz=soll_nutz))
    elif ist == soll_nutz:
        b.add(HINWEIS, tr(
            "The file has the unencrypted size ({ist} bytes). According to the order record it is transferred encrypted or compressed with {soll_ueb} bytes — the deviation is therefore not an error."
        ).format(ist=ist, soll_ueb=soll_ueb))
    else:
        b.add(FEHLER, tr(
            "File size does not match: order record {soll_nutz} (unencrypted) / {soll_ueb} (transferred) bytes, file {ist} bytes."
        ).format(soll_nutz=soll_nutz, soll_ueb=soll_ueb, ist=ist))
        _hinweis_juenger(b, nutz_pfad)


def _hinweis_juenger(b: Bericht, nutz_pfad: Path) -> None:
    try:
        if os.path.getmtime(nutz_pfad) > os.path.getmtime(b.auf_pfad) + 2:
            b.add(HINWEIS, tr(
                "According to the modification date, the payload file was saved after the order record — probably changed afterwards. Recreate the order record."
            ))
    except OSError:
        pass


def _pruefe_ik(b: Bericht, nutz: _Nutzdaten) -> List[str]:
    f = {k: b.felder[k].strip() for k in _IK_FELDER}
    absender = {f["absender_eigner"], f["absender_physisch"]}
    empfaenger = {f["empfaenger_nutzer"], f["empfaenger_physisch"]}

    vertauscht = (nutz.unb_empfaenger in absender
                  and (nutz.unb_absender in empfaenger
                       or (nutz.le_ik and nutz.le_ik in empfaenger)))
    if vertauscht:
        b.add(FEHLER, tr(
            "Sender and recipient are swapped in the order record: the receiving office {v2} is entered as sender."
        ).format(v2=codelisten.describe_ik(nutz.unb_empfaenger)))
    else:
        if nutz.unb_absender in absender:
            b.add(OK, tr("Sender matches the UNB of the payload file."))
        else:
            b.add(FEHLER, tr(
                "Sender in the order record ({liste}) does not match the UNB sender {unb_absender}."
            ).format(liste=' / '.join(sorted(absender)), unb_absender=nutz.unb_absender))
        if f["empfaenger_physisch"] == nutz.unb_empfaenger:
            b.add(OK, tr("Recipient matches the UNB of the payload file."))
        else:
            b.add(FEHLER, tr(
                "Recipient in the order record ({v2}) does not match the UNB recipient {unb_empfaenger}."
            ).format(v2=f['empfaenger_physisch'] or 'leer', unb_empfaenger=nutz.unb_empfaenger))
        if f["empfaenger_nutzer"] != f["empfaenger_physisch"]:
            b.add(HINWEIS, tr("Recipient (user) and recipient (physical) differ."))
    return [f["empfaenger_physisch"]]


def _pruefe_routing(b: Bericht, nutz: _Nutzdaten, auf_empfaenger: str) -> None:
    if not nutz.kostentraeger:
        b.add(WARNUNG, tr("No payer IK found in FKT — delivery route cannot be determined."))
        return
    stellen: Dict[str, List[str]] = {}
    for kt in nutz.kostentraeger:
        stelle, weg = datenannahmestelle(kt)
        b.versand.extend(_versand_zeilen(kt, stelle, weg))
        if stelle.get("ik"):
            stellen.setdefault(stelle["ik"], []).append(kt)

    if not stellen:
        b.add(WARNUNG, tr("Data receiving office unknown according to the payer file."))
        return
    if len(stellen) > 1:
        b.add(FEHLER, tr(
            "The file contains invoices for different data receiving offices: {liste}. A separate delivery is needed per receiving office."
        ).format(liste=", ".join(codelisten.describe_ik(ik) for ik in stellen)))
        return
    soll = next(iter(stellen))
    pruefen = {"Auftragssatz": auf_empfaenger, "UNB": nutz.unb_empfaenger}
    abweichend = [wo for wo, ik in pruefen.items() if ik != soll]
    if not abweichend:
        b.add(OK, tr("Recipient is the data receiving office according to the payer file."))
    else:
        b.add(FEHLER, tr(
            "Recipient ({liste}: {v2}) is not the data receiving office according to the payer file ({v3}). If the payer file is outdated, compare with the current version."
        ).format(liste=' / '.join(abweichend), v2=codelisten.describe_ik(pruefen[abweichend[0]]), v3=codelisten.describe_ik(soll)))


def pruefe(pfad: Path) -> Bericht:
    """
    Prüft einen Auftragssatz. `pfad` darf die .auf-Datei oder die
    Nutzdatendatei sein; die jeweils andere wird daneben gesucht.
    """
    pfad = Path(pfad)
    if pfad.suffix.lower() == ".auf":
        auf_pfad, nutz_pfad = pfad, finde_nutzdatei(pfad)
    else:
        auf_pfad, nutz_pfad = finde_auftragssatz(pfad), pfad
        if auf_pfad is None:
            b = Bericht(auf_pfad=Path(str(pfad) + ".auf"), nutz_pfad=pfad)
            b.add(WARNUNG, tr("No order record {name}.auf found next to the file.").format(name=pfad.name))
            return b

    b = Bericht(auf_pfad=auf_pfad, nutz_pfad=nutz_pfad)
    roh = auf_pfad.read_bytes()
    b.felder = lese_felder(roh)
    f = b.felder

    # Aufbau
    verlaesslich = len(roh) == SATZLAENGE
    if not verlaesslich:
        extra = ""
        if roh.endswith((b"\r\n", b"\n")) and len(roh.rstrip(b"\r\n")) == SATZLAENGE:
            extra = tr(" There is a line break at the end that does not belong there.")
        b.add(FEHLER, tr(
            "Order record has {n_roh} instead of {SATZLAENGE} characters — the fields after the deviation are shifted and not reliable below.{extra}"
        ).format(n_roh=len(roh), SATZLAENGE=SATZLAENGE, extra=extra))
    else:
        b.add(OK, tr("Length {SATZLAENGE} characters.").format(SATZLAENGE=SATZLAENGE))
    if f["kennung"] != "500000" or _zahl(f["laenge"]) != SATZLAENGE:
        b.add(FEHLER, tr(
            "Header of the order record invalid (identifier {kennung!r}, length {laenge!r})."
        ).format(kennung=f['kennung'], laenge=f['laenge']))
    zs = f["zeichensatz"].strip()
    if verlaesslich and zs != "I1":
        b.add(HINWEIS, tr("Character set {v2} — ESOL files are ISO-8859-1 (I1).").format(v2=_code(zs, _ZEICHENSATZ)))
    if f["fehler_nummer"].strip("0 "):
        b.add(WARNUNG, tr("An error number is entered in the order record: {v2}.").format(v2=f['fehler_nummer'].strip()))

    if nutz_pfad is None:
        b.add(WARNUNG, tr(
            "Payload file {name} not found — only the order record was checked."
        ).format(name=auf_pfad.with_suffix('').name))
        return b

    try:
        nutz = _lese_nutzdaten(nutz_pfad)
    except (OSError, ValueError) as exc:
        b.add(FEHLER, tr("Payload file not readable: {exc}").format(exc=exc))
        return b

    if not verlaesslich:
        # Verschobene Felder würden nur Folgefehler erzeugen. Der Versandweg
        # kommt aus der Nutzdatendatei und ist trotzdem verlässlich.
        _pruefe_routing(b, nutz, f["empfaenger_physisch"].strip())
        return b

    if f["dateiname"].strip() == nutz_pfad.name:
        b.add(OK, tr("File name matches."))
    else:
        b.add(FEHLER, tr("File name in the order record ({v2!r}) does not match the file {name}.").format(v2=f['dateiname'].strip(), name=nutz_pfad.name))
    if f["logischer_name"].strip() == nutz.logischer_name:
        b.add(OK, tr("Logical file name matches the UNB."))
    else:
        b.add(FEHLER, tr(
            "Logical file name in the order record ({v2!r}) does not match the UNB ({logischer_name!r})."
        ).format(v2=f['logischer_name'].strip(), logischer_name=nutz.logischer_name))

    _pruefe_groesse(b, nutz, nutz_pfad)
    empfaenger = _pruefe_ik(b, nutz)
    _pruefe_routing(b, nutz, empfaenger[0])
    return b


# ---------------------------------------------------------------------------
# Ausgabe
# ---------------------------------------------------------------------------

_BESCHRIFTUNG = {name: text for name, _, _, text in FELDER}


def bericht_text(b: Bericht) -> str:
    zeilen = [tr("Order record: {name}").format(name=b.auf_pfad.name)]
    if b.felder:
        zeilen.append("")
        breite = max(len(_BESCHRIFTUNG[n]) for n in ANZEIGE) + 1
        for name in ANZEIGE:
            zeilen.append(f"  {(_BESCHRIFTUNG[name] + ':').ljust(breite)} "
                          f"{klartext(name, b.felder[name])}")
    zeilen.append("")
    zeilen.append(tr("Check:"))
    for befund in b.befunde:
        zeilen.append(f"  {tr(befund.stufe):<8}{befund.text}")
    if b.versand:
        zeilen.append("")
        zeilen.append(tr("Delivery according to the payer file:"))
        zeilen.extend(f"  {z}" for z in b.versand)
    return "\n".join(zeilen) + "\n"
