"""
Verordnungs-Auswertung — bereitet die in einer ESOL-Datei enthaltenen Verordnungen
(INV-Blöcke mit ZHE / DIA / SKZ / URI / EHE) für die Anzeige auf.

Kernpunkte:
  * ZHE wird vollständig ausgewertet (17 Felder statt bisher nur dem Zuzahlungskennzeichen).
  * Klartexte kommen aus data/codelisten.json (eigene Pflege, Vorrang) und
    data/heilmittelpreise.json (GKV-Stammdatei) — es wird nichts geraten.
  * Feldnamen für beliebige Segmente kommen aus der vorhandenen SchemaRegistry,
    damit der Rezept-Baum jedes Segment benennen kann, ohne dass hier eine
    zweite Feldliste gepflegt werden muss.
  * Behandlungspositionen werden zu Leistungsgruppen zusammengefasst
    (Anzahl Termine, Zeitraum von–bis, Summen) und behalten die Einzeltermine
    als Unterliste.
"""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional, Tuple

from py_esol.core import code_lists as codelisten
from py_esol.schema.schema import SchemaFactory
from py_esol.i18n import tr

# ---------------------------------------------------------------------------
# Feldpositionen des ZHE-Segments (0-basiert, nach dem Tag) gemäß
# Technische Anlage 1, Segment ZHE — deckungsgleich mit schema/schema.py.
# ---------------------------------------------------------------------------
ZHE_BSNR = 0
ZHE_LANR = 1
ZHE_VERORDNUNGSDATUM = 2
ZHE_ZUZAHLUNGSKZ = 3
ZHE_DIAGNOSEGRUPPE = 4
ZHE_VERORDNUNGSART = 5
ZHE_VERORDNUNGSBESONDERHEITEN = 6
ZHE_UNFALLKENNZEICHEN = 7
ZHE_BVG = 8
ZHE_BEHANDLUNGSBEGINN = 9  # laut TA1 entfallen, immer leer
ZHE_THERAPIEBERICHT = 10
ZHE_HAUSBESUCH = 11
ZHE_LEITSYMPTOMATIK = 12
ZHE_IND_LEITSYMPTOMATIK = 13
ZHE_DRINGLICH = 14
ZHE_HEILMITTELBEREICH = 15
ZHE_THERAPIEFREQUENZ = 16

# Positionen der Leitsymptomatik-Stellen. Stelle 4 = patientenindividuelle
# Leitsymptomatik; das bestätigt auch rules/level3/zhe_content_rule.py (1.3.9.8).
LEITSYMPTOMATIK_STELLEN = ("a", "b", "c", tr("X (patientenindividuell)"))
LEITSYMPTOMATIK_INDIVIDUELL = "9999"

# Segmente, die eine Verordnung beschreiben (Zusatzinfo je Leistungsbereich).
VERORDNUNGS_SEGMENTE = ("ZHE", "ZHI", "ZHK", "ZHH", "ZKT", "ZHB", "ZSP", "ZUZ", "ZUV")

# Leistungs-/Positionssegmente je Leistungsbereich.
POSITIONS_SEGMENTE = ("EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP", "EHH", "EHP")

_registry = None


def _schema_registry():
    global _registry
    if _registry is None:
        _registry = SchemaFactory.create()
    return _registry


# ---------------------------------------------------------------------------
# Formatierungshilfen
# ---------------------------------------------------------------------------

def fmt_datum(value: Any) -> str:
    """JJJJMMTT -> TT.MM.JJJJ; leere/abweichende Werte bleiben unverändert."""
    s = "" if value is None else str(value).strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[6:8]}.{s[4:6]}.{s[0:4]}"
    return s


def fmt_betrag(value: Any) -> str:
    """Zahl -> '1.234,56 €' mit deutschem Tausender- und Dezimaltrennzeichen."""
    try:
        num = float(str(value).replace(",", ".")) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return str(value)
    return f"{num:,.2f} €".replace(",", "~").replace(".", ",").replace("~", ".")


def fmt_menge(value: Any) -> str:
    try:
        num = float(str(value).replace(",", ".")) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return str(value)
    return f"{num:g}".replace(".", ",")


def _as_text(value: Any) -> str:
    """Ein Feld aus parse_segment_fields kann str oder Liste (Composite) sein."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ":".join(str(v) for v in value)
    return str(value).strip()


def _to_date(value: Any) -> Optional[datetime.date]:
    s = "" if value is None else str(value).strip()
    if len(s) == 8 and s.isdigit():
        try:
            return datetime.date(int(s[0:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    return None


def _split_leistungserbringergruppe(value: Any) -> Tuple[str, str]:
    """Composite 'Abrechnungscode:Tarifkennzeichen' -> ('26', '00501')."""
    if isinstance(value, list):
        parts = [str(v).strip() for v in value]
    else:
        parts = [p.strip() for p in _as_text(value).split(":")]
    abr = parts[0] if parts else ""
    tarif = parts[1] if len(parts) > 1 else ""
    return abr, tarif


# ---------------------------------------------------------------------------
# Generische, schema-gestützte Feldbenennung (für den Rezept-Baum)
# ---------------------------------------------------------------------------

def _segment_definition(tag: str, message_type: Optional[str] = None):
    """
    Felddefinition eines Segments. Manche Segmente (FKT) sind nur kontextspezifisch
    registriert — dann werden die bekannten Kontexte nachgeschlagen.
    """
    try:
        reg = _schema_registry()
    except Exception:
        return None
    for ctx in (message_type, None, "SLLA", "SLGA"):
        try:
            definition = reg.get(tag, ctx) if ctx else reg.get(tag)
        except Exception:
            definition = None
        if definition is not None:
            return definition
    return None


def segment_field_rows(tag: str, fields: List[Any], skip_empty: bool = True,
                       message_type: Optional[str] = None) -> List[Dict[str, str]]:
    """
    Liefert je Segmentfeld eine Zeile {'name', 'value', 'index'} mit dem
    Feldnamen aus der SchemaRegistry. Unbekannte Felder erhalten 'Feld <n>'.
    """
    definition = _segment_definition(tag, message_type)

    rows: List[Dict[str, str]] = []
    for idx, raw in enumerate(fields):
        value = _as_text(raw)
        if skip_empty and not value:
            continue

        name = tr("Feld {v2}").format(v2=idx + 1)
        fdef = definition.get_field(idx) if definition else None
        if fdef and fdef.get("name"):
            name = str(fdef["name"])

        # Composite-Felder in ihre Bestandteile aufschlüsseln
        if fdef and fdef.get("composite") and isinstance(fdef["composite"], list):
            parts = raw if isinstance(raw, list) else value.split(":")
            labels = []
            for c_idx, c_def in enumerate(fdef["composite"]):
                c_val = str(parts[c_idx]).strip() if c_idx < len(parts) else ""
                if c_val or not skip_empty:
                    labels.append(f"{c_def.get('name', f'Teil {c_idx + 1}')}: {c_val}")
            if labels:
                rows.append({"index": str(idx + 1), "name": name, "value": " | ".join(labels)})
                continue

        rows.append({"index": str(idx + 1), "name": name, "value": value})

    return rows


# ---------------------------------------------------------------------------
# ZHE-Auswertung
# ---------------------------------------------------------------------------

def decode_leitsymptomatik(value: Any) -> Dict[str, Any]:
    """
    Zerlegt das 4-stellige Leitsymptomatik-Feld in seine gesetzten Stellen.
    '9999' bedeutet: ausschließlich patientenindividuelle Leitsymptomatik.
    """
    raw = _as_text(value)
    result: Dict[str, Any] = {
        "raw": raw,
        "individuell": False,
        "stellen": [],
        "text": "—",
        "valide": True,
    }
    if not raw:
        result["valide"] = False
        return result

    if raw == LEITSYMPTOMATIK_INDIVIDUELL:
        result["individuell"] = True
        result["text"] = tr("9999 — patientenindividuelle Leitsymptomatik")
        return result

    if len(raw) != 4 or any(ch not in "01" for ch in raw):
        result["valide"] = False
        result["text"] = tr("{raw} (ungültig — erwartet 4 Stellen aus 0/1 oder 9999)").format(raw=raw)
        return result

    gesetzt = [LEITSYMPTOMATIK_STELLEN[i] for i, ch in enumerate(raw) if ch == "1"]
    result["stellen"] = gesetzt
    result["individuell"] = raw[3] == "1"
    result["text"] = f"{raw} — " + (", ".join(gesetzt) if gesetzt else tr("keine Stelle gesetzt"))
    return result


def decode_zhe(fields: List[Any]) -> Dict[str, Any]:
    """
    Wertet ein ZHE-Segment vollständig aus. Rohwerte bleiben erhalten ('*_raw'),
    dazu kommen anzeigefertige Klartexte ('*_text') aus den Codelisten.
    """
    def g(idx: int) -> str:
        return _as_text(fields[idx]) if len(fields) > idx else ""

    zhe: Dict[str, Any] = {
        # Rohfelder mitführen, damit die Klartexte nach dem Neuladen der
        # Codelisten ohne erneutes Parsen der Datei aufgelöst werden können.
        "rohfelder": [_as_text(f) for f in fields],
        "bsnr": g(ZHE_BSNR),
        "lanr": g(ZHE_LANR),
        "verordnungsdatum": g(ZHE_VERORDNUNGSDATUM),
        "zuzahlungskennzeichen": g(ZHE_ZUZAHLUNGSKZ),
        "diagnosegruppe": g(ZHE_DIAGNOSEGRUPPE),
        "verordnungsart": g(ZHE_VERORDNUNGSART),
        "verordnungsbesonderheiten": g(ZHE_VERORDNUNGSBESONDERHEITEN),
        "unfallkennzeichen": g(ZHE_UNFALLKENNZEICHEN),
        "bvg": g(ZHE_BVG),
        "behandlungsbeginn": g(ZHE_BEHANDLUNGSBEGINN),
        "therapiebericht": g(ZHE_THERAPIEBERICHT),
        "hausbesuch": g(ZHE_HAUSBESUCH),
        "leitsymptomatik": g(ZHE_LEITSYMPTOMATIK),
        "ind_leitsymptomatik": g(ZHE_IND_LEITSYMPTOMATIK),
        "dringlich": g(ZHE_DRINGLICH),
        "heilmittelbereich": g(ZHE_HEILMITTELBEREICH),
        "therapiefrequenz": g(ZHE_THERAPIEFREQUENZ),
    }

    zhe["verordnungsdatum_text"] = fmt_datum(zhe["verordnungsdatum"]) or "—"
    zhe["arzt_text"] = _arzt_text(zhe["bsnr"], zhe["lanr"])

    zhe["zuzahlungskennzeichen_text"] = codelisten.describe(
        "zuzahlungskennzeichen", zhe["zuzahlungskennzeichen"]
    )
    # describe_diagnosegruppe ergänzt den Heilmittelbereich aus der
    # KBV-Heilmittelstammdatei: 'EN3 — Periphere Nervenläsionen [Ergotherapie]'.
    # Damit ist auf einen Blick klar, ob Diagnosegruppe und Abrechnungscode
    # überhaupt zueinander passen.
    zhe["diagnosegruppe_text"] = codelisten.describe_diagnosegruppe(zhe["diagnosegruppe"])
    zhe["diagnosegruppe_bereich"] = codelisten.diagnosegruppe_info(
        zhe["diagnosegruppe"]
    ).get("bereich", "")
    zhe["verordnungsart_text"] = codelisten.describe("verordnungsart", zhe["verordnungsart"])
    zhe["verordnungsbesonderheiten_text"] = codelisten.describe(
        "verordnungsbesonderheiten", zhe["verordnungsbesonderheiten"], leer_text=tr("keine")
    )
    zhe["unfallkennzeichen_text"] = codelisten.describe(
        "unfallkennzeichen", zhe["unfallkennzeichen"], leer_text=tr("kein Unfall")
    )
    zhe["bvg_text"] = codelisten.describe("bvg_sonstiges_ser", zhe["bvg"], leer_text="—")
    zhe["therapiebericht_text"] = codelisten.describe(
        "therapiebericht", zhe["therapiebericht"], leer_text=tr("nicht angegeben")
    )
    zhe["hausbesuch_text"] = codelisten.describe(
        "hausbesuch", zhe["hausbesuch"], leer_text=tr("nicht angegeben")
    )
    zhe["dringlich_text"] = codelisten.describe(
        "dringlicher_behandlungsbedarf", zhe["dringlich"], leer_text=tr("nicht angegeben")
    )
    zhe["heilmittelbereich_text"] = codelisten.describe(
        "heilmittelbereich", zhe["heilmittelbereich"]
    )
    zhe["therapiefrequenz_text"] = codelisten.describe(
        "therapiefrequenz", zhe["therapiefrequenz"]
    )

    zhe["leitsymptomatik_decoded"] = decode_leitsymptomatik(zhe["leitsymptomatik"])
    zhe["leitsymptomatik_text"] = zhe["leitsymptomatik_decoded"]["text"]

    return zhe


def _arzt_text(bsnr: str, lanr: str) -> str:
    parts = []
    if bsnr:
        parts.append(f"BSNR {bsnr}")
    if lanr:
        parts.append(f"LANR {lanr}")
    return " · ".join(parts) if parts else "—"


def leeres_zhe() -> Dict[str, Any]:
    """Platzhalter-Verordnungsdaten, wenn ein Beleg kein ZHE-Segment enthält."""
    zhe = decode_zhe([])
    zhe["fehlt"] = True
    return zhe


# ---------------------------------------------------------------------------
# Positionen gruppieren
# ---------------------------------------------------------------------------

def gruppiere_positionen(positions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Fasst Behandlungspositionen zu Leistungsgruppen zusammen (Segmenttyp +
    Abrechnungscode/Tarifkennzeichen + Positionsnummer + Einzelbetrag).

    Je Gruppe: Anzahl Termine, Summe Menge, Summe Betrag, Summe Zuzahlung,
    Behandlungszeitraum von–bis sowie die Einzeltermine unter 'termine'.
    """
    gruppen: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    reihenfolge: List[Tuple[str, ...]] = []

    for pos in positions:
        tag = str(pos.get("tag", ""))
        code = str(pos.get("code", ""))
        abr = str(pos.get("abr_code", ""))
        tarif = str(pos.get("tarif_kz", ""))
        try:
            einzel = round(float(pos.get("einzelbetrag", 0.0) or 0.0), 2)
        except (TypeError, ValueError):
            einzel = 0.0

        key = (tag, abr, tarif, code, f"{einzel:.2f}")
        if key not in gruppen:
            reihenfolge.append(key)
            info = codelisten.position_info(code, abr)
            gruppen[key] = {
                "tag": tag,
                "abr_code": abr,
                "tarif_kz": tarif,
                "code": code,
                "code_text": codelisten.describe_position(code, abr),
                "code_klartext": info.get("bezeichnung", ""),
                # Herkunft und Rechtsgrundlage: 'codelisten' = eigene Pflege,
                # 'hmp' = GKV-Heilmittelpreisstammdatei. grundlage unterscheidet
                # Regelversorgung (§ 125) von Blankoversorgung (§ 125a) und ist
                # damit eine Gegenprobe zur Verordnungsart im ZHE.
                "code_quelle": info.get("quelle", ""),
                "code_grundlage": info.get("grundlage", ""),
                "code_bereich": info.get("bereich", ""),
                "einzelbetrag": einzel,
                "termine": [],
                "anzahl_termine": 0,
                "menge_gesamt": 0.0,
                "betrag_gesamt": 0.0,
                "zuzahlung_gesamt": 0.0,
                "datum_von": "",
                "datum_bis": "",
            }

        g = gruppen[key]
        try:
            menge = float(pos.get("anzahl", 0.0) or 0.0)
        except (TypeError, ValueError):
            menge = 0.0

        g["termine"].append(pos)
        g["anzahl_termine"] += 1
        g["menge_gesamt"] = round(g["menge_gesamt"] + menge, 2)
        g["betrag_gesamt"] = round(g["betrag_gesamt"] + float(pos.get("gesamtbetrag", 0.0) or 0.0), 2)
        g["zuzahlung_gesamt"] = round(
            g["zuzahlung_gesamt"] + float(pos.get("zuzahlung_gesamt", pos.get("zuzahlung", 0.0)) or 0.0), 2
        )

        datum = str(pos.get("datum", "") or "")
        if datum:
            if not g["datum_von"] or datum < g["datum_von"]:
                g["datum_von"] = datum
            if not g["datum_bis"] or datum > g["datum_bis"]:
                g["datum_bis"] = datum

    ergebnis = []
    for key in reihenfolge:
        g = gruppen[key]
        g["termine"].sort(key=lambda p: str(p.get("datum", "")))
        g["zeitraum_text"] = zeitraum_text(g["datum_von"], g["datum_bis"])
        ergebnis.append(g)

    # Sortierung: nach erstem Behandlungsdatum, dann nach Positionsnummer
    ergebnis.sort(key=lambda g: (g["datum_von"] or "99999999", g["code"]))
    return ergebnis


def grundlage_text(grundlage: str) -> str:
    """'125' / '125a' -> anzeigefertiger Paragrafenhinweis."""
    if grundlage == "125a":
        return "§ 125a (Blankoversorgung)"
    if grundlage == "125":
        return "§ 125 (Regelversorgung)"
    return ""


def grundlage_zusatz(bezeichnung: str, grundlage: str) -> str:
    """
    Paragrafenhinweis nur, wenn er etwas beiträgt.

    Die Bezeichnungen der § 125a-Positionen tragen den Paragrafen schon im Text
    ("... zum Vertrag nach § 125a SGB V"). Bei den § 125-Positionen fehlt er —
    dort ist der Hinweis die einzige Stelle, an der Regel- von Blankoversorgung
    zu unterscheiden ist.
    """
    if not grundlage:
        return ""
    # Leerzeichen vereinheitlichen: die Quelldatei setzt teils ein geschütztes
    # Leerzeichen hinter das Paragrafenzeichen.
    text = " ".join((bezeichnung or "").replace("\u00a0", " ").split())
    if f"§ {grundlage}" in text or f"§{grundlage}" in text:
        return ""
    return grundlage_text(grundlage)


def leistungserbringergruppe(abr_code: Any, tarif_kz: Any) -> Dict[str, str]:
    """
    Zerlegt die Leistungserbringergruppe in ihre Bestandteile und schlägt die
    Klartexte nach.

    Aufbau nach Anlage 3 zu TP 5, Abschnitt 8.1.5 — insgesamt 7 Stellen:
      1.-2. Stelle  Abrechnungscode          (z. B. 26 = Ergotherapeut)
      3.-7. Stelle  Tarifkennzeichen, davon
                    1.-2. Stelle  Tarifbereich  (z. B. 00 = bundeseinheitlich)
                    3.-5. Stelle  Sondertarif

    Die 3.-5. Stelle (Sondertarif) ist in Anlage 3 nicht als Einzelschlüssel,
    sondern in Bereichen definiert. codelisten.sondertarif_bereich() löst sie
    auf, ein Wert wie '501' bekommt dadurch den Text der Anlage
    ("Sondertarifvereinbarung zwischen Leistungserbringern und Kostenträgern")
    statt gar keinen. Ein Eintrag in codelisten.json hat Vorrang.

    Rückgabe (alle Werte anzeigefertig, leere Bestandteile bleiben ''):
      abr_code, abr_text, tarif_kz, tarifbereich, tarifbereich_text,
      sondertarif, sondertarif_text, text
    """
    abr = _as_text(abr_code)
    tarif = _as_text(tarif_kz)

    bereich = tarif[:2] if len(tarif) >= 2 else ""
    sonder = tarif[2:5] if len(tarif) >= 3 else ""

    abr_text = codelisten.lookup("abrechnungscode", abr)
    bereich_text = codelisten.lookup("tarifbereich", bereich)
    sonder_text = codelisten.lookup("sondertarif", sonder)

    teile = []
    if abr:
        teile.append(f"{abr} — {abr_text}" if abr_text else f"{abr} ({codelisten.KEIN_KLARTEXT})")
    if bereich:
        teile.append(
            f"Tarifbereich {bereich} — {bereich_text}" if bereich_text
            else f"Tarifbereich {bereich}"
        )
    if sonder:
        teile.append(
            f"Sondertarif {sonder} — {sonder_text}" if sonder_text
            else f"Sondertarif {sonder}"
        )

    return {
        "abr_code": abr,
        "abr_text": abr_text,
        "tarif_kz": tarif,
        "tarifbereich": bereich,
        "tarifbereich_text": bereich_text,
        "sondertarif": sonder,
        "sondertarif_text": sonder_text,
        "text": "   ·   ".join(teile),
    }


def zeitraum_text(von: str, bis: str) -> str:
    v, b = fmt_datum(von), fmt_datum(bis)
    if not v and not b:
        return "—"
    if v == b or not b:
        return v or b
    return f"{v} – {b}"


def behandlungsuebersicht(positions: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Kennzahlen über alle Behandlungspositionen eines Belegs:
    Anzahl Behandlungstage, Zeitraum, erste/letzte Behandlung.
    """
    daten = sorted({str(p.get("datum", "")) for p in positions if p.get("datum")})
    return {
        "anzahl_positionen": len(positions),
        "anzahl_behandlungstage": len(daten),
        "erste_behandlung": daten[0] if daten else "",
        "letzte_behandlung": daten[-1] if daten else "",
        "zeitraum_text": zeitraum_text(daten[0], daten[-1]) if daten else "—",
    }


# ---------------------------------------------------------------------------
# Plausibilitätshinweise zur Verordnung (ergänzen die Validierung, ersetzen sie nicht)
# ---------------------------------------------------------------------------

def pruefe_verordnung(beleg: Dict[str, Any]) -> List[Dict[str, str]]:
    """
    Liefert Hinweise, die für die Hotline direkt am Verordnungsblatt sichtbar sein
    sollen: fehlendes ZHE/DIA, Datumslogik, Zuzahlungs-Widersprüche, fehlende
    individuelle Leitsymptomatik. Jeweils {'stufe': 'fehler'|'warnung'|'info', 'text': ...}.
    """
    hinweise: List[Dict[str, str]] = []
    zhe: Dict[str, Any] = beleg.get("verordnung") or {}
    positions: List[Dict[str, Any]] = beleg.get("positions") or []

    if zhe.get("fehlt"):
        hinweise.append({
            "stufe": "fehler",
            "text": tr(
                "Kein ZHE-Segment im Beleg — es liegen keine Verordnungsdaten (Arzt, "
                "Verordnungsdatum, Diagnosegruppe) vor."
            ),
        })
        return hinweise

    # Verordnungsdatum vs. Behandlungsdaten
    vo_datum = _to_date(zhe.get("verordnungsdatum"))
    behandlungsdaten = sorted(
        d for d in (_to_date(p.get("datum")) for p in positions) if d is not None
    )
    if vo_datum and behandlungsdaten:
        if behandlungsdaten[0] < vo_datum:
            hinweise.append({
                "stufe": "fehler",
                "text": tr(
                    "Erste Behandlung ({v2:%d.%m.%Y}) liegt VOR dem Verordnungsdatum "
                    "({vo_datum:%d.%m.%Y})."
                ).format(v2=behandlungsdaten[0], vo_datum=vo_datum),
            })
        spanne = (behandlungsdaten[-1] - vo_datum).days
        if spanne > 365:
            hinweise.append({
                "stufe": "warnung",
                "text": tr(
                    "Letzte Behandlung liegt {spanne} Tage nach dem Verordnungsdatum — "
                    "Gültigkeit der Verordnung prüfen."
                ).format(spanne=spanne),
            })
    if vo_datum and vo_datum > datetime.date.today():
        hinweise.append({
            "stufe": "fehler",
            "text": tr("Verordnungsdatum ({vo_datum:%d.%m.%Y}) liegt in der Zukunft.").format(vo_datum=vo_datum),
        })

    # Pflichtfelder der Verordnung
    for feld, bez in (
        ("bsnr", tr("Betriebsstättennummer (BSNR)")),
        ("lanr", tr("Lebenslange Arztnummer (LANR)")),
        ("verordnungsdatum", tr("Verordnungsdatum")),
        ("diagnosegruppe", tr("Diagnosegruppe")),
        ("verordnungsart", tr("Verordnungsart")),
    ):
        if not zhe.get(feld):
            hinweise.append({"stufe": "fehler", "text": tr("{bez} fehlt im ZHE-Segment.").format(bez=bez)})

    # Leitsymptomatik
    ls = zhe.get("leitsymptomatik_decoded") or {}
    if not ls.get("raw"):
        hinweise.append({"stufe": "warnung", "text": tr("Leitsymptomatik ist nicht angegeben.")})
    elif not ls.get("valide"):
        hinweise.append({"stufe": "fehler", "text": tr("Leitsymptomatik {raw} ist ungültig.").format(raw=ls.get('raw'))})
    elif (ls.get("individuell") or ls.get("raw") == "0000") and not zhe.get("ind_leitsymptomatik"):
        hinweise.append({
            "stufe": "warnung",
            "text": tr("Patientenindividuelle Leitsymptomatik ist gesetzt, der Freitext dazu fehlt."),
        })

    # Diagnosen
    if not beleg.get("diagnosen"):
        hinweise.append({
            "stufe": "fehler",
            "text": tr("Kein DIA-Segment — bei Heilmitteln ist mindestens eine Diagnose erforderlich."),
        })

    # Zuzahlung vs. Zuzahlungskennzeichen
    zkz = str(zhe.get("zuzahlungskennzeichen", ""))
    try:
        zuz_summe = float(beleg.get("total_zuzahlung", 0.0) or 0.0)
    except (TypeError, ValueError):
        zuz_summe = 0.0
    if zkz == "1" and zuz_summe > 0:
        hinweise.append({
            "stufe": "fehler",
            "text": tr(
                "Zuzahlungskennzeichen 1 (befreit), es sind aber {v2} Zuzahlung "
                "berechnet."
            ).format(v2=fmt_betrag(zuz_summe)),
        })
    if zkz == "3" and zuz_summe <= 0:
        hinweise.append({
            "stufe": "warnung",
            "text": tr(
                "Zuzahlungskennzeichen 3 (zuzahlungspflichtig), es ist aber keine "
                "Zuzahlung ausgewiesen."
            ),
        })

    # Hausbesuch verordnet, aber keine Hausbesuchsposition erkennbar
    if str(zhe.get("hausbesuch", "")) == "1" and not any(
        p.get("tag") in ("ENF", "EHB") for p in positions
    ):
        hinweise.append({
            "stufe": "info",
            "text": tr(
                "Hausbesuch ist verordnet. Ob eine passende Hausbesuchsposition "
                "abgerechnet wurde, ist über die Positionsnummer zu prüfen."
            ),
        })

    return hinweise


# ---------------------------------------------------------------------------
# Kompakte Textausgabe (Ticket / Bericht)
# ---------------------------------------------------------------------------

def verordnung_textzeilen(beleg: Dict[str, Any]) -> List[str]:
    """Mehrzeilige Klartext-Zusammenfassung der Verordnung für Tickets und Berichte."""
    zhe = beleg.get("verordnung") or {}
    if zhe.get("fehlt"):
        return [tr("Verordnung: keine Verordnungsdaten (ZHE-Segment fehlt)")]

    diagnosen = beleg.get("diagnosen") or []
    dia_text = "; ".join(
        d["code"] + (f" ({d['text']})" if d.get("text") else "") for d in diagnosen
    ) or "—"

    uebersicht = beleg.get("behandlung") or {}
    leg = leistungserbringergruppe(
        beleg.get("abrechnungscode"),
        next((str(g.get("tarif_kz") or "")
              for g in (beleg.get("positionsgruppen") or []) if g.get("tarif_kz")), ""),
    )

    lines = [
        tr("Verordnung vom:      {verordnungsdatum_text}").format(verordnungsdatum_text=zhe.get('verordnungsdatum_text', '—')),
        tr("Verordnender Arzt:   {arzt_text}").format(arzt_text=zhe.get('arzt_text', '—')),
        tr("Verordnungsart:      {verordnungsart_text}").format(verordnungsart_text=zhe.get('verordnungsart_text', '—')),
        tr("Diagnosegruppe:      {diagnosegruppe_text}").format(diagnosegruppe_text=zhe.get('diagnosegruppe_text', '—')),
        tr("Leitsymptomatik:     {leitsymptomatik_text}").format(leitsymptomatik_text=zhe.get('leitsymptomatik_text', '—')),
    ]
    if zhe.get("ind_leitsymptomatik"):
        lines.append(tr("  individuell:       {ind_leitsymptomatik}").format(ind_leitsymptomatik=zhe['ind_leitsymptomatik']))
    lines += [
        tr("ICD-10 Diagnose(n):  {dia_text}").format(dia_text=dia_text),
        tr("Therapiefrequenz:    {therapiefrequenz_text}").format(therapiefrequenz_text=zhe.get('therapiefrequenz_text', '—')),
        tr("Therapiebericht:     {therapiebericht_text}").format(therapiebericht_text=zhe.get('therapiebericht_text', '—')),
        tr("Hausbesuch:          {hausbesuch_text}").format(hausbesuch_text=zhe.get('hausbesuch_text', '—')),
        tr("Dringlichkeit:       {dringlich_text}").format(dringlich_text=zhe.get('dringlich_text', '—')),
        tr("Zuzahlungsstatus:    {zuzahlungskennzeichen_text}").format(zuzahlungskennzeichen_text=zhe.get('zuzahlungskennzeichen_text', '—')),
        tr(
            "Behandlungszeitraum: {zeitraum_text} ({anzahl_behandlungstage} "
            "Behandlungstage)"
        ).format(zeitraum_text=uebersicht.get('zeitraum_text', '—'), anzahl_behandlungstage=uebersicht.get('anzahl_behandlungstage', 0)),
    ]

    if leg["text"]:
        lines.append(tr("Leistungsgruppe:     {text}").format(text=leg['text']))

    # Kostenträger im Klartext samt Datenannahmestelle — in der Hotline ist die
    # Frage "wohin muss die Datei" so häufig wie "was bedeutet dieser Code".
    for schluessel, beschriftung in (("kostentraeger_ik", tr("Kostenträger")),
                                     ("krankenkasse_ik", tr("Krankenkasse")),
                                     ("leistungserbringer_ik", tr("IK Leistungserbr."))):
        ik = str(beleg.get(schluessel) or "").strip()
        if not ik:
            continue
        if schluessel == "krankenkasse_ik" and ik == str(beleg.get("kostentraeger_ik") or ""):
            continue  # steht in den meisten Dateien identisch im FKT
        lines.append(f"{beschriftung + ':':20} {codelisten.describe_ik(ik)}")
        stelle = codelisten.annahmestelle(ik, "dfu")
        # Nur nennen, wenn die Annahmestelle eine andere Stelle ist — viele
        # Kassen nehmen selbst an, dann ist die Zeile reine Wiederholung.
        if stelle.get("ik") and stelle["ik"] != ik:
            lines.append(tr("  Annahmestelle:     {v2}").format(v2=codelisten.describe_ik(stelle['ik'])))

    # Verordnungsbedarf je Diagnose (Anlage 2 / Anlage 3 der Heilmittel-Richtlinie)
    for d in diagnosen:
        code = str(d.get("code") or "")
        zeilen = codelisten.verordnungsbedarf_zeilen(code)
        if not zeilen:
            continue
        lines.append(tr("Verordnungsbedarf:   {code}: {v2}").format(code=code, v2=zeilen[0]))
        for zeile in zeilen[1:]:
            lines.append(f"                       {zeile}")

    if beleg.get("genehmigung"):
        for skz in beleg["genehmigung"]:
            lines.append(
                tr("Genehmigung:         {kennzeichen} vom {v2} (Art {v3})").format(kennzeichen=skz.get('kennzeichen', '—'), v2=fmt_datum(skz.get('datum')), v3=skz.get('art') or '—')
            )
    if beleg.get("ursprungsrechnung"):
        for uri in beleg["ursprungsrechnung"]:
            lines.append(tr("Ursprungsrechnung:   {uri}").format(uri=uri))

    return lines
