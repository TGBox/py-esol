"""ESOL Support Helper — Translation of validation errors, hotline action items,
ticket summaries, and plain-text EDIFACT recipe tree builder.
"""

import datetime
import html
from typing import Any

from py_esol.core import code_lists, prescription
from py_esol.core.correction import (
    format_date_german,
)
from py_esol.i18n import get_language, tr
from py_esol.parser.segment_tokenizer import SegmentTokenizer

# Mapping from rule IDs / keywords to readable explanations and hotline actions
ERROR_TRANSLATION_MAP: dict[str, dict[str, str]] = {
    "R_FKT_01": {
        "title": tr("Processing code invalid"),
        "explanation": tr(
            "The processing code (FKT) does not meet the requirements "
            "for initial billing or correction."
        ),
        "action": tr(
            "Ask the customer to check the billing type (initial billing VK 01, "
            "supplementary claim VK 02/03, correction VK 04) in the master data."
        ),
    },
    "R_IK_01": {
        "title": tr("Institution code (IK) check digit wrong"),
        "explanation": tr(
            "The institution code (IK) of the health insurer or service provider "
            "contains a typo or an invalid check digit."
        ),
        "action": tr(
            "Check the IK of the payer or service provider in the customer master data "
            "for typos and correct it."
        ),
    },
    "R_GES_01": {
        "title": tr("Total mismatch (GES)"),
        "explanation": tr(
            "The invoice or co-payment total in the GES segment does not match "
            "the sum of the individual records (BES)."
        ),
        "action": tr(
            "Open the file in the correction editor or have invoice amounts/co-payments "
            "recalculated."
        ),
    },
    "R_ZHE_01": {
        "title": tr("Contradictory co-payment indicator"),
        "explanation": tr(
            "The patient is marked as exempt from co-payment, "
            "but co-payment amounts were calculated (or vice versa)."
        ),
        "action": tr(
            "Check the co-payment status (exempt / required) on the prescription "
            "and adjust it in the record editor."
        ),
    },
    "R_DATE_LOGIC": {
        "title": tr("Implausible date"),
        "explanation": tr(
            "The treatment date is after the invoice date "
            "or the prescription date is in the future."
        ),
        "action": tr("Check treatment and prescription dates in the prescription form for typos."),
    },
    "R_SEG_SYNTAX": {
        "title": tr("Syntax error in EDIFACT segment"),
        "explanation": tr("A segment contains an invalid number of fields or wrong separators."),
        "action": tr("Check the segment structure or convert the file again via 'UTF-8 -> ISO'."),
    },
}

# Default fallback for unknown errors
DEFAULT_ERROR_TRANSLATION: dict[str, str] = {
    "title": tr("Technical validation issue"),
    "explanation": tr("A segment or content rule was violated."),
    "action": tr(
        "Check the affected record number and error message "
        "and adjust in the correction editor if necessary."
    ),
}


def translate_error(error_msg: str) -> dict[str, str]:
    """Translate a technical error message into plain text with a hotline action.

    Args:
        error_msg: Raw technical validation error message.

    Returns:
        Dictionary with ``title``, ``explanation``, and ``action``.
    """
    if not error_msg:
        return DEFAULT_ERROR_TRANSLATION

    msg_upper = error_msg.upper()

    for key, data in ERROR_TRANSLATION_MAP.items():
        if key in msg_upper:
            return data

    if " IK" in f" {msg_upper}" or "INSTITUTION" in msg_upper:
        return ERROR_TRANSLATION_MAP["R_IK_01"]
    if (
        "GES" in msg_upper
        or "SUMME" in msg_upper
        or "BETRAG" in msg_upper
        or " SUM" in msg_upper
        or "AMOUNT" in msg_upper
    ):
        return ERROR_TRANSLATION_MAP["R_GES_01"]
    if (
        "ZUZ" in msg_upper
        or "BEFREI" in msg_upper
        or "ZHE" in msg_upper
        or "CO-PAY" in msg_upper
        or "EXEMPT" in msg_upper
    ):
        return ERROR_TRANSLATION_MAP["R_ZHE_01"]
    if "DATUM" in msg_upper or "DATE" in msg_upper:
        return ERROR_TRANSLATION_MAP["R_DATE_LOGIC"]

    # Generic fallback preserving the original error message
    return {
        "title": tr("Validation error"),
        "explanation": tr("Technical detail error: {error_msg}").format(error_msg=error_msg),
        "action": tr("Check the record data or contact second-level development."),
    }


def generate_ticket_summary(
    file_name: str, validation_errors: list[str], records_summary: list[dict[str, Any]]
) -> str:
    """Generate a structured plain-text summary for ticket trackers and hotline notes.

    Args:
        file_name: Name or path of the inspected ESOL file.
        validation_errors: List of formatted validation error strings.
        belege_summary: List of parsed record summary dictionaries.

    Returns:
        Formatted multi-line plain-text report.
    """
    now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    total_records = len(records_summary)
    total_gross = sum(b.get("brutto", 0.0) for b in records_summary)
    total_copay = sum(b.get("total_zuzahlung", 0.0) for b in records_summary)

    lines = [
        "==================================================",
        tr("          ESOL SUPPORT TICKET REPORT             "),
        "==================================================",
        tr("Created on:         {now_str}").format(now_str=now_str),
        tr("Source file:        {file_name}").format(file_name=file_name),
        tr("Number of records:  {total_records}").format(total_records=total_records),
        tr("Gross grand total:  {total_gross:.2f} €")
        .format(total_gross=total_gross)
        .replace(".", ","),
        tr("Total co-payment:   {total_copayment:.2f} €")
        .format(total_copayment=total_copay)
        .replace(".", ","),
        tr("Status:             {v2}").format(
            v2="⚠️ FEHLERHAFT" if validation_errors else "✅ GÜLTIG"
        ),
        "--------------------------------------------------",
    ]

    if validation_errors:
        lines.append(tr("\n[ERRORS FOUND & RECOMMENDED ACTIONS]"))
        for idx, err in enumerate(validation_errors, start=1):
            trans = translate_error(err)
            lines.append(tr("\nError #{idx}: {title}").format(idx=idx, title=trans["title"]))
            lines.append(tr("  Technical log: {err}").format(err=err))
            lines.append(
                tr("  What happened? {explanation}").format(explanation=trans["explanation"])
            )
            lines.append(tr("  👉 What to do? {action}").format(action=trans["action"]))
    else:
        lines.append(
            tr("\nNo validation errors found. The file complies with all checked guidelines.")
        )

    if records_summary:
        lines.append("\n--------------------------------------------------")
        lines.append(tr("[PRESCRIPTION OVERVIEW]"))
        for rec in records_summary:
            rec_nr = rec.get("belegnr", "-")
            name = f"{rec.get('nachname', '')}, {rec.get('vorname', '')}".strip(", ")
            gross = f"{rec.get('brutto', 0.0):.2f} €".replace(".", ",")
            copay = f"{rec.get('total_zuzahlung', 0.0):.2f} €".replace(".", ",")
            lines.append(
                tr(
                    "\n- Record no. {b_nr} | Patient: {name} | Gross: {gross} | Co-payment: {zuz}"
                ).format(b_nr=rec_nr, name=name, gross=gross, zuz=copay)
            )
            for line in prescription.prescription_text_lines(rec):
                lines.append(f"    {line}")
            for hint in rec.get("verordnung_hinweise") or []:
                lines.append(f"    ! [{hint.get('stufe', 'info').upper()}] {hint.get('text', '')}")

    lines.append("\n==================================================")
    return "\n".join(lines)


def generate_html_report(
    file_name: str,
    validation_errors: list[str],
    records_summary: list[dict[str, Any]],
    anonymization_header: list[str] | None = None,
) -> str:
    """Create a standalone formatted HTML validation report.

    Args:
        file_name: Name or path of the inspected ESOL file.
        validation_errors: List of formatted validation error strings.
        belege_summary: List of parsed record summary dictionaries.
        anonymisierung_kopf: Optional lines from ``Anonymizer.bericht()`` placed
            at the top of the report so recipients know whether missing names
            are intentional or a data error.

    Returns:
        Complete HTML document string.
    """
    now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    total_records = len(records_summary)
    total_gross = sum(b.get("brutto", 0.0) for b in records_summary)
    total_copay = sum(b.get("total_zuzahlung", 0.0) for b in records_summary)
    status_class = "error" if validation_errors else "success"

    # Place anonymization notice at the top of the report
    anon_html = ""
    if anonymization_header:
        items = "".join(
            f"<li>{html.escape(line.strip())}</li>"
            for line in anonymization_header[1:]
            if line.strip()
        )
        anon_html = (
            f'<div class="anon"><strong>{html.escape(anonymization_header[0])}</strong>'
            f"<ul>{items}</ul></div>"
        )

    status_text = tr("INVALID") if validation_errors else tr("VALID")

    errors_html = ""
    if validation_errors:
        errors_html += "<h2>" + html.escape(tr("Errors found & recommended actions")) + "</h2>"
        for err in validation_errors:
            trans = translate_error(err)
            cause_label = html.escape(tr("Cause:"))
            action_label = html.escape(tr("What to do?"))
            errors_html += f"""
            <div class="error-card">
                <h3>⚠️ {html.escape(trans["title"])}</h3>
                <p><strong>Log:</strong> <code>{html.escape(err)}</code></p>
                <p><strong>{cause_label}</strong> {html.escape(trans["explanation"])}</p>
                <p class="action-box">
                    <strong>👉 {action_label}</strong> {html.escape(trans["action"])}
                </p>
            </div>
            """

    table_rows = ""
    for rec in records_summary:
        rec_nr = html.escape(str(rec.get("belegnr", "-")))
        name = html.escape(f"{rec.get('nachname', '')}, {rec.get('vorname', '')}".strip(", "))
        gross = f"{rec.get('brutto', 0.0):.2f} €".replace(".", ",")
        copay = f"{rec.get('total_zuzahlung', 0.0):.2f} €".replace(".", ",")

        rx = rec.get("verordnung") or {}
        rx_date = html.escape(rx.get("verordnungsdatum_text", "—") if not rx.get("fehlt") else "—")
        rx_type = html.escape(str(rx.get("verordnungsart", "") or "—"))
        rx_grp = html.escape(str(rx.get("diagnosegruppe", "") or "—"))
        physician = html.escape(rx.get("arzt_text", "—") if not rx.get("fehlt") else "—")
        diag = html.escape(
            "; ".join(d.get("code", "") for d in (rec.get("diagnosen") or [])) or "—"
        )
        tr_summary = rec.get("behandlung") or {}
        period = html.escape(str(tr_summary.get("zeitraum_text", "—")))
        days = tr_summary.get("anzahl_behandlungstage", 0)

        hints = rec.get("verordnung_hinweise") or []
        hint_html = ""
        if hints:
            items = "".join(
                f'<li class="h-{html.escape(h.get("stufe", "info"))}">'
                f"{html.escape(h.get('text', ''))}</li>"
                for h in hints
            )
            hint_html = (
                f'<tr class="hinweis-row"><td colspan="9">'
                f'<ul class="hinweise">{items}</ul></td></tr>'
            )

        # Sub-row: payer plain text and, where available, prescription needs for
        # diagnoses from the lookup tables (not stored in the record itself).
        context_parts: list[str] = []
        payer_ik = str(rec.get("kostentraeger_ik") or "").strip()
        if payer_ik:
            context_parts.append(html.escape(tr("Payer: ") + code_lists.describe_ik(payer_ik)))
        for diag_item in rec.get("diagnosen") or []:
            req = code_lists.prescription_requirement(diag_item.get("code"))
            if req["text"]:
                context_parts.append(html.escape(f"{diag_item.get('code', '')}: {req['text']}"))
        context_html = ""
        if context_parts:
            context_html = (
                '<tr class="sub"><td></td><td colspan="8">'
                + " &nbsp;·&nbsp; ".join(context_parts)
                + "</td></tr>"
            )

        table_rows += (
            f"<tr><td>{rec_nr}</td><td>{name}</td><td>{rx_date}</td><td>{rx_type}</td>"
            f'<td>{rx_grp}</td><td>{diag}</td><td class="nowrap">{physician}</td>'
            f'<td class="num">{gross}</td><td class="num">{copay}</td></tr>'
            f'<tr class="sub"><td></td><td colspan="8">'
            + html.escape(
                tr("Treatment: {period} ({days} treatment days)").format(period=period, days=days)
            )
            + "</td></tr>"
            f"{context_html}"
            f"{hint_html}"
        )

    return f"""<!DOCTYPE html>
<html lang="{get_language()}">
<head>
<meta charset="UTF-8">
<title>{html.escape(tr("ESOL check report"))} - {html.escape(file_name)}</title>
<style>
    body {{
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        background-color: #f4f6f9; color: #333; margin: 20px;
    }}
    .container {{
        max-width: 950px; margin: 0 auto; background: #fff; padding: 25px;
        border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1);
    }}
    h1 {{ color: #1a365d; border-bottom: 2px solid #e2e8f0; padding-bottom: 10px; }}
    .kpi-grid {{ display: flex; gap: 15px; margin: 20px 0; }}
    .kpi-card {{
        flex: 1; background: #edf2f7; padding: 15px; border-radius: 6px; text-align: center;
    }}
    .kpi-card .num {{ font-size: 20px; font-weight: bold; color: #2b6cb0; margin-top: 5px; }}
    .status-badge {{
        display: inline-block; padding: 6px 12px; border-radius: 4px;
        font-weight: bold; color: #fff;
    }}
    .status-badge.error {{ background-color: #e53e3e; }}
    .status-badge.success {{ background-color: #38a169; }}
    .anon {{ background-color: #fffbea; border-left: 4px solid #d69e2e;
             padding: 8px 12px; margin: 10px 0; font-size: 0.85em; }}
    .anon ul {{ margin: 4px 0 0 18px; padding: 0; }}
    .error-card {{
        background: #fff5f5; border-left: 4px solid #e53e3e; padding: 12px;
        margin-bottom: 15px; border-radius: 4px;
    }}
    .action-box {{ background: #feebc8; padding: 8px; border-radius: 4px; color: #744210; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 15px; font-size: 13px; }}
    th, td {{
        padding: 8px 10px; text-align: left; border-bottom: 1px solid #e2e8f0; vertical-align: top;
    }}
    th {{ background-color: #ebf8ff; color: #2c5282; }}
    td.num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
    td.nowrap {{ white-space: nowrap; }}
    tr.sub td {{ border-bottom: none; padding-top: 0; color: #718096; font-size: 12px; }}
    tr.hinweis-row td {{ padding-top: 0; }}
    ul.hinweise {{ margin: 0 0 6px 0; padding-left: 18px; font-size: 12px; }}
    ul.hinweise li.h-fehler {{ color: #c53030; font-weight: 600; }}
    ul.hinweise li.h-warnung {{ color: #b7791f; }}
    ul.hinweise li.h-info {{ color: #4a5568; }}
    .tablewrap {{ overflow-x: auto; }}
</style>
</head>
<body>
<div class="container">
    <h1>📄 {html.escape(tr("ESOL Support & Check Report"))}</h1>
    <p>
        <strong>{html.escape(tr("Source file:"))}</strong> {html.escape(file_name)} |
        <strong>{html.escape(tr("Created on:"))}</strong> {now_str}
    </p>
    {anon_html}
    <p>
        {html.escape(tr("Status:"))}
        <span class="status-badge {status_class}">{status_text}</span>
    </p>

    <div class="kpi-grid">
        <div class="kpi-card">
            <div>{html.escape(tr("Records"))}</div>
            <div class="num">{total_records}</div>
        </div>
        <div class="kpi-card">
            <div>{html.escape(tr("Grand total"))}</div>
            <div class="num">{total_gross:.2f} €</div>
        </div>
        <div class="kpi-card">
            <div>{html.escape(tr("Total co-payment"))}</div>
            <div class="num">{total_copay:.2f} €</div>
        </div>
    </div>

    {errors_html}

    <h2>{html.escape(tr("Prescription & record overview"))}</h2>
    <div class="tablewrap">
    <table>
        <thead>
            <tr>
                <th>{tr("Record no.")}</th>
                <th>{tr("Insured person")}</th>
                <th>{tr("Prescribed on")}</th>
                <th>{tr("Presc. type")}</th>
                <th>{tr("Diag. group")}</th><th>ICD-10</th><th>{tr("Physician")}</th>
                <th>{tr("Gross (€)")}</th><th>{tr("Co-payment (€)")}</th>
            </tr>
        </thead>
        <tbody>
            {table_rows}
        </tbody>
    </table>
    </div>
</div>
</body>
</html>
"""


# Domain labels for EDIFACT segments in the recipe tree
_SEGMENT_LABEL_MAP: dict[str, str] = {
    "UNB": tr("Payload header segment (UNB)"),
    "UNH": tr("Message (UNH)"),
    "FKT": tr("Function key / billing procedure (FKT)"),
    "REC": tr("Invoice data (REC)"),
    "UST": tr("Sales tax (UST)"),
    "SKO": tr("Discount (SKO)"),
    "GES": tr("Total by status (GES)"),
    "NAM": tr("Practice / provider name (NAM)"),
    "INV": tr("Prescription / billing record (INV)"),
    "URI": tr("Original invoice reference (URI)"),
    "NAD": tr("Insured person data (NAD)"),
    "IMG": tr("Image/attachment reference (IMG)"),
    "EVO": tr("Electronic prescription (EVO)"),
    "TXT": tr("Free text (TXT)"),
    "MWS": tr("Value added tax (MWS)"),
    "ZHE": tr("Prescription data remedies (ZHE)"),
    "ZHI": tr("Prescription data aids (ZHI)"),
    "ZHK": tr("Prescription data home nursing (ZHK)"),
    "ZHH": tr("Prescription data household help (ZHH)"),
    "ZKT": tr("Prescription data patient transport (ZKT)"),
    "ZHB": tr("Prescription data midwife care (ZHB)"),
    "ZSP": tr("Prescription data SAPV (ZSP)"),
    "EHE": tr("Remedy item (EHE)"),
    "ENF": tr("Additional costs / travel allowance (ENF)"),
    "EHI": tr("Aid item (EHI)"),
    "EHK": tr("Home nursing item (EHK)"),
    "EKT": tr("Patient transport item (EKT)"),
    "EHB": tr("Midwife item (EHB)"),
    "ESP": tr("SAPV item (ESP)"),
    "DIA": tr("Diagnosis ICD-10 (DIA)"),
    "SKZ": tr("Approval (SKZ)"),
    "BES": tr("Record total & co-payment (BES)"),
    "GZF": tr("Co-payment claim (GZF)"),
    "UNT": tr("Message trailer (UNT)"),
    "UNZ": tr("Payload trailer (UNZ)"),
}

# Segments grouped into container nodes inside an INV block
_DIAGNOSIS_SEGMENTS = ("DIA",)
_APPROVAL_SEGMENTS = ("SKZ",)
_TOTAL_SEGMENTS = ("BES", "GZF")


class _IdGen:
    """Generate unique, deterministic node IDs for the Treeview."""

    def __init__(self) -> None:
        self._n = 0

    def next(self, prefix: str = "n") -> str:
        """Return the next sequential node ID with the given *prefix*."""
        self._n += 1
        return f"{prefix}{self._n}"


def _node(
    ids: _IdGen, tag: str, label: str, details: str = "", raw: str = "", prefix: str = "n"
) -> dict[str, Any]:
    return {
        "id": ids.next(prefix),
        "tag": tag,
        "label": label,
        "details": details,
        "raw": raw,
        "children": [],
    }


def _field_children(
    ids: _IdGen, tag: str, fields: list[Any], raw: str, msg_type: str = ""
) -> list[dict[str, Any]]:
    """Build one child node per populated segment field, labeled via SchemaRegistry."""
    children = []
    for row in prescription.segment_field_rows(tag, fields, message_type=msg_type or None):
        children.append(
            _node(ids, tag, f"{row['index']}. {row['name']}", row["value"], "", prefix="f")
        )
    return children


def _segment_summary(tag: str, fields: list[Any], msg_type: str = "") -> str:
    """Build a short summary string for a segment's detail column."""

    def g(i: int) -> str:
        if len(fields) <= i or fields[i] in (None, ""):
            return ""
        return (
            ":".join(str(x) for x in fields[i]) if isinstance(fields[i], list) else str(fields[i])
        )

    if tag == "UNB":
        return " | ".join(
            p
            for p in [
                tr("Sender: {v2}").format(v2=code_lists.describe_ik(g(1))) if g(1) else "",
                tr("Recipient: {v2}").format(v2=code_lists.describe_ik(g(2))) if g(2) else "",
                tr("Created: {v2}").format(v2=g(3)) if g(3) else "",
                tr("Interchange reference: {v2}").format(v2=g(4)) if g(4) else "",
            ]
            if p
        )
    if tag == "FKT":
        return " | ".join(
            p
            for p in [
                tr("VK {v2}").format(v2=code_lists.describe("verarbeitungskennzeichen", g(0)))
                if g(0)
                else "",
                tr("IK service provider: {v2}").format(v2=g(2)) if g(2) else "",
                tr("Payer: {v2}").format(v2=code_lists.describe_ik(g(3))) if g(3) else "",
                # Only show health insurer when it differs from payer (usually identical)
                tr("Health insurer: {v2}").format(v2=code_lists.describe_ik(g(4)))
                if g(4) and g(4) != g(3)
                else "",
            ]
            if p
        )
    if tag == "REC":
        return " | ".join(
            p
            for p in [
                tr("Invoice no.: {v2}").format(v2=g(0)) if g(0) else "",
                tr("Invoice date: {v2}").format(v2=format_date_german(g(1))) if g(1) else "",
            ]
            if p
        )
    if tag == "GES":
        return " | ".join(
            p
            for p in [
                tr("Status: {v2}").format(v2=code_lists.describe("summenstatus", g(0)))
                if g(0)
                else "",
                tr("Gross: {v2}").format(v2=prescription.format_amount(g(1))) if g(1) else "",
                tr("Invoice amount: {v2}").format(v2=prescription.format_amount(g(2)))
                if g(2)
                else "",
                tr("Co-payment: {v2}").format(v2=prescription.format_amount(g(3))) if g(3) else "",
            ]
            if p
        )
    if tag == "NAM":
        return g(0)
    if tag == "NAD":
        name = ", ".join(p for p in [g(0), g(1)] if p)
        dob = format_date_german(g(2))
        return " | ".join(p for p in [name, tr("b. {birth}").format(birth=dob) if dob else ""] if p)
    if tag == "DIA":
        code, text = g(0), g(1)
        summary = f"{code}  —  {text}" if text else code
        # Prescription need from KBV master file (explains Annex 2 or Annex 3)
        req = code_lists.prescription_requirement(code)
        if req["text"]:
            summary += f"  |  {req['text']}"
        return summary
    if tag == "SKZ":
        return " | ".join(
            p
            for p in [
                tr("Indicator: {v2}").format(v2=g(0)) if g(0) else "",
                tr("of {v2}").format(v2=format_date_german(g(1))) if g(1) else "",
                tr("Type: {v2}").format(v2=g(2)) if g(2) else "",
            ]
            if p
        )
    if tag == "BES":
        return " | ".join(
            p
            for p in [
                tr("Gross: {v2}").format(v2=prescription.format_amount(g(0))) if g(0) else "",
                tr("Total co-payment: {v2}").format(v2=prescription.format_amount(g(1)))
                if g(1)
                else "",
                tr("percentage: {v2}").format(v2=prescription.format_amount(g(2))) if g(2) else "",
                tr("flat: {v2}").format(v2=prescription.format_amount(g(3))) if g(3) else "",
            ]
            if p
        )
    if tag == "GZF":
        return " | ".join(
            p
            for p in [
                tr("Total claim: {v2}").format(v2=prescription.format_amount(g(0))) if g(0) else "",
                tr("percentage: {v2}").format(v2=prescription.format_amount(g(1))) if g(1) else "",
                tr("flat: {v2}").format(v2=prescription.format_amount(g(2))) if g(2) else "",
            ]
            if p
        )
    if tag in ("UNH", "UNT", "UNZ"):
        return " | ".join(x for x in (g(0), g(1)) if x)

    if tag in prescription.POSITIONS_SEGMENTS:
        pos_info = _position_from_fields(tag, fields)
        code = pos_info.get("code", "")
        abr = pos_info.get("abr_code", "")
        tariff = pos_info.get("tarif_kz", "")
        desc = code_lists.lookup_position(code, abr or tariff)
        code_label = (
            tr("Item {code} — {bez}").format(code=code, bez=desc)
            if desc
            else tr("Item {code}").format(code=code)
        )
        parts = [code_label]
        if pos_info.get("datum"):
            parts.append(tr("on {v2}").format(v2=format_date_german(pos_info["datum"])))
        if pos_info.get("anzahl"):
            parts.append(
                tr("Quantity: {v2}").format(v2=prescription.format_quantity(pos_info["anzahl"]))
            )
        if pos_info.get("einzelbetrag"):
            parts.append(
                tr("Unit: {v2}").format(v2=prescription.format_amount(pos_info["einzelbetrag"]))
            )
        if pos_info.get("gesamtbetrag"):
            parts.append(
                tr("Total: {v2}").format(v2=prescription.format_amount(pos_info["gesamtbetrag"]))
            )
        return " | ".join(parts)

    # Fallback: concatenate up to the first 4 populated schema-labeled fields
    rows = prescription.segment_field_rows(tag, fields, message_type=msg_type or None)
    return " | ".join(f"{r['name']}: {r['value']}" for r in rows[:4])


def _zhe_node(ids: _IdGen, tag: str, fields: list[Any], raw: str) -> dict[str, Any]:
    """Build an expandable plain-text tree node for prescription data."""
    label = _SEGMENT_LABEL_MAP.get(tag, f"Verordnungsdaten ({tag})")

    if tag != "ZHE":
        node = _node(ids, tag, label, _segment_summary(tag, fields), raw)
        node["children"] = _field_children(ids, tag, fields, raw)
        return node

    z = prescription.decode_zhe(fields)
    summary = " | ".join(
        p
        for p in [
            tr("Prescription of {prescription_date_text}").format(
                prescription_date_text=z["verordnungsdatum_text"]
            )
            if z["verordnungsdatum"]
            else "",
            z["arzt_text"] if z["arzt_text"] != "—" else "",
            tr("Prescription type {prescription_type}").format(
                prescription_type=z["verordnungsart"]
            )
            if z["verordnungsart"]
            else "",
            tr("Diagnosis group {diagnosis_group}").format(diagnosis_group=z["diagnosegruppe"])
            if z["diagnosegruppe"]
            else "",
        ]
        if p
    )

    node = _node(ids, tag, label, summary, raw)

    rows: list[tuple[str, str]] = [
        (tr("Prescription date"), z["verordnungsdatum_text"]),
        (tr("Practice site number (BSNR)"), z["bsnr"] or "—"),
        (tr("Lifetime physician number (LANR)"), z["lanr"] or "—"),
        (tr("Prescription type"), z["verordnungsart_text"]),
        (tr("Diagnosis group"), z["diagnosegruppe_text"]),
        (tr("Leading symptoms"), z["leitsymptomatik_text"]),
    ]
    if z["ind_leitsymptomatik"]:
        rows.append((tr("Individual leading symptoms"), z["ind_leitsymptomatik"]))
    rows += [
        (tr("Therapy frequency"), z["therapiefrequenz_text"]),
        (tr("Therapy report"), z["therapiebericht_text"]),
        (tr("Home visit"), z["hausbesuch_text"]),
        (tr("Urgent need for treatment"), z["dringlich_text"]),
        (tr("Remedy area"), z["heilmittelbereich_text"]),
        (tr("Prescription particularities"), z["verordnungsbesonderheiten_text"]),
        (tr("Accident indicator"), z["unfallkennzeichen_text"]),
        (tr("BVG / Other / SER"), z["bvg_text"]),
        (tr("Co-payment indicator"), z["zuzahlungskennzeichen_text"]),
    ]

    for name, value in rows:
        node["children"].append(_node(ids, tag, name, value, "", prefix="f"))

    return node


def _services_node(
    ids: _IdGen, positions: list[dict[str, Any]], billing_code: str
) -> dict[str, Any] | None:
    """Group treatment items into service nodes with individual appointments as children."""
    if not positions:
        return None

    groups = prescription.group_positions(positions)
    summary = prescription.treatment_summary(positions)

    # Service provider group (billing code + tariff indicator) in plain text.
    # The tariff indicator is attached to positions rather than the record header.
    tariff_kz = next((str(g.get("tarif_kz") or "") for g in groups if g.get("tarif_kz")), "")
    code = billing_code or next(
        (str(g.get("abr_code") or "") for g in groups if g.get("abr_code")), ""
    )
    provider = prescription.provider_group(code, tariff_kz)

    detail = tr(
        "{period_text} | {count_treatment_days} treatment days | {count_positions} individual items"
    ).format(
        period_text=summary["zeitraum_text"],
        count_treatment_days=summary["anzahl_behandlungstage"],
        count_positions=summary["anzahl_positionen"],
    )
    if provider["text"]:
        detail += tr(" | Service provider group: {text}").format(text=provider["text"])

    root = _node(
        ids,
        "LEISTUNGEN",
        tr("Services / course of treatment ({n_groups} service types)").format(
            n_groups=len(groups)
        ),
        detail,
        prefix="l",
    )

    for grp in groups:
        plain_text = grp.get("code_klartext") or code_lists.NO_PLAIN_TEXT
        legal_basis = prescription.legal_basis_suffix(plain_text, grp.get("code_grundlage", ""))
        grp_node = _node(
            ids,
            grp["tag"],
            f"{grp['tag']} {grp['code']} — {plain_text}"
            + (f"  [{legal_basis}]" if legal_basis else ""),
            tr(
                "{count_appointments}× | {period_text} | unit {v2} | total {v3} | co-payment {v4}"
            ).format(
                count_appointments=grp["anzahl_termine"],
                period_text=grp["zeitraum_text"],
                v2=prescription.format_amount(grp["einzelbetrag"]),
                v3=prescription.format_amount(grp["betrag_gesamt"]),
                v4=prescription.format_amount(grp["zuzahlung_gesamt"]),
            ),
            prefix="lg",
        )
        for appt in grp.get("termine", []):
            grp_node["children"].append(
                _node(
                    ids,
                    grp["tag"],
                    prescription.format_date(appt.get("datum")) or tr("no date"),
                    tr("Quantity {v2} × {v3} = {v4} | Co-payment {v5}").format(
                        v2=prescription.format_quantity(appt.get("anzahl")),
                        v3=prescription.format_amount(appt.get("einzelbetrag")),
                        v4=prescription.format_amount(appt.get("gesamtbetrag")),
                        v5=prescription.format_amount(
                            appt.get("zuzahlung_gesamt", appt.get("zuzahlung"))
                        ),
                    ),
                    prefix="lt",
                )
            )
        root["children"].append(grp_node)

    return root


def parse_esol_tree_nodes(raw_content: str) -> list[dict[str, Any]]:
    """Parse raw ESOL content into a hierarchical node tree for the recipe viewer.

    Structure:
        UNB
        Message 1 (SLGA) -> FKT, REC, GES..., NAM, UNT
        Message 2 (SLLA) -> FKT, REC
                            Prescription / Record <No>
                                Insured person (NAD)
                                Prescription data (ZHE) -> one row per field
                                Diagnoses (DIA)
                                Approval (SKZ)
                                Services -> Service type -> Appointments
                                Record total (BES/GZF)
                            UNT
        UNZ

    Returns:
        List of root tree node dictionaries (``{id, tag, label, details, raw, children}``).
    """
    tokenizer = SegmentTokenizer()
    raw_segments = tokenizer.tokenize_segments(raw_content)

    ids = _IdGen()
    tree: list[dict[str, Any]] = []

    msg_node: dict[str, Any] | None = None
    msg_type = ""
    msg_index = 0
    inv_node: dict[str, Any] | None = None
    inv_state: dict[str, Any] = {}

    def flush_inv() -> None:
        """Append collected sub-nodes of the active INV block in fixed display order."""
        nonlocal inv_node, inv_state
        if inv_node is None:
            return

        if inv_state.get("versicherter"):
            inv_node["children"].append(inv_state["versicherter"])
        if inv_state.get("verordnung"):
            inv_node["children"].append(inv_state["verordnung"])
        if inv_state.get("diagnosen"):
            dia_root = _node(
                ids,
                "DIA",
                tr("Diagnoses ({n_diagnoses})").format(n_diagnoses=len(inv_state["diagnosen"])),
                " ; ".join(d["details"] for d in inv_state["diagnosen"]),
                prefix="d",
            )
            dia_root["children"] = inv_state["diagnosen"]
            inv_node["children"].append(dia_root)
        if inv_state.get("genehmigung"):
            inv_node["children"].extend(inv_state["genehmigung"])
        if inv_state.get("weitere"):
            inv_node["children"].extend(inv_state["weitere"])

        services = _services_node(
            ids, inv_state.get("positions", []), inv_state.get("abrechnungscode", "")
        )
        if services:
            inv_node["children"].append(services)

        if inv_state.get("abschluss"):
            inv_node["children"].extend(inv_state["abschluss"])

        # Enrich the INV node detail line with key prescription attributes
        z = inv_state.get("zhe_decoded")
        extra = []
        if z:
            if z.get("verordnungsdatum"):
                extra.append(
                    tr("Prescription of {prescription_date_text}").format(
                        prescription_date_text=z["verordnungsdatum_text"]
                    )
                )
            if z.get("diagnosegruppe"):
                extra.append(
                    tr("Diagnosis group {diagnosis_group}").format(
                        diagnosis_group=z["diagnosegruppe"]
                    )
                )
            if z.get("verordnungsart"):
                extra.append(
                    tr("Prescription type {prescription_type}").format(
                        prescription_type=z["verordnungsart"]
                    )
                )
        if inv_state.get("positions"):
            tr_summary = prescription.treatment_summary(inv_state["positions"])
            extra.append(
                tr("{count_treatment_days} treatment days").format(
                    count_treatment_days=tr_summary["anzahl_behandlungstage"]
                )
            )
        if extra:
            inv_node["details"] = inv_node["details"] + " | " + " | ".join(extra)

        inv_node = None
        inv_state = {}

    for raw_seg in raw_segments:
        parsed = tokenizer.parse_segment(raw_seg)
        tag = parsed.get("tag", "")
        fields = parsed.get("fields", [])
        raw = raw_seg.strip()
        if not tag:
            continue

        # ---------------- Interchange envelope ----------------
        if tag == "UNB":
            flush_inv()
            msg_node = None
            n = _node(ids, tag, _SEGMENT_LABEL_MAP[tag], _segment_summary(tag, fields), raw)
            n["children"] = _field_children(ids, tag, fields, raw)
            n["children"].extend(_extra_children(ids, tag, fields))
            tree.append(n)
            continue

        if tag == "UNZ":
            flush_inv()
            msg_node = None
            n = _node(ids, tag, _SEGMENT_LABEL_MAP[tag], _segment_summary(tag, fields), raw)
            n["children"] = _field_children(ids, tag, fields, raw)
            tree.append(n)
            continue

        if tag == "UNH":
            flush_inv()
            msg_index += 1
            msg_type_val = ""
            if len(fields) > 1:
                raw_t = fields[1]
                msg_type_val = str(raw_t[0]) if isinstance(raw_t, list) and raw_t else str(raw_t)
            msg_type = msg_type_val
            ref = str(fields[0]) if fields else ""
            msg_node = _node(
                ids,
                tag,
                tr("Message {msg_index}{v2}").format(
                    msg_index=msg_index, v2=f" — {msg_type_val}" if msg_type_val else ""
                ),
                tr("Reference: {ref}").format(ref=ref),
                raw,
                prefix="m",
            )
            tree.append(msg_node)
            continue

        if tag == "UNT":
            flush_inv()
            n = _node(
                ids, tag, _SEGMENT_LABEL_MAP[tag], _segment_summary(tag, fields, msg_type), raw
            )
            (msg_node["children"] if msg_node else tree).append(n)
            msg_type = ""
            continue

        # ---------------- INV block start ----------------
        if tag == "INV":
            flush_inv()
            record_nr = str(fields[3]) if len(fields) > 3 else ""
            ins_nr = str(fields[0]) if len(fields) > 0 else ""
            status = str(fields[1]) if len(fields) > 1 else ""
            inv_node = _node(
                ids,
                tag,
                tr("Prescription / record {v2}").format(v2=record_nr or "(ohne Nr.)"),
                " | ".join(
                    p
                    for p in [
                        tr("Record no.: {record_nr}").format(record_nr=record_nr)
                        if record_nr
                        else "",
                        tr("Insurance no.: {ins_nr}").format(ins_nr=ins_nr) if ins_nr else "",
                        tr("Status: {status}").format(status=status) if status else "",
                    ]
                    if p
                ),
                raw,
                prefix="inv",
            )
            inv_state = {
                "positions": [],
                "diagnosen": [],
                "genehmigung": [],
                "weitere": [],
                "abschluss": [],
                "abrechnungscode": "",
            }
            (msg_node["children"] if msg_node else tree).append(inv_node)
            continue

        # ---------------- Segments inside an INV block ----------------
        if inv_node is not None:
            if tag == "NAD":
                inv_state["versicherter"] = _build_simple_node(ids, tag, fields, raw, msg_type)
                continue

            if tag in prescription.PRESCRIPTION_SEGMENTS:
                inv_state["verordnung"] = _zhe_node(ids, tag, fields, raw)
                if tag == "ZHE":
                    inv_state["zhe_decoded"] = prescription.decode_zhe(fields)
                continue

            if tag in _DIAGNOSIS_SEGMENTS:
                inv_state["diagnosen"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
                continue

            if tag in _APPROVAL_SEGMENTS:
                inv_state["genehmigung"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
                continue

            if tag in prescription.POSITIONS_SEGMENTS:
                pos = _position_from_fields(tag, fields)
                if not inv_state["abrechnungscode"] and pos.get("abr_code"):
                    inv_state["abrechnungscode"] = pos["abr_code"]
                inv_state["positions"].append(pos)
                continue

            if tag in _TOTAL_SEGMENTS:
                inv_state["abschluss"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
                continue

            inv_state["weitere"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
            continue

        # ---------------- Message-level segments ----------------
        n = _build_simple_node(ids, tag, fields, raw, msg_type)
        (msg_node["children"] if msg_node else tree).append(n)

    flush_inv()
    return tree


def _build_simple_node(
    ids: _IdGen, tag: str, fields: list[Any], raw: str, msg_type: str = ""
) -> dict[str, Any]:
    """Build a standard node with plain-text label, summary, and field children."""
    node = _node(
        ids,
        tag,
        _SEGMENT_LABEL_MAP.get(tag, f"Segment ({tag})"),
        _segment_summary(tag, fields, msg_type),
        raw,
    )
    node["children"] = _field_children(ids, tag, fields, raw, msg_type)
    node["children"].extend(_extra_children(ids, tag, fields))
    return node


def _extra_children(ids: _IdGen, tag: str, fields: list[Any]) -> list[dict[str, Any]]:
    """Build supplementary lookup child nodes (DIA, FKT, UNB, item positions).

    Returns an empty list when nothing is found in the code lists without
    guessing any values.
    """

    def g(i: int) -> str:
        if len(fields) <= i or fields[i] in (None, ""):
            return ""
        return (
            ":".join(str(x) for x in fields[i]) if isinstance(fields[i], list) else str(fields[i])
        )

    children: list[dict[str, Any]] = []

    if tag == "DIA":
        lines = code_lists.prescription_requirement_lines(g(0))
        if lines:
            node = _node(ids, tag, tr("Prescription requirement"), lines[0], "", prefix="vb")
            for line in lines[1:]:
                node["children"].append(_node(ids, tag, line, "", "", prefix="vb"))
            children.append(node)
        return children

    if tag in ("FKT", "UNB"):
        # FKT: service provider, payer, health insurer.
        # UNB: interchange sender and recipient.
        ik_fields = (
            ((2, tr("IK service provider")), (3, tr("IK payer")), (4, tr("IK health insurer")))
            if tag == "FKT"
            else ((1, tr("Sender")), (2, tr("Recipient")))
        )
        seen: list[str] = []
        for index, label in ik_fields:
            ik = g(index).strip()
            if not ik or ik in seen:
                continue
            seen.append(ik)
            lines = code_lists.ik_lines(ik)
            if not lines:
                continue
            node = _node(ids, tag, label, lines[0], "", prefix="ik")
            for line in lines[1:]:
                node["children"].append(_node(ids, tag, line, "", "", prefix="ik"))
            children.append(node)
        return children

    if tag in prescription.POSITIONS_SEGMENTS:
        pos_info = _position_from_fields(tag, fields)
        code = pos_info.get("code", "")
        abr = pos_info.get("abr_code", "")
        if code:
            info = code_lists.position_info(code, abr)
            if info.get("bezeichnung"):
                node = _node(
                    ids, tag, tr("Service description"), info["bezeichnung"], "", prefix="pos"
                )
                if info.get("bereich"):
                    node["children"].append(
                        _node(ids, tag, tr("Area / group"), info["bereich"], "", prefix="pos")
                    )
                if info.get("grundlage"):
                    basis_text = (
                        tr("Blank prescription (§ 125a)")
                        if info["grundlage"] == "125a"
                        else tr("Standard care (§ 125)")
                    )
                    node["children"].append(
                        _node(ids, tag, tr("Type of care"), basis_text, "", prefix="pos")
                    )
                children.append(node)
        return children

    return children


def _position_from_fields(tag: str, fields: list[Any]) -> dict[str, Any]:
    """Build the same position dictionary format as ``parse_esol_records_summary``."""

    def g(i: int) -> str:
        if len(fields) <= i or fields[i] in (None, ""):
            return ""
        return (
            ":".join(str(x) for x in fields[i]) if isinstance(fields[i], list) else str(fields[i])
        )

    def num(i: int) -> float:
        try:
            return float(g(i).replace(",", ".")) if g(i) else 0.0
        except ValueError:
            return 0.0

    provider_index = 1 if tag == "ENF" else 0
    provider_raw = fields[provider_index] if len(fields) > provider_index else ""
    if isinstance(provider_raw, list):
        abr = str(provider_raw[0]) if provider_raw else ""
        tariff = str(provider_raw[1]) if len(provider_raw) > 1 else ""
    else:
        parts = str(provider_raw).split(":")
        abr = parts[0]
        tariff = parts[1] if len(parts) > 1 else ""

    # Field indices per segment type (identical to parse_esol_records_summary)
    layouts: dict[str, dict[str, int | None]] = {
        "EHE": {"code": 1, "anzahl": 2, "einzel": 3, "datum": 4, "zuz": 5},
        "ENF": {"code": 2, "anzahl": 3, "einzel": 4, "datum": 5, "zuz": 6},
        "EHI": {"code": 1, "anzahl": 2, "einzel": 4, "datum": 5, "zuz": 6},
        "EHK": {"code": 1, "anzahl": 2, "einzel": 3, "datum": None, "zuz": 4},
        "ESP": {"code": 1, "anzahl": 2, "einzel": 3, "datum": None, "zuz": 4},
        "EKT": {"code": 1, "anzahl": 2, "einzel": 3, "datum": 4, "zuz": None},
        "EHB": {"code": 1, "anzahl": 2, "einzel": 3, "datum": None, "zuz": None},
    }
    layout = layouts.get(tag, {"code": 1, "anzahl": 2, "einzel": 3, "datum": 4, "zuz": 5})

    count_idx = layout["anzahl"]
    single_idx = layout["einzel"]
    zuz_idx = layout["zuz"]
    code_idx = layout["code"]
    date_idx = layout["datum"]

    qty = num(count_idx) if count_idx is not None else 0.0
    unit_price = num(single_idx) if single_idx is not None else 0.0
    copay = num(zuz_idx) if zuz_idx is not None else 0.0

    return {
        "tag": tag,
        "code": g(code_idx) if code_idx is not None else "",
        "abr_code": abr,
        "tarif_kz": tariff,
        "datum": g(date_idx) if date_idx is not None else "",
        "anzahl": qty,
        "einzelbetrag": unit_price,
        "gesamtbetrag": round(qty * unit_price, 2),
        "zuzahlung": copay,
        "zuzahlung_gesamt": round(qty * copay, 2),
        "raw_fields": fields,
    }
