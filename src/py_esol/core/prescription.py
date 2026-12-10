"""Prescription evaluation — prepares prescriptions contained in an ESOL file
(INV blocks with ZHE / DIA / SKZ / URI / EHE) for display.

Key points:
  * ZHE is evaluated in full (all 17 fields rather than just the co-payment indicator).
  * Plain-text descriptions come from ``data/codelisten.json`` (manual overrides,
    highest priority) and ``data/heilmittelpreise.json`` (GKV master file) — nothing is guessed.
  * Field names for arbitrary segments come from ``SchemaRegistry`` so the
    recipe tree can label any segment without maintaining a second field list.
  * Treatment items are grouped by service type (appointment count, date range,
    totals) while retaining individual appointments as a sub-list.
"""

from __future__ import annotations

import datetime
from typing import Any

from py_esol.core import code_lists
from py_esol.i18n import tr
from py_esol.schema.schema import SchemaFactory, SchemaRegistry, SegmentDefinition

# ---------------------------------------------------------------------------
# Field positions of the ZHE segment (0-based, after tag) per
# Technical Annex 1, ZHE segment — aligned with schema/schema.py.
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
ZHE_BEHANDLUNGSBEGINN = 9  # Dropped per TA1, always empty
ZHE_THERAPIEBERICHT = 10
ZHE_HAUSBESUCH = 11
ZHE_LEITSYMPTOMATIK = 12
ZHE_IND_LEITSYMPTOMATIK = 13
ZHE_DRINGLICH = 14
ZHE_HEILMITTELBEREICH = 15
ZHE_THERAPIEFREQUENZ = 16

# Leading-symptom bit positions. Position 4 = patient-specific leading
# symptoms, also confirmed by rules/level3/zhe_content_rule.py (1.3.9.8).
LEITSYMPTOMATIK_STELLEN = ("a", "b", "c", tr("X (patient-specific)"))
LEITSYMPTOMATIK_INDIVIDUELL = "9999"

# Segments describing a prescription (supplementary info per service area).
VERORDNUNGS_SEGMENTE = ("ZHE", "ZHI", "ZHK", "ZHH", "ZKT", "ZHB", "ZSP", "ZUZ", "ZUV")

# Service/item segments per service area.
POSITIONS_SEGMENTE = ("EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP", "EHH", "EHP")

_registry: SchemaRegistry | None = None


def _schema_registry() -> SchemaRegistry:
    global _registry
    if _registry is None:
        _registry = SchemaFactory.create()
    return _registry


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def format_date(value: Any) -> str:
    """Format ``YYYYMMDD`` as ``DD.MM.YYYY``; empty/non-matching values pass through."""
    s = "" if value is None else str(value).strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[6:8]}.{s[4:6]}.{s[0:4]}"
    return s


def format_amount(value: Any) -> str:
    """Format numeric value as ``'1.234,56 €'`` with German separators."""
    try:
        num = float(str(value).replace(",", ".")) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return str(value)
    return f"{num:,.2f} €".replace(",", "~").replace(".", ",").replace("~", ".")


def format_quantity(value: Any) -> str:
    """Format quantity with German decimal comma and trimmed trailing zeros."""
    try:
        num = float(str(value).replace(",", ".")) if value not in (None, "") else 0.0
    except (TypeError, ValueError):
        return str(value)
    return f"{num:g}".replace(".", ",")


def _as_text(value: Any) -> str:
    """Convert a field from ``parse_segment_fields`` (``str`` or composite ``list``) to text."""
    if value is None:
        return ""
    if isinstance(value, list):
        return ":".join(str(v) for v in value)
    return str(value).strip()


def _to_date(value: Any) -> datetime.date | None:
    s = "" if value is None else str(value).strip()
    if len(s) == 8 and s.isdigit():
        try:
            return datetime.date(int(s[0:4]), int(s[4:6]), int(s[6:8]))
        except ValueError:
            return None
    return None


def _split_provider_group(value: Any) -> tuple[str, str]:
    """Split composite ``'billing_code:tariff_indicator'`` -> ``('26', '00501')``."""
    if isinstance(value, list):
        parts = [str(v).strip() for v in value]
    else:
        parts = [p.strip() for p in _as_text(value).split(":")]
    abr = parts[0] if parts else ""
    tariff = parts[1] if len(parts) > 1 else ""
    return abr, tariff


# ---------------------------------------------------------------------------
# Generic schema-backed field labeling (for the recipe tree)
# ---------------------------------------------------------------------------


def _segment_definition(tag: str, message_type: str | None = None) -> SegmentDefinition | None:
    """Look up a segment definition, falling back across known message contexts."""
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


def segment_field_rows(
    tag: str, fields: list[Any], skip_empty: bool = True, message_type: str | None = None
) -> list[dict[str, str]]:
    """Return ``{'index', 'name', 'value'}`` rows per segment field via SchemaRegistry.

    Args:
        tag: EDIFACT segment tag.
        fields: Parsed segment field values.
        skip_empty: Whether to omit empty fields.
        message_type: Optional EDIFACT message context (e.g. ``'SLLA'``).

    Returns:
        List of row dictionaries with 1-based ``index``, ``name``, and ``value``.
    """
    definition = _segment_definition(tag, message_type)

    rows: list[dict[str, str]] = []
    for idx, raw in enumerate(fields):
        value = _as_text(raw)
        if skip_empty and not value:
            continue

        name = tr("Field {v2}").format(v2=idx + 1)
        fdef = definition.get_field(idx) if definition else None
        if fdef and fdef.get("name"):
            name = str(fdef["name"])

        # Expand composite fields into their sub-components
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
# ZHE evaluation
# ---------------------------------------------------------------------------


def decode_leading_symptoms(value: Any) -> dict[str, Any]:
    """Decode the 4-digit leading-symptoms field into active positions.

    ``'9999'`` denotes exclusively patient-specific leading symptoms.
    """
    raw = _as_text(value)
    result: dict[str, Any] = {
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
        result["text"] = tr("9999 — patient-specific leading symptoms")
        return result

    if len(raw) != 4 or any(ch not in "01" for ch in raw):
        result["valide"] = False
        result["text"] = tr("{raw} (invalid — expected 4 digits of 0/1 or 9999)").format(raw=raw)
        return result

    active_positions = [LEITSYMPTOMATIK_STELLEN[i] for i, ch in enumerate(raw) if ch == "1"]
    result["stellen"] = active_positions
    result["individuell"] = raw[3] == "1"
    result["text"] = f"{raw} — " + (
        ", ".join(active_positions) if active_positions else tr("no position set")
    )
    return result


def decode_zhe(fields: list[Any]) -> dict[str, Any]:
    """Decode a ZHE segment into raw values and display-ready plain-text labels."""

    def g(idx: int) -> str:
        return _as_text(fields[idx]) if len(fields) > idx else ""

    zhe: dict[str, Any] = {
        # Retain raw fields so plain texts can be re-resolved after reloading
        # code lists without re-parsing the entire ESOL file.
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

    zhe["verordnungsdatum_text"] = format_date(zhe["verordnungsdatum"]) or "—"
    zhe["arzt_text"] = _physician_text(zhe["bsnr"], zhe["lanr"])

    zhe["zuzahlungskennzeichen_text"] = code_lists.describe(
        "zuzahlungskennzeichen", zhe["zuzahlungskennzeichen"]
    )
    # describe_diagnosis_group appends the remedy area from the KBV master
    # file: 'EN3 — Periphere Nervenläsionen [Ergotherapie]'. This makes it easy
    # to spot mismatches between diagnosis group and billing code.
    zhe["diagnosegruppe_text"] = code_lists.describe_diagnosis_group(zhe["diagnosegruppe"])
    zhe["diagnosegruppe_bereich"] = code_lists.diagnosis_group_info(zhe["diagnosegruppe"]).get(
        "bereich", ""
    )
    zhe["verordnungsart_text"] = code_lists.describe("verordnungsart", zhe["verordnungsart"])
    zhe["verordnungsbesonderheiten_text"] = code_lists.describe(
        "verordnungsbesonderheiten", zhe["verordnungsbesonderheiten"], leer_text=tr("none")
    )
    zhe["unfallkennzeichen_text"] = code_lists.describe(
        "unfallkennzeichen", zhe["unfallkennzeichen"], leer_text=tr("no accident")
    )
    zhe["bvg_text"] = code_lists.describe("bvg_sonstiges_ser", zhe["bvg"], leer_text="—")
    zhe["therapiebericht_text"] = code_lists.describe(
        "therapiebericht", zhe["therapiebericht"], leer_text=tr("not specified")
    )
    zhe["hausbesuch_text"] = code_lists.describe(
        "hausbesuch", zhe["hausbesuch"], leer_text=tr("not specified")
    )
    zhe["dringlich_text"] = code_lists.describe(
        "dringlicher_behandlungsbedarf", zhe["dringlich"], leer_text=tr("not specified")
    )
    zhe["heilmittelbereich_text"] = code_lists.describe(
        "heilmittelbereich", zhe["heilmittelbereich"]
    )
    zhe["therapiefrequenz_text"] = code_lists.describe("therapiefrequenz", zhe["therapiefrequenz"])

    zhe["leitsymptomatik_decoded"] = decode_leading_symptoms(zhe["leitsymptomatik"])
    zhe["leitsymptomatik_text"] = zhe["leitsymptomatik_decoded"]["text"]

    return zhe


def _physician_text(bsnr: str, lanr: str) -> str:
    parts = []
    if bsnr:
        parts.append(f"BSNR {bsnr}")
    if lanr:
        parts.append(f"LANR {lanr}")
    return " · ".join(parts) if parts else "—"


def empty_zhe() -> dict[str, Any]:
    """Return placeholder prescription data when a record has no ZHE segment."""
    zhe = decode_zhe([])
    zhe["fehlt"] = True
    return zhe


# ---------------------------------------------------------------------------
# Grouping treatment items
# ---------------------------------------------------------------------------


def group_positions(positions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group treatment positions by segment type, billing/tariff code, item number, and unit price.

    Aggregates appointment count, total quantity, total amount, total
    co-payment, date span, and sorted individual appointments under ``termine``.
    """
    groups: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    order: list[tuple[str, str, str, str, str]] = []

    for pos in positions:
        tag = str(pos.get("tag", ""))
        code = str(pos.get("code", ""))
        abr = str(pos.get("abr_code", ""))
        tariff = str(pos.get("tarif_kz", ""))
        try:
            unit_price = round(float(pos.get("einzelbetrag", 0.0) or 0.0), 2)
        except (TypeError, ValueError):
            unit_price = 0.0

        key = (tag, abr, tariff, code, f"{unit_price:.2f}")
        if key not in groups:
            order.append(key)
            info = code_lists.position_info(code, abr)
            groups[key] = {
                "tag": tag,
                "abr_code": abr,
                "tarif_kz": tariff,
                "code": code,
                "code_text": code_lists.describe_position(code, abr),
                "code_klartext": info.get("bezeichnung", ""),
                # Provenance & legal basis: 'codelisten' = manual override,
                # 'hmp' = GKV master file. 'grundlage' distinguishes standard care
                # (§ 125) from blank prescriptions (§ 125a) for cross-checking ZHE.
                "code_quelle": info.get("quelle", ""),
                "code_grundlage": info.get("grundlage", ""),
                "code_bereich": info.get("bereich", ""),
                "einzelbetrag": unit_price,
                "termine": [],
                "anzahl_termine": 0,
                "menge_gesamt": 0.0,
                "betrag_gesamt": 0.0,
                "zuzahlung_gesamt": 0.0,
                "datum_von": "",
                "datum_bis": "",
            }

        grp = groups[key]
        try:
            qty = float(pos.get("anzahl", 0.0) or 0.0)
        except (TypeError, ValueError):
            qty = 0.0

        grp["termine"].append(pos)
        grp["anzahl_termine"] += 1
        grp["menge_gesamt"] = round(grp["menge_gesamt"] + qty, 2)
        grp["betrag_gesamt"] = round(
            grp["betrag_gesamt"] + float(pos.get("gesamtbetrag", 0.0) or 0.0), 2
        )
        grp["zuzahlung_gesamt"] = round(
            grp["zuzahlung_gesamt"]
            + float(pos.get("zuzahlung_gesamt", pos.get("zuzahlung", 0.0)) or 0.0),
            2,
        )

        service_date = str(pos.get("datum", "") or "")
        if service_date:
            if not grp["datum_von"] or service_date < grp["datum_von"]:
                grp["datum_von"] = service_date
            if not grp["datum_bis"] or service_date > grp["datum_bis"]:
                grp["datum_bis"] = service_date

    result = []
    for key in order:
        grp = groups[key]
        grp["termine"].sort(key=lambda p: str(p.get("datum", "")))
        grp["zeitraum_text"] = period_text(grp["datum_von"], grp["datum_bis"])
        result.append(grp)

    # Sort by earliest treatment date, then item code
    result.sort(key=lambda g: (g["datum_von"] or "99999999", g["code"]))
    return result


def legal_basis_text(grundlage: str) -> str:
    """Map ``'125'`` / ``'125a'`` to a display-ready statutory reference."""
    if grundlage == "125a":
        return "§ 125a (Blankoversorgung)"
    if grundlage == "125":
        return "§ 125 (Regelversorgung)"
    return ""


def legal_basis_suffix(bezeichnung: str, grundlage: str) -> str:
    """Return a statutory reference suffix only if not already stated in *bezeichnung*.

    Section 125a descriptions already include ``"§ 125a SGB V"``, whereas
    Section 125 descriptions omit it and need the suffix to distinguish
    standard care from blank prescriptions.
    """
    if not grundlage:
        return ""
    # Normalize spaces: source data sometimes uses non-breaking spaces after '§'
    text = " ".join((bezeichnung or "").replace("\u00a0", " ").split())
    if f"§ {grundlage}" in text or f"§{grundlage}" in text:
        return ""
    return legal_basis_text(grundlage)


def provider_group(abr_code: Any, tarif_kz: Any) -> dict[str, str]:
    """Split a service provider group into components and resolve plain texts.

    Layout per Annex 3 to TP 5, section 8.1.5 (7 characters total):
      pos 1-2: billing code (e.g. ``26`` = occupational therapist)
      pos 3-7: tariff indicator:
               pos 1-2: tariff area (e.g. ``00`` = nationwide)
               pos 3-5: special tariff (defined as ranges in Annex 3;
                        ``code_lists.special_tariff_range()`` resolves ranges
                        like ``501``, while ``codelisten.json`` takes priority)

    Returns:
        Dictionary with keys ``abr_code``, ``abr_text``, ``tarif_kz``,
        ``tarifbereich``, ``tarifbereich_text``, ``sondertarif``,
        ``sondertarif_text``, and ``text``.
    """
    abr = _as_text(abr_code)
    tariff = _as_text(tarif_kz)

    area = tariff[:2] if len(tariff) >= 2 else ""
    special = tariff[2:5] if len(tariff) >= 3 else ""

    abr_text = code_lists.lookup("abrechnungscode", abr)
    area_text = code_lists.lookup("tarifbereich", area)
    special_text = code_lists.lookup("sondertarif", special)

    parts = []
    if abr:
        parts.append(f"{abr} — {abr_text}" if abr_text else f"{abr} ({code_lists.NO_PLAIN_TEXT})")
    if area:
        parts.append(f"Tarifbereich {area} — {area_text}" if area_text else f"Tarifbereich {area}")
    if special:
        parts.append(
            f"Sondertarif {special} — {special_text}" if special_text else f"Sondertarif {special}"
        )

    return {
        "abr_code": abr,
        "abr_text": abr_text,
        "tarif_kz": tariff,
        "tarifbereich": area,
        "tarifbereich_text": area_text,
        "sondertarif": special,
        "sondertarif_text": special_text,
        "text": "   ·   ".join(parts),
    }


def period_text(von: str, bis: str) -> str:
    """Format a start/end YYYYMMDD date pair into a compact German date span."""
    start_str, end_str = format_date(von), format_date(bis)
    if not start_str and not end_str:
        return "—"
    if start_str == end_str or not end_str:
        return start_str or end_str
    return f"{start_str} – {end_str}"


def treatment_summary(positions: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute treatment metrics across all items of a record."""
    dates = sorted({str(p.get("datum", "")) for p in positions if p.get("datum")})
    return {
        "anzahl_positionen": len(positions),
        "anzahl_behandlungstage": len(dates),
        "erste_behandlung": dates[0] if dates else "",
        "letzte_behandlung": dates[-1] if dates else "",
        "zeitraum_text": period_text(dates[0], dates[-1]) if dates else "—",
    }


# ---------------------------------------------------------------------------
# Prescription plausibility hints (supplement validation, do not replace it)
# ---------------------------------------------------------------------------


def check_prescription(beleg: dict[str, Any]) -> list[dict[str, str]]:
    """Return support-oriented plausibility hints for a prescription record.

    Each item is ``{'stufe': 'fehler'|'warnung'|'info', 'text': ...}``.
    """
    hints: list[dict[str, str]] = []
    zhe: dict[str, Any] = beleg.get("verordnung") or {}
    positions: list[dict[str, Any]] = beleg.get("positions") or []

    if zhe.get("fehlt"):
        hints.append(
            {
                "stufe": "fehler",
                "text": tr(
                    "No ZHE segment in the record — there is no prescription data "
                    "(physician, prescription date, diagnosis group)."
                ),
            }
        )
        return hints

    # Prescription date vs. treatment dates
    rx_date = _to_date(zhe.get("verordnungsdatum"))
    treatment_dates = sorted(
        d for d in (_to_date(p.get("datum")) for p in positions) if d is not None
    )
    if rx_date and treatment_dates:
        if treatment_dates[0] < rx_date:
            hints.append(
                {
                    "stufe": "fehler",
                    "text": tr(
                        "First treatment ({v2:%d.%m.%Y}) is BEFORE the prescription date "
                        "({vo_datum:%d.%m.%Y})."
                    ).format(v2=treatment_dates[0], vo_datum=rx_date),
                }
            )
        span_days = (treatment_dates[-1] - rx_date).days
        if span_days > 365:
            hints.append(
                {
                    "stufe": "warnung",
                    "text": tr(
                        "Last treatment is {spanne} days after the prescription date — "
                        "check the validity of the prescription."
                    ).format(spanne=span_days),
                }
            )
    if rx_date and rx_date > datetime.date.today():
        hints.append(
            {
                "stufe": "fehler",
                "text": tr("Prescription date ({vo_datum:%d.%m.%Y}) is in the future.").format(
                    vo_datum=rx_date
                ),
            }
        )

    # Required prescription fields
    for field_key, label in (
        ("bsnr", tr("Practice site number (BSNR)")),
        ("lanr", tr("Lifetime physician number (LANR)")),
        ("verordnungsdatum", tr("Prescription date")),
        ("diagnosegruppe", tr("Diagnosis group")),
        ("verordnungsart", tr("Prescription type")),
    ):
        if not zhe.get(field_key):
            hints.append(
                {
                    "stufe": "fehler",
                    "text": tr("{bez} missing in the ZHE segment.").format(bez=label),
                }
            )

    # Leading symptoms
    ls = zhe.get("leitsymptomatik_decoded") or {}
    if not ls.get("raw"):
        hints.append({"stufe": "warnung", "text": tr("Leading symptoms are not specified.")})
    elif not ls.get("valide"):
        hints.append(
            {
                "stufe": "fehler",
                "text": tr("Leading symptoms {raw} are invalid.").format(raw=ls.get("raw")),
            }
        )
    elif (ls.get("individuell") or ls.get("raw") == "0000") and not zhe.get("ind_leitsymptomatik"):
        hints.append(
            {
                "stufe": "warnung",
                "text": tr(
                    "Patient-specific leading symptoms are set, but the free text is missing."
                ),
            }
        )

    # Diagnoses
    if not beleg.get("diagnosen"):
        hints.append(
            {
                "stufe": "fehler",
                "text": tr("No DIA segment — at least one diagnosis is required for remedies."),
            }
        )

    # Co-payment vs. co-payment indicator
    zkz = str(zhe.get("zuzahlungskennzeichen", ""))
    try:
        copay_total = float(beleg.get("total_zuzahlung", 0.0) or 0.0)
    except (TypeError, ValueError):
        copay_total = 0.0
    if zkz == "1" and copay_total > 0:
        hints.append(
            {
                "stufe": "fehler",
                "text": tr(
                    "Co-payment indicator 1 (exempt), but {v2} co-payment is calculated."
                ).format(v2=format_amount(copay_total)),
            }
        )
    if zkz == "3" and copay_total <= 0:
        hints.append(
            {
                "stufe": "warnung",
                "text": tr(
                    "Co-payment indicator 3 (co-payment required), but no co-payment is shown."
                ),
            }
        )

    # Home visit prescribed without a recognizable home-visit item
    if str(zhe.get("hausbesuch", "")) == "1" and not any(
        p.get("tag") in ("ENF", "EHB") for p in positions
    ):
        hints.append(
            {
                "stufe": "info",
                "text": tr(
                    "A home visit is prescribed. Whether a matching home-visit item was billed "
                    "must be checked via the item number."
                ),
            }
        )

    return hints


# ---------------------------------------------------------------------------
# Compact text output (ticket / report)
# ---------------------------------------------------------------------------


def prescription_text_lines(beleg: dict[str, Any]) -> list[str]:
    """Return a multi-line plain-text summary of a prescription for tickets and reports."""
    zhe = beleg.get("verordnung") or {}
    if zhe.get("fehlt"):
        return [tr("Prescription: no prescription data (ZHE segment missing)")]

    diagnoses = beleg.get("diagnosen") or []
    dia_text = (
        "; ".join(d["code"] + (f" ({d['text']})" if d.get("text") else "") for d in diagnoses)
        or "—"
    )

    summary = beleg.get("behandlung") or {}
    provider = provider_group(
        beleg.get("abrechnungscode"),
        next(
            (
                str(g.get("tarif_kz") or "")
                for g in (beleg.get("positionsgruppen") or [])
                if g.get("tarif_kz")
            ),
            "",
        ),
    )

    lines = [
        tr("Prescription of:    {verordnungsdatum_text}").format(
            verordnungsdatum_text=zhe.get("verordnungsdatum_text", "—")
        ),
        tr("Prescribing physician: {arzt_text}").format(arzt_text=zhe.get("arzt_text", "—")),
        tr("Prescription type:  {verordnungsart_text}").format(
            verordnungsart_text=zhe.get("verordnungsart_text", "—")
        ),
        tr("Diagnosis group:    {diagnosegruppe_text}").format(
            diagnosegruppe_text=zhe.get("diagnosegruppe_text", "—")
        ),
        tr("Leading symptoms:   {leitsymptomatik_text}").format(
            leitsymptomatik_text=zhe.get("leitsymptomatik_text", "—")
        ),
    ]
    if zhe.get("ind_leitsymptomatik"):
        lines.append(
            tr("  individual:         {ind_leitsymptomatik}").format(
                ind_leitsymptomatik=zhe["ind_leitsymptomatik"]
            )
        )
    lines += [
        tr("ICD-10 diagnosis(es): {dia_text}").format(dia_text=dia_text),
        tr("Therapy frequency:  {therapiefrequenz_text}").format(
            therapiefrequenz_text=zhe.get("therapiefrequenz_text", "—")
        ),
        tr("Therapy report:     {therapiebericht_text}").format(
            therapiebericht_text=zhe.get("therapiebericht_text", "—")
        ),
        tr("Home visit:         {hausbesuch_text}").format(
            hausbesuch_text=zhe.get("hausbesuch_text", "—")
        ),
        tr("Urgency:            {dringlich_text}").format(
            dringlich_text=zhe.get("dringlich_text", "—")
        ),
        tr("Co-payment status: {zuzahlungskennzeichen_text}").format(
            zuzahlungskennzeichen_text=zhe.get("zuzahlungskennzeichen_text", "—")
        ),
        tr("Treatment period:   {zeitraum_text} ({anzahl_behandlungstage} treatment days)").format(
            zeitraum_text=summary.get("zeitraum_text", "—"),
            anzahl_behandlungstage=summary.get("anzahl_behandlungstage", 0),
        ),
    ]

    if provider["text"]:
        lines.append(tr("Service group:      {text}").format(text=provider["text"]))

    # Payer plain text including data receiving office — hotline inquiries
    # ask "where should the file go?" as often as "what does this code mean?".
    for key, label in (
        ("kostentraeger_ik", tr("Payer")),
        ("krankenkasse_ik", tr("Health insurer")),
        ("leistungserbringer_ik", tr("IK service prov.")),
    ):
        ik = str(beleg.get(key) or "").strip()
        if not ik:
            continue
        if key == "krankenkasse_ik" and ik == str(beleg.get("kostentraeger_ik") or ""):
            continue  # Identical to kostentraeger_ik in most FKT segments
        lines.append(f"{label + ':':20} {code_lists.describe_ik(ik)}")
        office = code_lists.receiving_office(ik, "dfu")
        # Mention receiving office only when distinct from the insurer itself
        if office.get("ik") and office["ik"] != ik:
            lines.append(
                tr("  Receiving office:  {v2}").format(v2=code_lists.describe_ik(office["ik"]))
            )

    # Prescription requirement per diagnosis (Annex 2 / Annex 3 of Heilmittel-Richtlinie)
    for diag in diagnoses:
        code = str(diag.get("code") or "")
        req_lines = code_lists.prescription_requirement_lines(code)
        if not req_lines:
            continue
        lines.append(tr("Prescription need:  {code}: {v2}").format(code=code, v2=req_lines[0]))
        for line in req_lines[1:]:
            lines.append(f"                       {line}")

    if beleg.get("genehmigung"):
        for skz in beleg["genehmigung"]:
            lines.append(
                tr("Approval:           {kennzeichen} of {v2} (type {v3})").format(
                    kennzeichen=skz.get("kennzeichen", "—"),
                    v2=format_date(skz.get("datum")),
                    v3=skz.get("art") or "—",
                )
            )
    if beleg.get("ursprungsrechnung"):
        for uri in beleg["ursprungsrechnung"]:
            lines.append(tr("Original invoice:   {uri}").format(uri=uri))

    return lines
