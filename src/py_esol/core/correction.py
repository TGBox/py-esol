"""ESOL Correction & Co-payment Generator — Generates corrective invoices (VKZ 04),
co-payment claims (VKZ 03), supplementary claims (VKZ 02), or blank-prescription
resumptions (VKZ 10) from an existing ESOL file.

Usage:
  python -m py_esol generate-correction <input-file> --type=03 [options]
  python -m py_esol generate-correction <input-file> --type=04 [options]
  python -m py_esol generate-correction <input-file> --type=02 --quantity-diff=1 [options]
"""

import datetime
import re
from pathlib import Path
from typing import Any

from py_esol.core import prescription as rx_mod
from py_esol.i18n import tr
from py_esol.parser.segment_tokenizer import SegmentTokenizer
from py_esol.rules.level3.content_helper import ContentHelper


def read_esol_file_text(file_path: Path) -> str:
    """Read an ESOL file as text, trying UTF-8 before falling back to ISO-8859-1.

    The specification mandates ISO-8859-1, though some practice software writes
    UTF-8. Valid UTF-8 with umlauts virtually never collides with ISO-8859-1,
    and ISO-8859-1 can decode any byte sequence as fallback.
    """
    raw_bytes = file_path.read_bytes()
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return raw_bytes.decode("iso-8859-1")


_TOKENIZER = SegmentTokenizer()


def parse_segment_fields(raw_segment: str) -> tuple[str, list[Any]]:
    """Split a raw EDIFACT segment into tag and field elements.

    Escaped separators (``?+``, ``?:``, ``?'``) do not split a field. Escape
    sequences are kept in the values so that :func:`build_segment_string`
    reproduces an unchanged segment byte for byte.
    """
    tag, fields = _TOKENIZER.split_segment(raw_segment)
    return tag, list(fields)


def format_date_german(date_str: str) -> str:
    """
    Formats a date string (e.g. YYYYMMDD '19690930') to German format DD.MM.YYYY ('30.09.1969').
    If format is invalid or empty, returns original date_str.
    """
    if not date_str:
        return ""
    s = str(date_str).strip()
    if len(s) == 8 and s.isdigit():
        return f"{s[6:8]}.{s[4:6]}.{s[0:4]}"
    return s


def parse_date_to_iso(date_str: str) -> str:
    """Converts DD.MM.YYYY / D.M.YYYY or YYYYMMDD to 8-digit YYYYMMDD format.

    If format is invalid or empty, returns original date_str.
    """
    if not date_str:
        return ""
    s = str(date_str).strip()
    if len(s) == 8 and s.isdigit():
        return s
    for fmt in ("%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.datetime.strptime(s, fmt).strftime("%Y%m%d")
        except ValueError:
            pass
    return s


def build_segment_string(tag: str, fields: list[Any]) -> str:
    """Builds a formatted raw EDIFACT segment string from tag and fields."""
    parts = [tag]
    for f in fields:
        if isinstance(f, list):
            parts.append(":".join(str(item) for item in f))
        else:
            parts.append(str(f) if f is not None else "")
    return "+".join(parts) + "'"


def _finalize_record(record: dict[str, Any]) -> dict[str, Any]:
    """Enrich a parsed record with decoded prescription data, grouped items, and hints.

    Existing keys remain unchanged.
    """
    if not record:
        return record

    if not record.get("verordnung"):
        record["verordnung"] = rx_mod.empty_zhe()

    record["positionsgruppen"] = rx_mod.group_positions(record.get("positions", []))
    record["behandlung"] = rx_mod.treatment_summary(record.get("positions", []))
    record["verordnung_hinweise"] = rx_mod.check_prescription(record)
    return record


def parse_esol_records_summary(raw_content: str) -> list[dict[str, Any]]:
    """Parse ESOL content and return summary metadata for each record (INV block).

    Includes positions, prices, dates, tariff indicators, co-payments, decoded
    prescription data (ZHE), diagnoses (DIA), approvals (SKZ), and
    original-invoice references (URI).
    """
    tokenizer = SegmentTokenizer()
    raw_segments = tokenizer.tokenize_segments(raw_content)

    records = []
    in_inv = False
    current_record: dict[str, Any] = {}
    # Message context (FKT/REC of the current SLLA message) attached to each
    # record so payer and invoice details are available in the prescription view.
    ctx: dict[str, str] = {}

    for raw_seg in raw_segments:
        tag, fields = parse_segment_fields(raw_seg)

        if tag == "UNH":
            msg_type = ""
            if len(fields) > 1:
                raw_t = fields[1]
                msg_type = str(raw_t[0]) if isinstance(raw_t, list) and raw_t else str(raw_t)
            ctx["nachrichtentyp"] = msg_type

        elif tag == "FKT" and not in_inv:

            def _f(i: int, seg_fields: list[Any] = fields) -> str:
                if len(seg_fields) <= i or seg_fields[i] in (None, ""):
                    return ""
                return (
                    ":".join(str(x) for x in seg_fields[i])
                    if isinstance(seg_fields[i], list)
                    else str(seg_fields[i])
                )

            ctx["verarbeitungskennzeichen"] = _f(0)
            ctx["leistungserbringer_ik"] = _f(2)
            ctx["kostentraeger_ik"] = _f(3)
            ctx["krankenkasse_ik"] = _f(4)

        elif tag == "REC" and not in_inv:
            rec0 = fields[0] if len(fields) > 0 else ""
            if isinstance(rec0, list):
                ctx["rechnungsnummer"] = str(rec0[0]) if rec0 else ""
            else:
                ctx["rechnungsnummer"] = str(rec0)
            ctx["rechnungsdatum"] = str(fields[1]) if len(fields) > 1 and fields[1] else ""

        if tag == "INV":
            if in_inv and current_record:
                records.append(_finalize_record(current_record))
            in_inv = True
            record_nr = str(fields[3]) if len(fields) > 3 and fields[3] else ""
            insured_nr = str(fields[0]) if len(fields) > 0 and fields[0] else ""
            insured_status_code = str(fields[1]) if len(fields) > 1 and fields[1] else "00"
            current_record = {
                "belegnr": record_nr,
                "versichertennummer": insured_nr,
                "versichertenstatus": insured_status_code,
                "beleginformation": str(fields[2]) if len(fields) > 2 and fields[2] else "",
                "versorgungsform": str(fields[4]) if len(fields) > 4 and fields[4] else "",
                "nachname": "",
                "vorname": "",
                "geburtstag": "",
                "tarifkennzeichen": "",
                "abrechnungscode": "",
                "zuzahlungskennzeichen": "2",
                "brutto": 0.0,
                "zuzahlung_proz": 0.0,
                "zuzahlung_pausch": 10.0,
                "total_zuzahlung": 0.0,
                "positions": [],
                "raw_segments": [],
                # --- Prescription data ---
                "verordnung": None,
                "verordnung_segment_tag": "",
                "verordnung_felder": [],
                "diagnosen": [],
                "genehmigung": [],
                "ursprungsrechnung": [],
                "freitexte": [],
                # --- Message context ---
                "kostentraeger_ik": ctx.get("kostentraeger_ik", ""),
                "krankenkasse_ik": ctx.get("krankenkasse_ik", ""),
                "leistungserbringer_ik": ctx.get("leistungserbringer_ik", ""),
                "verarbeitungskennzeichen": ctx.get("verarbeitungskennzeichen", ""),
                "rechnungsnummer": ctx.get("rechnungsnummer", ""),
                "rechnungsdatum": ctx.get("rechnungsdatum", ""),
            }
            current_record["raw_segments"].append((tag, fields))

        elif in_inv:
            current_record["raw_segments"].append((tag, fields))
            if tag == "NAD":
                if len(fields) > 0:
                    current_record["nachname"] = str(fields[0])
                if len(fields) > 1:
                    current_record["vorname"] = str(fields[1])
                if len(fields) > 2:
                    current_record["geburtstag"] = str(fields[2])

            elif tag in ["ZHE", "ZHI", "ZHK", "ZHH", "ZKT", "ZHB", "ZSP", "ZUZ", "ZUV"]:
                # Always keep schema-labeled prescription fields so non-ZHE service
                # areas (aids, home nursing, etc.) can also be displayed.
                current_record["verordnung_segment_tag"] = tag
                current_record["verordnung_felder"] = rx_mod.segment_field_rows(tag, fields)

                if tag == "ZHE":
                    current_record["verordnung"] = rx_mod.decode_zhe(fields)
                    if len(fields) > 3 and fields[3]:
                        current_record["zuzahlungskennzeichen"] = str(fields[3])
                    if len(fields) > 4 and fields[4]:
                        current_record["diagnosegruppe"] = str(fields[4])

            elif tag == "DIA":
                dia_code = str(fields[0]) if len(fields) > 0 and fields[0] else ""
                dia_text = str(fields[1]) if len(fields) > 1 and fields[1] else ""
                if dia_code or dia_text:
                    current_record["diagnosen"].append({"code": dia_code, "text": dia_text})

            elif tag == "SKZ":
                current_record["genehmigung"].append(
                    {
                        "kennzeichen": str(fields[0]) if len(fields) > 0 and fields[0] else "",
                        "datum": str(fields[1]) if len(fields) > 1 and fields[1] else "",
                        "art": str(fields[2]) if len(fields) > 2 and fields[2] else "",
                    }
                )

            elif tag == "URI":
                current_record["ursprungsrechnung"].append(
                    "+".join(
                        ":".join(str(x) for x in f) if isinstance(f, list) else str(f)
                        for f in fields
                    )
                )

            elif tag == "TXT":
                txt = " ".join(
                    ":".join(str(x) for x in f) if isinstance(f, list) else str(f) for f in fields
                ).strip()
                if txt:
                    current_record["freitexte"].append(txt)

            elif tag in ["EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP"]:
                qty = 0.0
                copay_per_unit = 0.0
                code = ""
                tariff_kz = ""
                abr_code = ""
                unit_price = 0.0
                service_date = ""

                # Code / composite check
                if tag == "ENF":
                    c_field = fields[1] if len(fields) > 1 else ""
                else:
                    c_field = fields[0] if len(fields) > 0 else ""

                if isinstance(c_field, list):
                    abr_code = str(c_field[0]) if len(c_field) > 0 else ""
                    tariff_kz = str(c_field[1]) if len(c_field) > 1 else ""
                else:
                    raw_c = str(c_field)
                    if ":" in raw_c:
                        parts = raw_c.split(":")
                        abr_code = parts[0]
                        tariff_kz = parts[1]
                    else:
                        abr_code = raw_c

                if tariff_kz and not current_record.get("tarifkennzeichen"):
                    current_record["tarifkennzeichen"] = tariff_kz
                if abr_code and not current_record.get("abrechnungscode"):
                    current_record["abrechnungscode"] = abr_code

                if tag == "EHE":
                    code = str(fields[1]) if len(fields) > 1 and fields[1] else ""
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    service_date = str(fields[4]) if len(fields) > 4 and fields[4] else ""
                    copay_per_unit = (
                        float(str(fields[5]).replace(",", "."))
                        if len(fields) > 5 and fields[5]
                        else 0.0
                    )
                elif tag == "ENF":
                    code = str(fields[2]) if len(fields) > 2 and fields[2] else ""
                    qty = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[4]).replace(",", "."))
                        if len(fields) > 4 and fields[4]
                        else 0.0
                    )
                    service_date = str(fields[5]) if len(fields) > 5 and fields[5] else ""
                    copay_per_unit = (
                        float(str(fields[6]).replace(",", "."))
                        if len(fields) > 6 and fields[6]
                        else 0.0
                    )
                elif tag == "EHI":
                    code = str(fields[1]) if len(fields) > 1 and fields[1] else ""
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[4]).replace(",", "."))
                        if len(fields) > 4 and fields[4]
                        else 0.0
                    )
                    service_date = str(fields[5]) if len(fields) > 5 and fields[5] else ""
                    copay_per_unit = (
                        float(str(fields[6]).replace(",", "."))
                        if len(fields) > 6 and fields[6]
                        else 0.0
                    )
                elif tag in ["EHK", "ESP"]:
                    code = str(fields[1]) if len(fields) > 1 and fields[1] else ""
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    copay_per_unit = (
                        float(str(fields[4]).replace(",", "."))
                        if len(fields) > 4 and fields[4]
                        else 0.0
                    )
                elif tag == "EKT":
                    code = str(fields[1]) if len(fields) > 1 and fields[1] else ""
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    service_date = str(fields[4]) if len(fields) > 4 and fields[4] else ""
                elif tag == "EHB":
                    code = str(fields[1]) if len(fields) > 1 and fields[1] else ""
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )

                current_record["zuzahlung_proz"] += round(qty * copay_per_unit, 2)
                current_record["positions"].append(
                    {
                        "id": len(current_record["positions"]),
                        "tag": tag,
                        "code": code,
                        "abr_code": abr_code,
                        "tarif_kz": tariff_kz,
                        "datum": service_date,
                        "anzahl": qty,
                        "einzelbetrag": unit_price,
                        "gesamtbetrag": round(qty * unit_price, 2),
                        "zuzahlung": copay_per_unit,
                        "zuzahlung_gesamt": round(qty * copay_per_unit, 2),
                        "raw_fields": fields,
                    }
                )

            elif tag == "BES":
                if len(fields) > 0 and fields[0]:
                    current_record["brutto"] = float(str(fields[0]).replace(",", "."))
                if len(fields) > 3 and fields[3]:
                    current_record["zuzahlung_pausch"] = float(str(fields[3]).replace(",", "."))
                current_record["total_zuzahlung"] = round(
                    current_record["zuzahlung_proz"] + current_record["zuzahlung_pausch"], 2
                )
                records.append(_finalize_record(current_record))
                in_inv = False
                current_record = {}

    if in_inv and current_record:
        records.append(_finalize_record(current_record))

    return records


# Co-payment indicators for which no co-payment can be claimed (Annex 3 to TP 5,
# section 8.1.3). Only "0" (no statutory co-payment): "1" (exempt due to
# reaching the burden limit) is explicitly listed as a valid VK 03 claim case
# in Annex 1 section 7.4.2.2 and must NOT be excluded here.
ZKZ_WITHOUT_COPAYMENT = ("0",)

# Co-payment indicators mapped to specific VK 03 claim scenarios by Annex 1
# section 7.4.2; must not be overwritten with default "2":
#   1 = exempt due to burden limit                  (7.4.2.2)
#   5 = transition exempt -> co-payment required    (7.4.2.3)
ZKZ_OWN_VK03_CASE = ("1", "5")

_ZKZ_TEXT = {
    "0": tr("No statutory co-payment"),
    "1": tr("Exempt from co-payment"),
}


def effective_copayment_indicator(
    record: dict[str, Any],
    mods: dict[str, Any] | None = None,
    global_zkz: str | None = None,
    target_vk: str = "03",
) -> str:
    """Determine the co-payment indicator written into the generated file.

    Precedence (highest to lowest):
      1. Per-record override in ``beleg_modifications``
      2. Globally specified indicator (``global_zkz``)
      3. For VKZ 03, original indicator if ``"1"`` or ``"5"`` (Annex 1, 7.4.2.2/7.4.2.3)
      4. For VKZ 03 otherwise ``"2"`` (7.4.2.1 / 7.4.2.4)
      5. Otherwise the original ZHE co-payment indicator

    Note: indicator ``"4"`` (required -> exempt) is not covered by 7.4.2 and
    falls back to ``"2"``. This precedence must stay identical to the write pass.
    """
    rec_mod = _get_record_mod(str(record.get("belegnr", "")), mods)
    if rec_mod and "zuzahlungskennzeichen" in rec_mod:
        return str(rec_mod["zuzahlungskennzeichen"])
    if global_zkz is not None:
        return str(global_zkz)
    original = str(record.get("zuzahlungskennzeichen", "") or "").strip()
    if target_vk == "03":
        if original in ZKZ_OWN_VK03_CASE:
            return original
        return "2"
    return original


def copayment_without_flat_fee(target_vk: str) -> tuple[str, ...]:
    """Return co-payment indicators for which the 10 EUR flat fee becomes 0.00.

    For VKZ 03 only ``"0"`` qualifies because ``"1"`` represents case 7.4.2.2
    (burden-limit exemption) where the insurer deducted the flat fee and the
    claim recovers it. For all other VKZ values, ``"1"`` still means exempt.
    """
    return ZKZ_WITHOUT_COPAYMENT if target_vk == "03" else ("0", "1")


def _record_copay_indicator(
    rec_mod: dict[str, Any] | None,
    global_zkz: str | None,
    target_vk: str,
    zhe_original: str,
) -> str:
    """Resolve the indicator controlling a record's flat co-payment.

    Both passes of ``generate_correction_esol`` (GES totals and BES/GZF) MUST
    use this helper so GES and record sums stay consistent (rule 1.3.13.6).
    An empty string means no override (keep the original BES amount).
    """
    if rec_mod and "zuzahlungskennzeichen" in rec_mod:
        return str(rec_mod["zuzahlungskennzeichen"])
    if global_zkz is not None:
        return str(global_zkz)
    if target_vk == "03":
        return zhe_original if zhe_original in ZKZ_OWN_VK03_CASE else "2"
    return ""


def _record_flat_copay(
    zkz: str,
    rec_mod: dict[str, Any] | None,
    bes_fields: list[Any],
    target_vk: str,
) -> float:
    """Return the flat co-payment amount for a record consistently across passes."""
    if zkz in copayment_without_flat_fee(target_vk):
        return 0.0
    if rec_mod and "zuzahlung_pausch" in rec_mod:
        return float(rec_mod["zuzahlung_pausch"])
    if len(bes_fields) > 3 and bes_fields[3]:
        return float(str(bes_fields[3]).replace(",", "."))
    return 10.0


def _record_copayment(record: dict[str, Any], mods: dict[str, Any] | None = None) -> float:
    """Compute the claimable co-payment for *record* after applying editor modifications."""
    rec_mod = _get_record_mod(str(record.get("belegnr", "")), mods)

    if rec_mod and "positions" in rec_mod:
        pct_total = sum(
            round(float(p.get("anzahl", 0.0)) * float(p.get("zuzahlung", 0.0)), 2)
            for p in rec_mod["positions"]
        )
    else:
        pct_total = float(record.get("zuzahlung_proz", 0.0) or 0.0)

    if rec_mod and "zuzahlung_pausch" in rec_mod:
        flat_total = float(rec_mod["zuzahlung_pausch"])
    else:
        flat_total = float(record.get("zuzahlung_pausch", 0.0) or 0.0)

    return round(pct_total + flat_total, 2)


def vk03_excluded_records(
    raw_content: str,
    selected_record_nr_list: list[str] | None = None,
    copayment_indicator: str | None = None,
    record_modifications: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Return records that cannot be included in a co-payment claim (VKZ 03).

    Excludes records where either the co-payment indicator precludes any
    co-payment or the total co-payment is 0.00 EUR.

    Returns:
        List of dicts with keys ``belegnr``, ``grund``, ``zuzahlungskennzeichen``,
        and ``zuzahlung``. Empty if all selected records are claimable.
    """
    mods = record_modifications or {}
    selected = set(selected_record_nr_list) if selected_record_nr_list else None
    excluded: list[dict[str, str]] = []

    for record in parse_esol_records_summary(raw_content):
        rec_nr = str(record.get("belegnr", ""))
        if selected is not None and rec_nr not in selected:
            continue

        zkz = effective_copayment_indicator(record, mods, copayment_indicator, "03")
        copay = _record_copayment(record, mods)

        reason = ""
        if zkz in ZKZ_WITHOUT_COPAYMENT:
            text = _ZKZ_TEXT.get(zkz, "keine Zuzahlung")
            reason = tr(
                "Co-payment indicator {zkz} ({text}) — there is no co-payment that could be claimed"
            ).format(zkz=zkz, text=text)
        elif copay <= 0.005:
            reason = tr("Co-payment 0,00 € — there is no amount to claim")

        if reason:
            excluded.append(
                {
                    "belegnr": rec_nr,
                    "grund": reason,
                    "zuzahlungskennzeichen": zkz,
                    "zuzahlung": ContentHelper.format_decimal(copay),
                }
            )

    return excluded


def _get_record_mod(record_nr: str, mods: dict[str, Any] | None) -> dict[str, Any] | None:
    """Retrieve record modifications matching *belegnr* regardless of leading zeros."""
    if not mods or not record_nr:
        return None
    if record_nr in mods:
        return mods[record_nr]
    clean_nr = record_nr.lstrip("0") or "0"
    if clean_nr in mods:
        return mods[clean_nr]
    for k, v in mods.items():
        if k.lstrip("0") == clean_nr:
            return v
    return None


# ---------------------------------------------------------------------------
# VKZ 02 — Supplementary claim for a quantity difference
# ---------------------------------------------------------------------------
#
# Annex 1 (TP 5, V21), section 7.4.1: only billing items, quantity differences,
# and/or price differences not previously billed in the initial invoice may be
# included. Simply copying an initial record would double-bill already paid
# services while still producing a formally valid file.

# Position segment types eligible for quantity-difference supplementary claims.
_QUANTITY_TAGS = ("EHE",)


def _time_interval_codes() -> dict[str, str]:
    try:
        from py_esol.core import code_lists

        return code_lists.time_interval_positions()
    except Exception:
        return {}


def quantity_diff_modifications(
    raw_content: str,
    selected_record_nr_list: list[str] | None = None,
    difference: float = 1.0,
    time_interval_codes: Any | None = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Build ``beleg_modifications`` for a VKZ 02 quantity-difference claim.

    For each selected record:
      * Keeps only items in *zeitintervall_codes* with quantity set to *differenz*
        (preserving item code, tariff, date, unit price, and per-unit co-payment).
      * Drops all other items already billed in the initial invoice.
      * Sets the flat 10 EUR co-payment per prescription to 0.00.

    Returns:
        Tuple ``(modifications, report)``.
    """
    if difference <= 0:
        raise ValueError(tr("The claimed quantity must be greater than 0."))

    if time_interval_codes is None:
        time_interval_codes = _time_interval_codes()
    codes = {str(c).strip() for c in time_interval_codes}
    if not codes:
        raise ValueError(
            tr(
                "No time-interval items known — data/zeitintervall_positionen.json is missing "
                "or empty. Without this list it cannot be decided which items get a quantity "
                "difference."
            )
        )

    selected = set(selected_record_nr_list) if selected_record_nr_list else None
    mods: dict[str, dict[str, Any]] = {}
    report: list[dict[str, Any]] = []

    for record in parse_esol_records_summary(raw_content):
        rec_nr = str(record.get("belegnr", ""))
        if selected is not None and rec_nr not in selected:
            continue

        kept: list[dict[str, Any]] = []
        removed: list[str] = []
        for pos in record.get("positions", []):
            code = str(pos.get("code", "")).strip()
            if pos.get("tag") in _QUANTITY_TAGS and code in codes:
                unit_price = float(pos.get("einzelbetrag", 0.0))
                copay = float(pos.get("zuzahlung", 0.0))
                kept.append(
                    {
                        "id": len(kept),
                        "tag": pos.get("tag", "EHE"),
                        "code": code,
                        "abr_code": pos.get("abr_code", ""),
                        "tarif_kz": pos.get("tarif_kz", ""),
                        "datum": pos.get("datum", ""),
                        "anzahl": float(difference),
                        "einzelbetrag": unit_price,
                        "gesamtbetrag": round(difference * unit_price, 2),
                        "zuzahlung": copay,
                        "zuzahlung_gesamt": round(difference * copay, 2),
                    }
                )
            else:
                removed.append(code or pos.get("tag", "?"))

        has_freetext = any(t in ("TXT", "MWS") for t, _ in record.get("raw_segments", []))
        name = f"{record.get('nachname', '')}, {record.get('vorname', '')}".strip(", ")
        report.append(
            {
                "belegnr": rec_nr,
                "name": name,
                "positionen": len(kept),
                "entfernt": removed,
                "freitext": has_freetext,
                "ausgelassen": not kept,
            }
        )
        if kept:
            mods[rec_nr] = {"positions": kept, "zuzahlung_pausch": 0.0}

    return mods, report


def _positions_signature(positions: list[dict[str, Any]]) -> list[tuple[Any, ...]]:
    return sorted(
        (
            str(p.get("tag", "")),
            str(p.get("code", "")),
            str(p.get("datum", "")),
            round(float(p.get("anzahl", 0.0)), 2),
            round(float(p.get("einzelbetrag", 0.0)), 2),
        )
        for p in positions
    )


def vk02_unchanged_records(
    raw_content: str,
    selected_record_nr_list: list[str] | None = None,
    record_modifications: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Return records whose items in a VKZ 02 claim match the initial invoice verbatim.

    Returns:
        List of dicts with keys ``belegnr``, ``name``, and ``grund``.
    """
    mods = record_modifications or {}
    selected = set(selected_record_nr_list) if selected_record_nr_list else None
    matches: list[dict[str, str]] = []

    for record in parse_esol_records_summary(raw_content):
        rec_nr = str(record.get("belegnr", ""))
        if selected is not None and rec_nr not in selected:
            continue
        rec_mod = _get_record_mod(rec_nr, mods)
        original = record.get("positions", [])
        if rec_mod and "positions" in rec_mod:
            if _positions_signature(rec_mod["positions"]) != _positions_signature(original):
                continue
            reason = tr("Items edited, but identical again to the initial invoice")
        else:
            reason = tr("Items taken over unchanged from the initial invoice")
        name = f"{record.get('nachname', '')}, {record.get('vorname', '')}".strip(", ")
        matches.append({"belegnr": rec_nr, "name": name, "grund": reason})

    return matches


def generate_correction_esol(
    raw_content: str,
    target_vk: str = "03",  # "02" supplementary, "03" co-payment, "04" corrective invoice
    selected_record_nr_list: list[str] | None = None,
    new_rec_nr: str | None = None,
    new_rec_date: str | None = None,
    copayment_indicator: str | None = None,
    record_modifications: dict[str, Any] | None = None,
) -> str:
    """Generate a new ESOL string with target VKZ (02, 03, 04, 10) from *raw_content*.

    For VKZ 03, the gross total in GES (field 2) is always forced to ``0,00``
    (rule 1.3.13.5, payer rejection code 30209 otherwise), and ``BES`` is always
    replaced by ``GZF`` (rules 1.3.12.1 and 1.3.13.6).
    """
    tokenizer = SegmentTokenizer()
    raw_segments = tokenizer.tokenize_segments(raw_content)

    if not raw_segments:
        raise ValueError(tr("File contains no valid EDIFACT segments."))

    today_str = datetime.datetime.now().strftime("%Y%m%d")
    if not new_rec_date:
        new_rec_date = today_str

    selected_set = set(selected_record_nr_list) if selected_record_nr_list else None
    mods = record_modifications or {}

    # For co-payment claims, drop records with nothing to claim before Pass 1
    # so GES totals and output records stay in sync.
    if target_vk == "03":
        excluded = vk03_excluded_records(
            raw_content,
            selected_record_nr_list=selected_record_nr_list,
            copayment_indicator=copayment_indicator,
            record_modifications=record_modifications,
        )
        if excluded:
            if selected_set is None:
                selected_set = {
                    str(b.get("belegnr", "")) for b in parse_esol_records_summary(raw_content)
                }
            selected_set -= {e["belegnr"] for e in excluded}

            if not selected_set:
                lines_str = "\n".join(
                    tr("  Record {record_nr}: {reason}").format(
                        record_nr=e["belegnr"], reason=e["grund"]
                    )
                    for e in excluded
                )
                raise ValueError(
                    tr(
                        "No record is left for a co-payment claim:\n{lines}\n\n"
                        "A co-payment claim under § 43c SGB V requires a co-payment "
                        "that could not be collected."
                    ).format(lines=lines_str)
                )

    # First pass: extract header metadata and calculate per-status totals for selected records
    orig_rec_nr = ""
    orig_rec_date = ""
    orig_ik_le = ""

    gross_by_status: dict[str, float] = {}
    copay_by_status: dict[str, float] = {}

    in_inv_block_p1 = False
    keep_block_p1 = False
    current_ges_code_p1 = "00"
    current_inv_copay_pct_p1 = 0.0
    current_inv_copay_flat_p1 = 0.0
    current_inv_gross_p1 = 0.0
    current_rec_nr_p1 = ""
    current_zhe_zkz_p1 = ""

    orig_batch_nr = ""
    orig_single_nr = ""

    for raw_seg in raw_segments:
        tag, fields = parse_segment_fields(raw_seg)
        if tag == "UNB" and not orig_ik_le:
            if len(fields) > 1 and fields[1]:
                orig_ik_le = fields[1][0] if isinstance(fields[1], list) else str(fields[1])
        elif tag == "FKT" and not orig_ik_le:
            if len(fields) > 2 and fields[2]:
                orig_ik_le = fields[2][0] if isinstance(fields[2], list) else str(fields[2])
            elif len(fields) > 1 and fields[1]:
                orig_ik_le = fields[1][0] if isinstance(fields[1], list) else str(fields[1])
        elif tag == "REC" and not orig_rec_nr:
            if len(fields) > 0:
                if isinstance(fields[0], list):
                    orig_batch_nr = str(fields[0][0])
                    orig_single_nr = (
                        str(fields[0][1]) if len(fields[0]) > 1 and str(fields[0][1]) != "" else "0"
                    )
                    orig_rec_nr = ":".join([str(x) for x in fields[0]])
                else:
                    raw_str = str(fields[0])
                    if ":" in raw_str:
                        parts = raw_str.split(":")
                        orig_batch_nr = parts[0]
                        orig_single_nr = parts[1] if len(parts) > 1 and parts[1] != "" else "0"
                    else:
                        orig_batch_nr = raw_str
                        orig_single_nr = "0"
                    orig_rec_nr = raw_str
            if len(fields) > 1:
                orig_rec_date = str(fields[1])

        elif tag == "INV":
            in_inv_block_p1 = True
            current_rec_nr_p1 = str(fields[3]) if len(fields) > 3 and fields[3] else ""
            ins_status = str(fields[1]) if len(fields) > 1 and fields[1] else ""
            # Derive the GES total status directly from the record's insured
            # status (Annex 3, 8.1.6) rather than matching arbitrary GES lines
            # present in the original file.
            current_ges_code_p1 = ContentHelper.summary_status(ins_status)

            keep_block_p1 = (selected_set is None) or (current_rec_nr_p1 in selected_set)
            current_inv_copay_pct_p1 = 0.0
            current_inv_copay_flat_p1 = 0.0
            current_inv_gross_p1 = 0.0
            current_zhe_zkz_p1 = ""

        elif in_inv_block_p1:
            rec_mod = _get_record_mod(current_rec_nr_p1, mods)
            if tag in ["ZHE", "ZHI", "ZHK", "ZKT", "ZHB", "ZSP"]:
                current_zhe_zkz_p1 = str(fields[3]).strip() if len(fields) > 3 else ""
            if keep_block_p1 and rec_mod and "positions" in rec_mod:
                # Calculate totals from modified positions
                if tag == "BES":
                    mod_positions = rec_mod["positions"]
                    mod_gross = sum(
                        round(p.get("anzahl", 0.0) * p.get("einzelbetrag", 0.0), 2)
                        for p in mod_positions
                    )
                    mod_copay_pct = sum(
                        round(p.get("anzahl", 0.0) * p.get("zuzahlung", 0.0), 2)
                        for p in mod_positions
                    )
                    zkz = _record_copay_indicator(
                        rec_mod, copayment_indicator, target_vk, current_zhe_zkz_p1
                    )
                    mod_copay_flat = _record_flat_copay(zkz, rec_mod, fields, target_vk)

                    gross_by_status[current_ges_code_p1] = round(
                        gross_by_status.get(current_ges_code_p1, 0.0) + mod_gross, 2
                    )
                    inv_copay = round(mod_copay_pct + mod_copay_flat, 2)
                    copay_by_status[current_ges_code_p1] = round(
                        copay_by_status.get(current_ges_code_p1, 0.0) + inv_copay, 2
                    )
                    in_inv_block_p1 = False
                continue

            if keep_block_p1 and tag in ["EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP"]:
                qty = 0.0
                copay_per_unit = 0.0
                unit_price = 0.0
                if tag == "EHE":
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    copay_per_unit = (
                        float(str(fields[5]).replace(",", "."))
                        if len(fields) > 5 and fields[5]
                        else 0.0
                    )
                elif tag == "ENF":
                    qty = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[4]).replace(",", "."))
                        if len(fields) > 4 and fields[4]
                        else 0.0
                    )
                    copay_per_unit = (
                        float(str(fields[6]).replace(",", "."))
                        if len(fields) > 6 and fields[6]
                        else 0.0
                    )
                elif tag == "EHI":
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[4]).replace(",", "."))
                        if len(fields) > 4 and fields[4]
                        else 0.0
                    )
                    copay_per_unit = (
                        float(str(fields[6]).replace(",", "."))
                        if len(fields) > 6 and fields[6]
                        else 0.0
                    )
                elif tag in ["EHK", "EKT", "EHB", "ESP"]:
                    qty = (
                        float(str(fields[2]).replace(",", "."))
                        if len(fields) > 2 and fields[2]
                        else 0.0
                    )
                    unit_price = (
                        float(str(fields[3]).replace(",", "."))
                        if len(fields) > 3 and fields[3]
                        else 0.0
                    )
                    copay_per_unit = (
                        float(str(fields[4]).replace(",", "."))
                        if len(fields) > 4 and fields[4]
                        else 0.0
                    )
                current_inv_gross_p1 += round(qty * unit_price, 2)
                current_inv_copay_pct_p1 += round(qty * copay_per_unit, 2)

            elif tag == "BES":
                if keep_block_p1:
                    gross_val = (
                        float(str(fields[0]).replace(",", "."))
                        if (len(fields) > 0 and fields[0])
                        else current_inv_gross_p1
                    )
                    gross_by_status[current_ges_code_p1] = round(
                        gross_by_status.get(current_ges_code_p1, 0.0) + gross_val, 2
                    )

                    zkz = _record_copay_indicator(
                        rec_mod, copayment_indicator, target_vk, current_zhe_zkz_p1
                    )
                    current_inv_copay_flat_p1 = _record_flat_copay(zkz, rec_mod, fields, target_vk)
                    inv_copay = round(current_inv_copay_pct_p1 + current_inv_copay_flat_p1, 2)

                    copay_by_status[current_ges_code_p1] = round(
                        copay_by_status.get(current_ges_code_p1, 0.0) + inv_copay, 2
                    )

                in_inv_block_p1 = False

    total_gross_file = round(sum(gross_by_status.values()), 2)
    total_copay_file = round(sum(copay_by_status.values()), 2)

    if not new_rec_nr:
        suffix = (
            "Z"
            if target_vk == "03"
            else ("K" if target_vk == "04" else ("W" if target_vk == "10" else "N"))
        )
        new_batch_nr = f"{orig_batch_nr}{suffix}" if orig_batch_nr else f"RE{today_str}{suffix}"
        new_single_nr = orig_single_nr if orig_single_nr != "" else ("0" if orig_batch_nr else "")
    else:
        if ":" in new_rec_nr:
            parts = new_rec_nr.split(":")
            new_batch_nr = parts[0]
            new_single_nr = parts[1]
        else:
            new_batch_nr = new_rec_nr
            new_single_nr = (
                orig_single_nr if orig_single_nr != "" else ("0" if orig_batch_nr else "")
            )

    if new_single_nr != "":
        rec_nr_fields: Any = [new_batch_nr, new_single_nr]
    else:
        rec_nr_fields = new_batch_nr
    clean_ref = "".join([c for c in str(new_batch_nr) if c.isdigit()])
    new_rec_ref = clean_ref.zfill(5) if clean_ref else "00001"

    new_raw_segments = []
    in_inv_block = False
    keep_block = False
    current_inv_rec_nr = ""
    current_inv_copay_pct = 0.0
    current_inv_copay_flat = 0.0
    current_inv_zhe_zkz = ""  # Indicator from the original record's ZHE
    current_inv_gross = 0.0
    inv_block_segments: list[tuple[str, list[Any]]] = []
    written_ges_statuses = set()
    positions_inserted = False

    def make_ges_segment(st_code: str, st_b: float, st_z: float) -> str:
        st_inv = round(st_b - st_z, 2)
        if target_vk == "03":
            # In a co-payment claim, invoice total equals co-payment, and gross
            # total MUST be 0,00 (rule 1.3.13.5, otherwise payer error 30209).
            f1 = ContentHelper.format_decimal(st_z)
            f2 = ContentHelper.format_decimal(0.0)
            f3 = ContentHelper.format_decimal(st_z)
        else:
            f1 = ContentHelper.format_decimal(st_inv)
            f2 = ContentHelper.format_decimal(st_b)
            f3 = ContentHelper.format_decimal(st_z)
        return build_segment_string("GES", [st_code, f1, f2, f3])

    def format_pos_segment(pos: dict[str, Any]) -> tuple[str, list[Any]]:
        tag = pos.get("tag", "EHE")
        abr_code = str(pos.get("abr_code") or "26")
        code = str(pos.get("code", "59702"))
        tariff_kz = str(pos.get("tarif_kz", "00501"))
        service_date = str(pos.get("datum", datetime.datetime.now().strftime("%Y%m%d")))
        qty = float(pos.get("anzahl", 1.0))
        unit_price = float(pos.get("einzelbetrag", 0.0))
        copay = float(pos.get("zuzahlung", 0.0))

        code_val: Any = [abr_code, tariff_kz] if tariff_kz else abr_code

        if tag == "EHE":
            fields: list[Any] = [
                code_val,
                code,
                ContentHelper.format_decimal(qty),
                ContentHelper.format_decimal(unit_price),
                service_date,
                ContentHelper.format_decimal(copay),
            ]
        elif tag == "ENF":
            v_kz = str(pos.get("verordnungskz") or "01")
            fields = [
                v_kz,
                code_val,
                code,
                ContentHelper.format_decimal(qty),
                ContentHelper.format_decimal(unit_price),
                service_date,
                ContentHelper.format_decimal(copay),
            ]
        elif tag == "EHI":
            fields = [
                code_val,
                code,
                ContentHelper.format_decimal(qty),
                "",  # Quantity unit (optional)
                ContentHelper.format_decimal(unit_price),
                service_date,
                ContentHelper.format_decimal(copay),
            ]
        elif tag == "EKT":
            fields = [
                code_val,
                code,
                ContentHelper.format_decimal(qty),
                ContentHelper.format_decimal(unit_price),
                service_date,
            ]
        else:  # EHK, EHB, ESP
            fields = [
                code_val,
                code,
                ContentHelper.format_decimal(qty),
                ContentHelper.format_decimal(unit_price),
                ContentHelper.format_decimal(copay),
            ]
        return tag, fields

    for raw_seg in raw_segments:
        tag, fields = parse_segment_fields(raw_seg)

        if tag != "GES" and "00" in written_ges_statuses:
            active_statuses = set(
                (
                    []
                    if target_vk == "03"
                    else [code for code, val in gross_by_status.items() if val > 0]
                )
                + [code for code, val in copay_by_status.items() if val > 0]
            )
            for st_code in sorted(active_statuses):
                if st_code not in written_ges_statuses:
                    st_b = round(gross_by_status.get(st_code, 0.0), 2)
                    st_z = round(copay_by_status.get(st_code, 0.0), 2)
                    new_raw_segments.append(make_ges_segment(st_code, st_b, st_z))
                    written_ges_statuses.add(st_code)

        if tag == "UNB":
            curr_time_str = datetime.datetime.now().strftime("%H%M")
            if len(fields) > 3 and fields[3]:
                if isinstance(fields[3], list):
                    fields[3][0] = new_rec_date
                    if len(fields[3]) > 1:
                        fields[3][1] = curr_time_str
                elif isinstance(fields[3], str):
                    parts = fields[3].split(":")
                    if len(parts) > 1:
                        fields[3] = f"{new_rec_date}:{curr_time_str}"
                    else:
                        fields[3] = new_rec_date

            if len(fields) > 4:
                fields[4] = new_rec_ref

            month_str = (
                new_rec_date[4:6]
                if len(new_rec_date) >= 6
                else datetime.datetime.now().strftime("%m")
            )
            if len(fields) > 6 and fields[6]:
                if isinstance(fields[6], str) and len(fields[6]) >= 2:
                    fields[6] = fields[6][:-2] + month_str
                elif isinstance(fields[6], list) and len(fields[6]) > 0:
                    val = str(fields[6][0])
                    if len(val) >= 2:
                        fields[6][0] = val[:-2] + month_str

            new_raw_segments.append(build_segment_string(tag, fields))

        elif tag == "FKT":
            if len(fields) > 0:
                fields[0] = target_vk
            new_raw_segments.append(build_segment_string(tag, fields))

        elif tag == "REC":
            if len(fields) > 0:
                fields[0] = rec_nr_fields
            if len(fields) > 1:
                fields[1] = new_rec_date
            new_raw_segments.append(build_segment_string(tag, fields))

        elif tag == "GES":
            status_code = fields[0] if len(fields) > 0 else "00"
            if status_code == "00":
                new_raw_segments.append(make_ges_segment("00", total_gross_file, total_copay_file))
                written_ges_statuses.add("00")
            else:
                st_gross = round(gross_by_status.get(status_code, 0.0), 2)
                st_copay = round(copay_by_status.get(status_code, 0.0), 2)
                # Under VK 03 a status line only carries co-payment (gross is 0,00),
                # so omit lines with zero co-payment.
                if st_copay > 0 or (target_vk != "03" and st_gross > 0):
                    new_raw_segments.append(make_ges_segment(status_code, st_gross, st_copay))
                    written_ges_statuses.add(status_code)

        elif tag == "INV":
            in_inv_block = True
            current_inv_rec_nr = str(fields[3]) if len(fields) > 3 and fields[3] else ""
            keep_block = (selected_set is None) or (current_inv_rec_nr in selected_set)
            inv_block_segments = [(tag, fields)]
            current_inv_copay_pct = 0.0
            current_inv_copay_flat = 0.0
            current_inv_gross = 0.0
            current_inv_zhe_zkz = ""
            positions_inserted = False

        elif in_inv_block:
            if not keep_block:
                if tag == "BES":
                    in_inv_block = False
                    inv_block_segments = []
                continue

            rec_mod = _get_record_mod(current_inv_rec_nr, mods)

            # Insert modified position segments at EDIFACT segment location (before ZHE / DIA / BES)
            if (
                rec_mod
                and "positions" in rec_mod
                and not positions_inserted
                and tag
                in [
                    "ZHE",
                    "ZHI",
                    "ZHK",
                    "ZKT",
                    "ZHB",
                    "ZSP",
                    "DIA",
                    "BES",
                    "EHE",
                    "ENF",
                    "EHI",
                    "EHK",
                    "EKT",
                    "EHB",
                    "ESP",
                ]
            ):
                current_inv_gross = 0.0
                current_inv_copay_pct = 0.0
                for pos in rec_mod["positions"]:
                    p_tag, p_fields = format_pos_segment(pos)
                    inv_block_segments.append((p_tag, p_fields))
                    p_qty = float(pos.get("anzahl", 0.0))
                    p_unit = float(pos.get("einzelbetrag", 0.0))
                    p_copay = float(pos.get("zuzahlung", 0.0))
                    current_inv_gross += round(p_qty * p_unit, 2)
                    current_inv_copay_pct += round(p_qty * p_copay, 2)
                positions_inserted = True

            if tag in ["ZHE", "ZHI", "ZHK", "ZKT", "ZHB", "ZSP"]:
                # Same precedence as effective_copayment_indicator() so the written
                # indicator always agrees with the calculated amounts.
                zhe_original = str(fields[3]).strip() if len(fields) > 3 else ""
                current_inv_zhe_zkz = zhe_original
                if rec_mod and "zuzahlungskennzeichen" in rec_mod:
                    zkz_val = rec_mod.get("zuzahlungskennzeichen")
                elif copayment_indicator is not None:
                    zkz_val = copayment_indicator
                elif target_vk == "03":
                    zkz_val = zhe_original if zhe_original in ZKZ_OWN_VK03_CASE else "2"
                else:
                    zkz_val = None
                if zkz_val is not None and len(fields) > 3:
                    fields[3] = zkz_val
                inv_block_segments.append((tag, fields))

            elif tag in ["EHE", "ENF", "EHI", "EHK", "EKT", "EHB", "ESP"]:
                if rec_mod and "positions" in rec_mod:
                    # Skip original position segments (modified positions inserted above)
                    pass
                else:
                    qty = 0.0
                    copay_per_unit = 0.0
                    unit_price = 0.0
                    if tag == "EHE":
                        qty = (
                            float(str(fields[2]).replace(",", "."))
                            if len(fields) > 2 and fields[2]
                            else 0.0
                        )
                        unit_price = (
                            float(str(fields[3]).replace(",", "."))
                            if len(fields) > 3 and fields[3]
                            else 0.0
                        )
                        copay_per_unit = (
                            float(str(fields[5]).replace(",", "."))
                            if len(fields) > 5 and fields[5]
                            else 0.0
                        )
                    elif tag == "ENF":
                        qty = (
                            float(str(fields[3]).replace(",", "."))
                            if len(fields) > 3 and fields[3]
                            else 0.0
                        )
                        unit_price = (
                            float(str(fields[4]).replace(",", "."))
                            if len(fields) > 4 and fields[4]
                            else 0.0
                        )
                        copay_per_unit = (
                            float(str(fields[6]).replace(",", "."))
                            if len(fields) > 6 and fields[6]
                            else 0.0
                        )
                    elif tag == "EHI":
                        qty = (
                            float(str(fields[2]).replace(",", "."))
                            if len(fields) > 2 and fields[2]
                            else 0.0
                        )
                        unit_price = (
                            float(str(fields[4]).replace(",", "."))
                            if len(fields) > 4 and fields[4]
                            else 0.0
                        )
                        copay_per_unit = (
                            float(str(fields[6]).replace(",", "."))
                            if len(fields) > 6 and fields[6]
                            else 0.0
                        )
                    elif tag in ["EHK", "EKT", "EHB", "ESP"]:
                        qty = (
                            float(str(fields[2]).replace(",", "."))
                            if len(fields) > 2 and fields[2]
                            else 0.0
                        )
                        unit_price = (
                            float(str(fields[3]).replace(",", "."))
                            if len(fields) > 3 and fields[3]
                            else 0.0
                        )
                        copay_per_unit = (
                            float(str(fields[4]).replace(",", "."))
                            if len(fields) > 4 and fields[4]
                            else 0.0
                        )

                    current_inv_gross += round(qty * unit_price, 2)
                    current_inv_copay_pct += round(qty * copay_per_unit, 2)

                    if rec_mod and "tarifkennzeichen" in rec_mod:
                        # Override tariff code in composite field
                        c_f = fields[0]
                        if isinstance(c_f, list) and len(c_f) > 1:
                            c_f[1] = str(rec_mod["tarifkennzeichen"])
                        elif isinstance(c_f, str) and ":" in c_f:
                            parts = c_f.split(":")
                            fields[0] = [parts[0], str(rec_mod["tarifkennzeichen"])]

                    inv_block_segments.append((tag, fields))

            elif tag == "BES":
                # Keep original record number (URI field 4) verbatim without
                # stripping leading zeros (required by billing centers).
                uri_rec_nr = current_inv_rec_nr

                # Use record number without leading zeros only as fallback for
                # the individual invoice number (URI field 2, part 2, max 6 chars).
                fallback_single_nr = current_inv_rec_nr.lstrip("0") or "0"
                uri_single = (
                    orig_single_nr
                    if (orig_single_nr and orig_single_nr != "0")
                    else fallback_single_nr
                )

                if orig_batch_nr:
                    orig_rec_composite: Any = [orig_batch_nr, uri_single]
                elif ":" in orig_rec_nr:
                    parts = orig_rec_nr.split(":")
                    orig_rec_composite = [
                        parts[0],
                        parts[1] if (len(parts) > 1 and parts[1] != "0") else fallback_single_nr,
                    ]
                else:
                    orig_rec_composite = (
                        [orig_rec_nr, fallback_single_nr] if orig_rec_nr else orig_rec_nr
                    )

                uri_fields = [
                    orig_ik_le,
                    orig_rec_composite,
                    orig_rec_date,
                    uri_rec_nr,
                ]

                # Must use the same precedence as the ZHE pass above so a global
                # exemption indicator also zeros the flat co-payment.
                zkz = _record_copay_indicator(
                    rec_mod, copayment_indicator, target_vk, current_inv_zhe_zkz
                )
                current_inv_copay_flat = _record_flat_copay(zkz, rec_mod, fields, target_vk)

                if len(fields) > 0:
                    fields[0] = ContentHelper.format_decimal(current_inv_gross)

                if target_vk == "03":
                    tot_copay = round(current_inv_copay_pct + current_inv_copay_flat, 2)
                    gzf_fields = [
                        ContentHelper.format_decimal(tot_copay),
                        ContentHelper.format_decimal(current_inv_copay_pct),
                        ContentHelper.format_decimal(current_inv_copay_flat),
                    ]
                    for inv_tag, inv_f in inv_block_segments:
                        if inv_tag == "URI":
                            continue
                        new_raw_segments.append(build_segment_string(inv_tag, inv_f))
                        if inv_tag == "INV":
                            new_raw_segments.append(build_segment_string("URI", uri_fields))

                    # Always replace BES with GZF under VK 03: keeping both causes
                    # double-counting (rule 1.3.13.6), omitting GZF violates 1.3.12.1.
                    new_raw_segments.append(build_segment_string("GZF", gzf_fields))
                    in_inv_block = False
                    inv_block_segments = []
                else:
                    tot_copay = round(current_inv_copay_pct + current_inv_copay_flat, 2)
                    if len(fields) > 0:
                        fields[0] = ContentHelper.format_decimal(current_inv_gross)
                    if len(fields) > 1:
                        fields[1] = ContentHelper.format_decimal(tot_copay)
                    if len(fields) > 2:
                        fields[2] = ContentHelper.format_decimal(current_inv_copay_pct)
                    if len(fields) > 3:
                        fields[3] = ContentHelper.format_decimal(current_inv_copay_flat)

                    for inv_tag, inv_f in inv_block_segments:
                        if inv_tag == "URI":
                            continue
                        new_raw_segments.append(build_segment_string(inv_tag, inv_f))
                        if inv_tag == "INV":
                            new_raw_segments.append(build_segment_string("URI", uri_fields))
                    new_raw_segments.append(build_segment_string(tag, fields))
                    in_inv_block = False
                    inv_block_segments = []

            elif tag == "UNT":
                if in_inv_block and keep_block:
                    for inv_tag, inv_f in inv_block_segments:
                        new_raw_segments.append(build_segment_string(inv_tag, inv_f))
                    in_inv_block = False
                    inv_block_segments = []
                new_raw_segments.append(build_segment_string(tag, fields))

            else:
                inv_block_segments.append((tag, fields))

        elif tag == "UNT":
            new_raw_segments.append(build_segment_string(tag, fields))

        elif tag == "UNZ":
            if len(fields) > 1:
                fields[1] = new_rec_ref
            new_raw_segments.append(build_segment_string(tag, fields))

        else:
            new_raw_segments.append(build_segment_string(tag, fields))

    # Recalculate UNT segment counts (number of segments between UNH and UNT inclusive)
    final_segments: list[str] = []
    unh_seg_index = -1
    seg_counter = 0

    for seg_str in new_raw_segments:
        tag, fields = parse_segment_fields(seg_str)
        if tag == "UNH":
            unh_seg_index = len(final_segments)
            seg_counter = 1
            final_segments.append(_unh_to_current_version(seg_str))
        elif tag == "UNT":
            seg_counter += 1
            if len(fields) > 0:
                fields[0] = str(seg_counter).zfill(6)
            final_segments.append(build_segment_string(tag, fields))
            seg_counter = 0
        else:
            if unh_seg_index >= 0:
                seg_counter += 1
            final_segments.append(seg_str)

    return "\n".join(final_segments) + "\n"


# Corrections are new submissions and must be written in the current TA version
# even if the initial invoice used the previous version. Only the known 20 -> 21
# step in the UNH message identifier is upgraded; rule compliance is checked by
# the validator afterwards.
CURRENT_TA_VERSION = "21"
_PREV_TA_VERSION = "20"


def _unh_to_current_version(seg_str: str) -> str:
    """Upgrade ``UNH+00001+SLGA:20:0:0`` to ``21`` (SLGA/SLLA only, 20 -> 21 only)."""
    tag, fields = parse_segment_fields(seg_str)
    if len(fields) < 2:
        return seg_str
    msg_id = fields[1]
    parts = list(msg_id) if isinstance(msg_id, list) else str(msg_id).split(":")
    if len(parts) >= 2 and parts[0] in ("SLGA", "SLLA") and str(parts[1]) == _PREV_TA_VERSION:
        parts[1] = CURRENT_TA_VERSION
        fields[1] = parts if isinstance(msg_id, list) else ":".join(parts)
        return build_segment_string(tag, fields)
    return seg_str


def next_free_esol_number(*folder: Path | None) -> str:
    """Return the next free invoice number (highest ``ESOL<digits>`` number + 1).

    Counts any file starting with ``ESOL`` followed by digits (including
    ``ESOL0253_VK02``) and returns the number without leading zeros (e.g.
    ``"326"``) as used in REC; file names are zero-padded to ``ESOL0326`` when
    written. Non-existent directories are skipped.
    """
    highest = 0
    for directory in folder:
        if not directory or not Path(directory).is_dir():
            continue
        for file_entry in Path(directory).iterdir():
            match = re.match(r"ESOL(\d+)", file_entry.name, re.IGNORECASE)
            if match:
                highest = max(highest, int(match.group(1)))
    return str(highest + 1)


def generate_correction_file(
    input_path: Path,
    output_path: Path | None = None,
    target_vk: str = "03",
    selected_record_nr_list: list[str] | None = None,
    new_rec_nr: str | None = None,
    new_rec_date: str | None = None,
    copayment_indicator: str | None = None,
    out_dir: Path | None = None,
    record_modifications: dict[str, Any] | None = None,
    content_override: str | None = None,
) -> Path:
    """Read an ESOL file and write the generated correction/claim file.

    Args:
        input_path: Path to the original ESOL file.
        output_path: Optional explicit output file path.
        target_vk: Target processing code (``02``, ``03``, ``04``, ``10``).
        selected_belegnr_list: Optional filter of record numbers to include.
        new_rec_nr: Optional new invoice number.
        new_rec_date: Optional new invoice date (YYYYMMDD).
        zuzahlungskennzeichen: Optional global co-payment indicator override.
        out_dir: Optional target output directory.
        beleg_modifications: Optional per-record modification mapping.
        content_override: Optional pre-edited ESOL text written verbatim instead
            of regenerating (used by the correction editor when the user edited
            the preview manually).

    Returns:
        Path to the written ESOL correction file.
    """
    if not input_path.is_file():
        raise FileNotFoundError(tr("File not found: {input_path}").format(input_path=input_path))

    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        if new_rec_nr:
            batch_nr = new_rec_nr.split(":")[0]
            formatted_nr = (
                batch_nr.zfill(4) if (batch_nr.isdigit() and len(batch_nr) < 4) else batch_nr
            )
            output_filename = f"ESOL{formatted_nr}"
        else:
            output_filename = f"{input_path.name}_VK{target_vk}"
        output_path = out_dir / output_filename
    elif not output_path:
        if new_rec_nr:
            batch_nr = new_rec_nr.split(":")[0]
            formatted_nr = (
                batch_nr.zfill(4) if (batch_nr.isdigit() and len(batch_nr) < 4) else batch_nr
            )
            output_filename = f"ESOL{formatted_nr}"
        else:
            output_filename = f"{input_path.name}_VK{target_vk}"
        output_path = input_path.with_name(output_filename)

    if content_override is not None:
        new_content = content_override
    else:
        content = read_esol_file_text(input_path)
        new_content = generate_correction_esol(
            raw_content=content,
            target_vk=target_vk,
            selected_record_nr_list=selected_record_nr_list,
            new_rec_nr=new_rec_nr,
            new_rec_date=new_rec_date,
            copayment_indicator=copayment_indicator,
            record_modifications=record_modifications,
        )
    output_path.write_text(new_content, encoding="iso-8859-1")
    return output_path


def check_iso_8859_1(text: str) -> list[tuple[int, int, str]]:
    """Find characters that cannot be encoded in ISO-8859-1.

    Used before saving manually edited ESOL text (e.g. pasted from Word or
    Outlook containing curly quotes or en-dashes).

    Returns:
        List of 1-based ``(line, column, character)`` tuples.
    """
    findings: list[tuple[int, int, str]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        for col_no, ch in enumerate(line, start=1):
            try:
                ch.encode("iso-8859-1")
            except UnicodeEncodeError:
                findings.append((line_no, col_no, ch))
    return findings
