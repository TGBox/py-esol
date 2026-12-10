"""
ESOL Support Helper — Übersetzung von Validierungsfehlern, Hotline-Handlungsempfehlungen,
Ticket-Zusammenfassungen und EDIFACT-Klartext-Baumdarstellung.
"""

import datetime
import html
from typing import Any, Dict, List, Optional, Tuple

from py_esol.core import code_lists as codelisten
from py_esol.core import prescription as vo
from py_esol.core.correction import format_date_german, parse_esol_belege_summary, read_esol_file_text
from py_esol.parser.segment_tokenizer import SegmentTokenizer
from py_esol.i18n import get_language, tr


# Mapping von Regel-IDs/Schlüsselbegriffen zu lesbaren Erklärungen und Hotline-Handlungen
ERROR_TRANSLATION_MAP: Dict[str, Dict[str, str]] = {
    "R_FKT_01": {
        "title": tr("Processing code invalid"),
        "explanation": tr("The processing code (FKT) does not meet the requirements for initial billing or correction."),
        "action": tr("Ask the customer to check the billing type (initial billing VK 01, supplementary claim VK 02/03, correction VK 04) in the master data."),
    },
    "R_IK_01": {
        "title": tr("Institution code (IK) check digit wrong"),
        "explanation": tr("The institution code (IK) of the health insurer or service provider contains a typo or an invalid check digit."),
        "action": tr("Check the IK of the payer or service provider in the customer master data for typos and correct it."),
    },
    "R_GES_01": {
        "title": tr("Total mismatch (GES)"),
        "explanation": tr("The invoice or co-payment total in the GES segment does not match the sum of the individual records (BES)."),
        "action": tr("Open the file in the correction editor or have invoice amounts/co-payments recalculated."),
    },
    "R_ZHE_01": {
        "title": tr("Contradictory co-payment indicator"),
        "explanation": tr("The patient is marked as exempt from co-payment, but co-payment amounts were calculated (or vice versa)."),
        "action": tr("Check the co-payment status (exempt / required) on the prescription and adjust it in the record editor."),
    },
    "R_DATE_LOGIC": {
        "title": tr("Implausible date"),
        "explanation": tr("The treatment date is after the invoice date or the prescription date is in the future."),
        "action": tr("Check treatment and prescription dates in the prescription form for typos."),
    },
    "R_SEG_SYNTAX": {
        "title": tr("Syntax error in EDIFACT segment"),
        "explanation": tr("A segment contains an invalid number of fields or wrong separators."),
        "action": tr("Check the segment structure or convert the file again via 'UTF-8 -> ISO'."),
    },
}

# Standard-Fallback für unbekannte Fehler
DEFAULT_ERROR_TRANSLATION: Dict[str, str] = {
    "title": tr("Technical validation issue"),
    "explanation": tr("A segment or content rule was violated."),
    "action": tr("Check the affected record number and error message and adjust in the correction editor if necessary."),
}


def translate_error(error_msg: str) -> Dict[str, str]:
    """
    Übersetzt eine technische Fehlermeldung in verständlichen Klartext mit Hotline-Handlungsempfehlung.
    """
    if not error_msg:
        return DEFAULT_ERROR_TRANSLATION

    msg_upper = error_msg.upper()

    for key, data in ERROR_TRANSLATION_MAP.items():
        if key in msg_upper:
            return data

    if " IK" in f" {msg_upper}" or "INSTITUTION" in msg_upper:
        return ERROR_TRANSLATION_MAP["R_IK_01"]
    if "GES" in msg_upper or "SUMME" in msg_upper or "BETRAG" in msg_upper or " SUM" in msg_upper or "AMOUNT" in msg_upper:
        return ERROR_TRANSLATION_MAP["R_GES_01"]
    if "ZUZ" in msg_upper or "BEFREI" in msg_upper or "ZHE" in msg_upper or "CO-PAY" in msg_upper or "EXEMPT" in msg_upper:
        return ERROR_TRANSLATION_MAP["R_ZHE_01"]
    if "DATUM" in msg_upper or "DATE" in msg_upper:
        return ERROR_TRANSLATION_MAP["R_DATE_LOGIC"]

    # Generischer Rückfallwert mit der Originalmeldung
    return {
        "title": tr("Validation error"),
        "explanation": tr("Technical detail error: {error_msg}").format(error_msg=error_msg),
        "action": tr("Check the record data or contact second-level development."),
    }


def generate_ticket_summary(file_name: str, validation_errors: List[str], belege_summary: List[Dict[str, Any]]) -> str:
    """
    Generiert eine strukturierte Text-Zusammenfassung für Ticketsysteme (z. B. Jira, ServiceNow, Hotline-Notes).
    """
    now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    total_belege = len(belege_summary)
    total_brutto = sum(b.get("brutto", 0.0) for b in belege_summary)
    total_zuzahlung = sum(b.get("total_zuzahlung", 0.0) for b in belege_summary)

    lines = [
        "==================================================",
        tr("          ESOL SUPPORT TICKET REPORT             "),
        "==================================================",
        tr("Created on:         {now_str}").format(now_str=now_str),
        tr("Source file:        {file_name}").format(file_name=file_name),
        tr("Number of records:  {total_belege}").format(total_belege=total_belege),
        tr("Gross grand total:  {total_brutto:.2f} €").format(total_brutto=total_brutto).replace(".", ","),
        tr("Total co-payment:   {total_zuzahlung:.2f} €").format(total_zuzahlung=total_zuzahlung).replace(".", ","),
        tr("Status:             {v2}").format(v2='⚠️ FEHLERHAFT' if validation_errors else '✅ GÜLTIG'),
        "--------------------------------------------------",
    ]

    if validation_errors:
        lines.append(tr("\n[ERRORS FOUND & RECOMMENDED ACTIONS]"))
        for idx, err in enumerate(validation_errors, start=1):
            trans = translate_error(err)
            lines.append(tr("\nError #{idx}: {title}").format(idx=idx, title=trans['title']))
            lines.append(tr("  Technical log: {err}").format(err=err))
            lines.append(tr("  What happened? {explanation}").format(explanation=trans['explanation']))
            lines.append(tr("  👉 What to do? {action}").format(action=trans['action']))
    else:
        lines.append(tr("\nNo validation errors found. The file complies with all checked guidelines."))

    if belege_summary:
        lines.append("\n--------------------------------------------------")
        lines.append(tr("[PRESCRIPTION OVERVIEW]"))
        for b in belege_summary:
            b_nr = b.get("belegnr", "-")
            name = f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", ")
            brutto = f"{b.get('brutto', 0.0):.2f} €".replace(".", ",")
            zuz = f"{b.get('total_zuzahlung', 0.0):.2f} €".replace(".", ",")
            lines.append(tr("\n- Record no. {b_nr} | Patient: {name} | Gross: {brutto} | Co-payment: {zuz}").format(b_nr=b_nr, name=name, brutto=brutto, zuz=zuz))
            for zeile in vo.verordnung_textzeilen(b):
                lines.append(f"    {zeile}")
            for h in b.get("verordnung_hinweise") or []:
                lines.append(f"    ! [{h.get('stufe', 'info').upper()}] {h.get('text', '')}")

    lines.append("\n==================================================")
    return "\n".join(lines)


def generate_html_report(file_name: str, validation_errors: List[str],
                        belege_summary: List[Dict[str, Any]],
                        anonymisierung_kopf: Optional[List[str]] = None) -> str:
    """
    Erstellt einen eigenständigen, formatierten HTML-Prüfbericht.

    anonymisierung_kopf: Zeilen aus Anonymisierer.bericht(). Sie stehen im
    Kopf des Berichts, damit der Empfänger weiß, ob ein fehlender Name
    Absicht ist oder ein Datenfehler.
    """
    now_str = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    total_belege = len(belege_summary)
    total_brutto = sum(b.get("brutto", 0.0) for b in belege_summary)
    total_zuzahlung = sum(b.get("total_zuzahlung", 0.0) for b in belege_summary)
    status_class = "error" if validation_errors else "success"

    # Hinweis auf die Anonymisierung in den Kopf des Berichts
    anon_html = ""
    if anonymisierung_kopf:
        punkte = "".join(f"<li>{html.escape(z.strip())}</li>"
                         for z in anonymisierung_kopf[1:] if z.strip())
        anon_html = (
            f'<div class="anon"><strong>{html.escape(anonymisierung_kopf[0])}</strong>'
            f'<ul>{punkte}</ul></div>'
        )

    status_text = tr("INVALID") if validation_errors else tr("VALID")

    errors_html = ""
    if validation_errors:
        errors_html += "<h2>" + html.escape(tr("Errors found & recommended actions")) + "</h2>"
        for err in validation_errors:
            trans = translate_error(err)
            errors_html += f"""
            <div class="error-card">
                <h3>⚠️ {html.escape(trans['title'])}</h3>
                <p><strong>Log:</strong> <code>{html.escape(err)}</code></p>
                <p><strong>{html.escape(tr("Cause:"))}</strong> {html.escape(trans['explanation'])}</p>
                <p class="action-box"><strong>👉 {html.escape(tr("What to do?"))}</strong> {html.escape(trans['action'])}</p>
            </div>
            """

    table_rows = ""
    for b in belege_summary:
        b_nr = html.escape(str(b.get("belegnr", "-")))
        name = html.escape(f"{b.get('nachname', '')}, {b.get('vorname', '')}".strip(", "))
        brutto = f"{b.get('brutto', 0.0):.2f} €".replace(".", ",")
        zuz = f"{b.get('total_zuzahlung', 0.0):.2f} €".replace(".", ",")

        z = b.get("verordnung") or {}
        vo_datum = html.escape(z.get("verordnungsdatum_text", "—") if not z.get("fehlt") else "—")
        vo_art = html.escape(str(z.get("verordnungsart", "") or "—"))
        vo_grp = html.escape(str(z.get("diagnosegruppe", "") or "—"))
        arzt = html.escape(z.get("arzt_text", "—") if not z.get("fehlt") else "—")
        dia = html.escape("; ".join(d.get("code", "") for d in (b.get("diagnosen") or [])) or "—")
        ub = b.get("behandlung") or {}
        zeitraum = html.escape(str(ub.get("zeitraum_text", "—")))
        tage = ub.get("anzahl_behandlungstage", 0)

        hinweise = b.get("verordnung_hinweise") or []
        hint_html = ""
        if hinweise:
            items = "".join(
                f"<li class=\"h-{html.escape(h.get('stufe', 'info'))}\">{html.escape(h.get('text', ''))}</li>"
                for h in hinweise
            )
            hint_html = f'<tr class="hinweis-row"><td colspan="9"><ul class="hinweise">{items}</ul></td></tr>'

        # Zusatzzeile: Kostenträger im Klartext und, falls hinterlegt, der
        # Verordnungsbedarf der Diagnosen. Beides steht nicht im Beleg, sondern
        # kommt aus den Nachschlagetabellen.
        kontext: List[str] = []
        ktr = str(b.get("kostentraeger_ik") or "").strip()
        if ktr:
            kontext.append(html.escape(tr("Payer: ") + codelisten.describe_ik(ktr)))
        for d in (b.get("diagnosen") or []):
            bedarf = codelisten.verordnungsbedarf(d.get("code"))
            if bedarf["text"]:
                kontext.append(
                    html.escape(f"{d.get('code', '')}: {bedarf['text']}")
                )
        kontext_html = ""
        if kontext:
            kontext_html = (
                f'<tr class="sub"><td></td><td colspan="8">'
                + " &nbsp;·&nbsp; ".join(kontext)
                + "</td></tr>"
            )

        table_rows += (
            f"<tr><td>{b_nr}</td><td>{name}</td><td>{vo_datum}</td><td>{vo_art}</td>"
            f"<td>{vo_grp}</td><td>{dia}</td><td class=\"nowrap\">{arzt}</td>"
            f"<td class=\"num\">{brutto}</td><td class=\"num\">{zuz}</td></tr>"
            f"<tr class=\"sub\"><td></td><td colspan=\"8\">"
            + html.escape(tr("Treatment: {zeitraum} ({tage} treatment days)").format(zeitraum=zeitraum, tage=tage))
            + "</td></tr>"
            f"{kontext_html}"
            f"{hint_html}"
        )

    return f"""<!DOCTYPE html>
<html lang="{get_language()}">
<head>
<meta charset="UTF-8">
<title>{html.escape(tr("ESOL check report"))} - {html.escape(file_name)}</title>
<style>
    body {{ font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; background-color: #f4f6f9; color: #333; margin: 20px; }}
    .container {{ max-width: 950px; margin: 0 auto; background: #fff; padding: 25px; border-radius: 8px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }}
    h1 {{ color: #1a365d; border-bottom: 2px solid #e2e8f0; padding-bottom: 10px; }}
    .kpi-grid {{ display: flex; gap: 15px; margin: 20px 0; }}
    .kpi-card {{ flex: 1; background: #edf2f7; padding: 15px; border-radius: 6px; text-align: center; }}
    .kpi-card .num {{ font-size: 20px; font-weight: bold; color: #2b6cb0; margin-top: 5px; }}
    .status-badge {{ display: inline-block; padding: 6px 12px; border-radius: 4px; font-weight: bold; color: #fff; }}
    .status-badge.error {{ background-color: #e53e3e; }}
    .status-badge.success {{ background-color: #38a169; }}
    .anon {{ background-color: #fffbea; border-left: 4px solid #d69e2e;
             padding: 8px 12px; margin: 10px 0; font-size: 0.85em; }}
    .anon ul {{ margin: 4px 0 0 18px; padding: 0; }}
    .error-card {{ background: #fff5f5; border-left: 4px solid #e53e3e; padding: 12px; margin-bottom: 15px; border-radius: 4px; }}
    .action-box {{ background: #feebc8; padding: 8px; border-radius: 4px; color: #744210; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 15px; font-size: 13px; }}
    th, td {{ padding: 8px 10px; text-align: left; border-bottom: 1px solid #e2e8f0; vertical-align: top; }}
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
    <p><strong>{html.escape(tr("Source file:"))}</strong> {html.escape(file_name)} | <strong>{html.escape(tr("Created on:"))}</strong> {now_str}</p>
    {anon_html}
    <p>{html.escape(tr("Status:"))} <span class="status-badge {status_class}">{status_text}</span></p>

    <div class="kpi-grid">
        <div class="kpi-card"><div>{html.escape(tr("Records"))}</div><div class="num">{total_belege}</div></div>
        <div class="kpi-card"><div>{html.escape(tr("Grand total"))}</div><div class="num">{total_brutto:.2f} €</div></div>
        <div class="kpi-card"><div>{html.escape(tr("Total co-payment"))}</div><div class="num">{total_zuzahlung:.2f} €</div></div>
    </div>

    {errors_html}

    <h2>{html.escape(tr("Prescription & record overview"))}</h2>
    <div class="tablewrap">
    <table>
        <thead>
            <tr>
                <th>{tr("Record no.")}</th><th>{tr("Insured person")}</th><th>{tr("Prescribed on")}</th><th>{tr("Presc. type")}</th>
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


# Fachübersetzung von EDIFACT Segmenten für den Rezept-Baum
_SEGMENT_LABEL_MAP: Dict[str, str] = {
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

# Segmente, die innerhalb eines INV-Blocks in Sammelknoten zusammengefasst werden
_DIAGNOSE_SEGMENTE = ("DIA",)
_GENEHMIGUNG_SEGMENTE = ("SKZ",)
_ABSCHLUSS_SEGMENTE = ("BES", "GZF")


class _IdGen:
    """Vergibt eindeutige, stabile Knoten-IDs für den Treeview."""

    def __init__(self) -> None:
        self._n = 0

    def next(self, prefix: str = "n") -> str:
        self._n += 1
        return f"{prefix}{self._n}"


def _node(ids: _IdGen, tag: str, label: str, details: str = "", raw: str = "",
          prefix: str = "n") -> Dict[str, Any]:
    return {
        "id": ids.next(prefix),
        "tag": tag,
        "label": label,
        "details": details,
        "raw": raw,
        "children": [],
    }


def _field_children(ids: _IdGen, tag: str, fields: List[Any], raw: str,
                    msg_type: str = "") -> List[Dict[str, Any]]:
    """Ein Unterknoten je belegtem Segmentfeld, benannt nach der SchemaRegistry."""
    children = []
    for row in vo.segment_field_rows(tag, fields, message_type=msg_type or None):
        children.append(
            _node(ids, tag, f"{row['index']}. {row['name']}", row["value"], "", prefix="f")
        )
    return children


def _segment_summary(tag: str, fields: List[Any], msg_type: str = "") -> str:
    """Kurzfassung eines Segments für die Detailspalte."""
    def g(i: int) -> str:
        if len(fields) <= i or fields[i] in (None, ""):
            return ""
        return ":".join(str(x) for x in fields[i]) if isinstance(fields[i], list) else str(fields[i])

    if tag == "UNB":
        return " | ".join(p for p in [
            tr("Sender: {v2}").format(v2=codelisten.describe_ik(g(1))) if g(1) else "",
            tr("Recipient: {v2}").format(v2=codelisten.describe_ik(g(2))) if g(2) else "",
            tr("Created: {v2}").format(v2=g(3)) if g(3) else "",
            tr("Interchange reference: {v2}").format(v2=g(4)) if g(4) else "",
        ] if p)
    if tag == "FKT":
        return " | ".join(p for p in [
            tr("VK {v2}").format(v2=codelisten.describe('verarbeitungskennzeichen', g(0))) if g(0) else "",
            tr("IK service provider: {v2}").format(v2=g(2)) if g(2) else "",
            tr("Payer: {v2}").format(v2=codelisten.describe_ik(g(3))) if g(3) else "",
            # Die Krankenkasse nur nennen, wenn sie vom Kostenträger abweicht —
            # in den meisten Dateien steht dort dasselbe IK.
            tr("Health insurer: {v2}").format(v2=codelisten.describe_ik(g(4))) if g(4) and g(4) != g(3) else "",
        ] if p)
    if tag == "REC":
        return " | ".join(p for p in [
            tr("Invoice no.: {v2}").format(v2=g(0)) if g(0) else "",
            tr("Invoice date: {v2}").format(v2=format_date_german(g(1))) if g(1) else "",
        ] if p)
    if tag == "GES":
        return " | ".join(p for p in [
            tr("Status: {v2}").format(v2=codelisten.describe('summenstatus', g(0))) if g(0) else "",
            tr("Gross: {v2}").format(v2=vo.fmt_betrag(g(1))) if g(1) else "",
            tr("Invoice amount: {v2}").format(v2=vo.fmt_betrag(g(2))) if g(2) else "",
            tr("Co-payment: {v2}").format(v2=vo.fmt_betrag(g(3))) if g(3) else "",
        ] if p)
    if tag == "NAM":
        return g(0)
    if tag == "NAD":
        name = ", ".join(p for p in [g(0), g(1)] if p)
        geb = format_date_german(g(2))
        return " | ".join(p for p in [name, tr("b. {geb}").format(geb=geb) if geb else ""] if p)
    if tag == "DIA":
        code, text = g(0), g(1)
        zusammenfassung = f"{code}  —  {text}" if text else code
        # Verordnungsbedarf aus der KBV-Stammdatei Heilmittelanlagen: erklärt,
        # ob der Code in Anlage 2 oder 3 steht.
        bedarf = codelisten.verordnungsbedarf(code)
        if bedarf["text"]:
            zusammenfassung += f"  |  {bedarf['text']}"
        return zusammenfassung
    if tag == "SKZ":
        return " | ".join(p for p in [
            tr("Indicator: {v2}").format(v2=g(0)) if g(0) else "",
            tr("of {v2}").format(v2=format_date_german(g(1))) if g(1) else "",
            tr("Type: {v2}").format(v2=g(2)) if g(2) else "",
        ] if p)
    if tag == "BES":
        return " | ".join(p for p in [
            tr("Gross: {v2}").format(v2=vo.fmt_betrag(g(0))) if g(0) else "",
            tr("Total co-payment: {v2}").format(v2=vo.fmt_betrag(g(1))) if g(1) else "",
            tr("percentage: {v2}").format(v2=vo.fmt_betrag(g(2))) if g(2) else "",
            tr("flat: {v2}").format(v2=vo.fmt_betrag(g(3))) if g(3) else "",
        ] if p)
    if tag == "GZF":
        return " | ".join(p for p in [
            tr("Total claim: {v2}").format(v2=vo.fmt_betrag(g(0))) if g(0) else "",
            tr("percentage: {v2}").format(v2=vo.fmt_betrag(g(1))) if g(1) else "",
            tr("flat: {v2}").format(v2=vo.fmt_betrag(g(2))) if g(2) else "",
        ] if p)
    if tag in ("UNH", "UNT", "UNZ"):
        return " | ".join(x for x in (g(0), g(1)) if x)

    if tag in vo.POSITIONS_SEGMENTE:
        p_info = _position_from_fields(tag, fields)
        code = p_info.get("code", "")
        abr = p_info.get("abr_code", "")
        tarif = p_info.get("tarif_kz", "")
        bez = codelisten.lookup_position(code, abr or tarif)
        text_code = tr("Item {code} — {bez}").format(code=code, bez=bez) if bez else tr("Item {code}").format(code=code)
        parts = [text_code]
        if p_info.get("datum"):
            parts.append(tr("on {v2}").format(v2=format_date_german(p_info['datum'])))
        if p_info.get("anzahl"):
            parts.append(tr("Quantity: {v2}").format(v2=vo.fmt_menge(p_info['anzahl'])))
        if p_info.get("einzelbetrag"):
            parts.append(tr("Unit: {v2}").format(v2=vo.fmt_betrag(p_info['einzelbetrag'])))
        if p_info.get("gesamtbetrag"):
            parts.append(tr("Total: {v2}").format(v2=vo.fmt_betrag(p_info['gesamtbetrag'])))
        return " | ".join(parts)

    # Rückfall: alle belegten Felder benannt aneinanderreihen
    rows = vo.segment_field_rows(tag, fields, message_type=msg_type or None)
    return " | ".join(f"{r['name']}: {r['value']}" for r in rows[:4])


def _zhe_node(ids: _IdGen, tag: str, fields: List[Any], raw: str) -> Dict[str, Any]:
    """Verordnungsdaten als aufklappbarer Klartext-Knoten."""
    label = _SEGMENT_LABEL_MAP.get(tag, f"Verordnungsdaten ({tag})")

    if tag != "ZHE":
        node = _node(ids, tag, label, _segment_summary(tag, fields), raw)
        node["children"] = _field_children(ids, tag, fields, raw)
        return node

    z = vo.decode_zhe(fields)
    summary = " | ".join(p for p in [
        tr("Prescription of {verordnungsdatum_text}").format(verordnungsdatum_text=z['verordnungsdatum_text']) if z["verordnungsdatum"] else "",
        z["arzt_text"] if z["arzt_text"] != "—" else "",
        tr("Prescription type {verordnungsart}").format(verordnungsart=z['verordnungsart']) if z["verordnungsart"] else "",
        tr("Diagnosis group {diagnosegruppe}").format(diagnosegruppe=z['diagnosegruppe']) if z["diagnosegruppe"] else "",
    ] if p)

    node = _node(ids, tag, label, summary, raw)

    zeilen: List[Tuple[str, str]] = [
        (tr("Prescription date"), z["verordnungsdatum_text"]),
        (tr("Practice site number (BSNR)"), z["bsnr"] or "—"),
        (tr("Lifetime physician number (LANR)"), z["lanr"] or "—"),
        (tr("Prescription type"), z["verordnungsart_text"]),
        (tr("Diagnosis group"), z["diagnosegruppe_text"]),
        (tr("Leading symptoms"), z["leitsymptomatik_text"]),
    ]
    if z["ind_leitsymptomatik"]:
        zeilen.append((tr("Individual leading symptoms"), z["ind_leitsymptomatik"]))
    zeilen += [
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

    for name, value in zeilen:
        node["children"].append(_node(ids, tag, name, value, "", prefix="f"))

    return node


def _leistungen_node(ids: _IdGen, positions: List[Dict[str, Any]],
                     abrechnungscode: str) -> Optional[Dict[str, Any]]:
    """Behandlungspositionen gruppiert, Einzeltermine als Unterknoten."""
    if not positions:
        return None

    gruppen = vo.gruppiere_positionen(positions)
    uebersicht = vo.behandlungsuebersicht(positions)

    # Leistungserbringergruppe (Abrechnungscode + Tarifkennzeichen) im Klartext.
    # Das Tarifkennzeichen hängt an den Positionen, nicht am Beleg.
    tarif_kz = next((str(g.get("tarif_kz") or "") for g in gruppen if g.get("tarif_kz")), "")
    code = abrechnungscode or next(
        (str(g.get("abr_code") or "") for g in gruppen if g.get("abr_code")), ""
    )
    leg = vo.leistungserbringergruppe(code, tarif_kz)

    detail = (
        tr(
            "{zeitraum_text} | {anzahl_behandlungstage} treatment days | {anzahl_positionen} individual items"
        ).format(zeitraum_text=uebersicht['zeitraum_text'], anzahl_behandlungstage=uebersicht['anzahl_behandlungstage'], anzahl_positionen=uebersicht['anzahl_positionen'])
    )
    if leg["text"]:
        detail += tr(" | Service provider group: {text}").format(text=leg['text'])

    root = _node(
        ids, "LEISTUNGEN",
        tr("Services / course of treatment ({n_gruppen} service types)").format(n_gruppen=len(gruppen)),
        detail,
        prefix="l",
    )

    for g in gruppen:
        klartext = g.get("code_klartext") or codelisten.KEIN_KLARTEXT
        grundlage = vo.grundlage_zusatz(klartext, g.get("code_grundlage", ""))
        g_node = _node(
            ids, g["tag"],
            f"{g['tag']} {g['code']} — {klartext}" + (f"  [{grundlage}]" if grundlage else ""),
            tr(
                "{anzahl_termine}× | {zeitraum_text} | unit {v2} | total {v3} | co-payment {v4}"
            ).format(anzahl_termine=g['anzahl_termine'], zeitraum_text=g['zeitraum_text'], v2=vo.fmt_betrag(g['einzelbetrag']), v3=vo.fmt_betrag(g['betrag_gesamt']), v4=vo.fmt_betrag(g['zuzahlung_gesamt'])),
            prefix="lg",
        )
        for t in g.get("termine", []):
            g_node["children"].append(
                _node(
                    ids, g["tag"],
                    f"{vo.fmt_datum(t.get('datum')) or tr("no date")}",
                    tr("Quantity {v2} × {v3} = {v4} | Co-payment {v5}").format(v2=vo.fmt_menge(t.get('anzahl')), v3=vo.fmt_betrag(t.get('einzelbetrag')), v4=vo.fmt_betrag(t.get('gesamtbetrag')), v5=vo.fmt_betrag(t.get('zuzahlung_gesamt', t.get('zuzahlung')))),
                    prefix="lt",
                )
            )
        root["children"].append(g_node)

    return root


def parse_esol_tree_nodes(raw_content: str) -> List[Dict[str, Any]]:
    """
    Parst den ESOL-Inhalt in eine hierarchische Datenstruktur für den Rezept-Baum.

    Aufbau:
        UNB
        Nachricht 1 (SLGA)  ->  FKT, REC, GES..., NAM, UNT
        Nachricht 2 (SLLA)  ->  FKT, REC
                                Verordnung / Beleg <Nr>
                                    Versicherter (NAD)
                                    Verordnungsdaten (ZHE)  -> Feld je Zeile
                                    Diagnosen (DIA)
                                    Genehmigung (SKZ)
                                    Leistungen              -> Leistungsart -> Termine
                                    Belegsumme (BES/GZF)
                                UNT
        UNZ

    Jeder Knoten: {id, tag, label, details, raw, children}. Kinder können selbst
    Kinder haben — der Viewer fügt sie rekursiv ein.
    """
    tokenizer = SegmentTokenizer()
    raw_segments = tokenizer.tokenize_segments(raw_content)

    ids = _IdGen()
    tree: List[Dict[str, Any]] = []

    msg_node: Optional[Dict[str, Any]] = None
    msg_type = ""
    msg_index = 0
    inv_node: Optional[Dict[str, Any]] = None
    inv_state: Dict[str, Any] = {}

    def flush_inv():
        """Sammelknoten des laufenden INV-Blocks in fester Reihenfolge anhängen."""
        nonlocal inv_node, inv_state
        if inv_node is None:
            return

        if inv_state.get("versicherter"):
            inv_node["children"].append(inv_state["versicherter"])
        if inv_state.get("verordnung"):
            inv_node["children"].append(inv_state["verordnung"])
        if inv_state.get("diagnosen"):
            dia_root = _node(
                ids, "DIA", tr("Diagnoses ({n_diagnosen})").format(n_diagnosen=len(inv_state['diagnosen'])),
                " ; ".join(d["details"] for d in inv_state["diagnosen"]), prefix="d",
            )
            dia_root["children"] = inv_state["diagnosen"]
            inv_node["children"].append(dia_root)
        if inv_state.get("genehmigung"):
            inv_node["children"].extend(inv_state["genehmigung"])
        if inv_state.get("weitere"):
            inv_node["children"].extend(inv_state["weitere"])

        leist = _leistungen_node(ids, inv_state.get("positions", []),
                                 inv_state.get("abrechnungscode", ""))
        if leist:
            inv_node["children"].append(leist)

        if inv_state.get("abschluss"):
            inv_node["children"].extend(inv_state["abschluss"])

        # Detailzeile des INV-Knotens um die Verordnungsdaten ergänzen
        z = inv_state.get("zhe_decoded")
        extra = []
        if z:
            if z.get("verordnungsdatum"):
                extra.append(tr("Prescription of {verordnungsdatum_text}").format(verordnungsdatum_text=z['verordnungsdatum_text']))
            if z.get("diagnosegruppe"):
                extra.append(tr("Diagnosis group {diagnosegruppe}").format(diagnosegruppe=z['diagnosegruppe']))
            if z.get("verordnungsart"):
                extra.append(tr("Prescription type {verordnungsart}").format(verordnungsart=z['verordnungsart']))
        if inv_state.get("positions"):
            ub = vo.behandlungsuebersicht(inv_state["positions"])
            extra.append(tr("{anzahl_behandlungstage} treatment days").format(anzahl_behandlungstage=ub['anzahl_behandlungstage']))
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

        # ---------------- Umschlag ----------------
        if tag == "UNB":
            flush_inv()
            msg_node = None
            n = _node(ids, tag, _SEGMENT_LABEL_MAP[tag], _segment_summary(tag, fields), raw)
            n["children"] = _field_children(ids, tag, fields, raw)
            n["children"].extend(_zusatz_children(ids, tag, fields))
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
            typ = ""
            if len(fields) > 1:
                raw_t = fields[1]
                typ = str(raw_t[0]) if isinstance(raw_t, list) and raw_t else str(raw_t)
            msg_type = typ
            ref = str(fields[0]) if fields else ""
            msg_node = _node(
                ids, tag, tr("Message {msg_index}{v2}").format(msg_index=msg_index, v2=f" — {typ}" if typ else ""),
                tr("Reference: {ref}").format(ref=ref), raw, prefix="m",
            )
            tree.append(msg_node)
            continue

        if tag == "UNT":
            flush_inv()
            n = _node(ids, tag, _SEGMENT_LABEL_MAP[tag], _segment_summary(tag, fields, msg_type), raw)
            (msg_node["children"] if msg_node else tree).append(n)
            msg_type = ""
            continue

        # ---------------- INV-Block beginnt ----------------
        if tag == "INV":
            flush_inv()
            belegnr = str(fields[3]) if len(fields) > 3 else ""
            versnr = str(fields[0]) if len(fields) > 0 else ""
            status = str(fields[1]) if len(fields) > 1 else ""
            inv_node = _node(
                ids, tag,
                tr("Prescription / record {v2}").format(v2=belegnr or '(ohne Nr.)'),
                " | ".join(p for p in [
                    tr("Record no.: {belegnr}").format(belegnr=belegnr) if belegnr else "",
                    tr("Insurance no.: {versnr}").format(versnr=versnr) if versnr else "",
                    tr("Status: {status}").format(status=status) if status else "",
                ] if p),
                raw, prefix="inv",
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

        # ---------------- Segmente innerhalb eines INV-Blocks ----------------
        if inv_node is not None:
            if tag == "NAD":
                inv_state["versicherter"] = _build_simple_node(ids, tag, fields, raw, msg_type)
                continue

            if tag in vo.VERORDNUNGS_SEGMENTE:
                inv_state["verordnung"] = _zhe_node(ids, tag, fields, raw)
                if tag == "ZHE":
                    inv_state["zhe_decoded"] = vo.decode_zhe(fields)
                continue

            if tag in _DIAGNOSE_SEGMENTE:
                inv_state["diagnosen"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
                continue

            if tag in _GENEHMIGUNG_SEGMENTE:
                inv_state["genehmigung"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
                continue

            if tag in vo.POSITIONS_SEGMENTE:
                pos = _position_from_fields(tag, fields)
                if not inv_state["abrechnungscode"] and pos.get("abr_code"):
                    inv_state["abrechnungscode"] = pos["abr_code"]
                inv_state["positions"].append(pos)
                continue

            if tag in _ABSCHLUSS_SEGMENTE:
                inv_state["abschluss"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
                continue

            inv_state["weitere"].append(_build_simple_node(ids, tag, fields, raw, msg_type))
            continue

        # ---------------- Segmente auf Nachrichtenebene ----------------
        n = _build_simple_node(ids, tag, fields, raw, msg_type)
        (msg_node["children"] if msg_node else tree).append(n)

    flush_inv()
    return tree


def _build_simple_node(ids: _IdGen, tag: str, fields: List[Any], raw: str,
                       msg_type: str = "") -> Dict[str, Any]:
    """Standardknoten: Klartext-Label, Kurzfassung und Feldliste als Kinder."""
    node = _node(
        ids, tag,
        _SEGMENT_LABEL_MAP.get(tag, f"Segment ({tag})"),
        _segment_summary(tag, fields, msg_type),
        raw,
    )
    node["children"] = _field_children(ids, tag, fields, raw, msg_type)
    node["children"].extend(_zusatz_children(ids, tag, fields))
    return node


def _zusatz_children(ids: _IdGen, tag: str, fields: List[Any]) -> List[Dict[str, Any]]:
    """
    Zusätzliche Kinderknoten aus den Nachschlagetabellen — nicht Felder des
    Segments, sondern das, was zu ihnen bekannt ist:

      DIA  Verordnungsbedarf des ICD-Codes (Anlage 2 / Anlage 3)
      FKT  Auskunft zu den drei Institutionskennzeichen
      UNB  Auskunft zu Absender und Empfänger

    Ist nichts hinterlegt, bleibt die Liste leer — es wird nichts erfunden.
    """
    def g(i: int) -> str:
        if len(fields) <= i or fields[i] in (None, ""):
            return ""
        return ":".join(str(x) for x in fields[i]) if isinstance(fields[i], list) else str(fields[i])

    kinder: List[Dict[str, Any]] = []

    if tag == "DIA":
        zeilen = codelisten.verordnungsbedarf_zeilen(g(0))
        if zeilen:
            knoten = _node(ids, tag, tr("Prescription requirement"), zeilen[0], "", prefix="vb")
            for zeile in zeilen[1:]:
                knoten["children"].append(_node(ids, tag, zeile, "", "", prefix="vb"))
            kinder.append(knoten)
        return kinder

    if tag in ("FKT", "UNB"):
        # FKT: Rechnungssteller/Leistungserbringer, Kostenträger, Krankenkasse.
        # UNB: Absender und Empfänger.
        felder = ((2, tr("IK service provider")), (3, tr("IK payer")),
                  (4, tr("IK health insurer"))) if tag == "FKT" else \
                 ((1, tr("Sender")), (2, tr("Recipient")))
        gesehen: List[str] = []
        for index, beschriftung in felder:
            ik = g(index).strip()
            if not ik or ik in gesehen:
                continue
            gesehen.append(ik)
            zeilen = codelisten.ik_zeilen(ik)
            if not zeilen:
                continue
            knoten = _node(ids, tag, beschriftung, zeilen[0], "", prefix="ik")
            for zeile in zeilen[1:]:
                knoten["children"].append(_node(ids, tag, zeile, "", "", prefix="ik"))
            kinder.append(knoten)
        return kinder

    if tag in vo.POSITIONS_SEGMENTE:
        p_info = _position_from_fields(tag, fields)
        code = p_info.get("code", "")
        abr = p_info.get("abr_code", "")
        if code:
            info = codelisten.position_info(code, abr)
            if info.get("bezeichnung"):
                knoten = _node(ids, tag, tr("Service description"), info["bezeichnung"], "", prefix="pos")
                if info.get("bereich"):
                    knoten["children"].append(_node(ids, tag, tr("Area / group"), info["bereich"], "", prefix="pos"))
                if info.get("grundlage"):
                    grundlage_txt = tr("Blank prescription (§ 125a)") if info["grundlage"] == "125a" else tr("Standard care (§ 125)")
                    knoten["children"].append(_node(ids, tag, tr("Type of care"), grundlage_txt, "", prefix="pos"))
                kinder.append(knoten)
        return kinder

    return kinder


def _position_from_fields(tag: str, fields: List[Any]) -> Dict[str, Any]:
    """
    Baut aus einem Positionssegment das gleiche Dict-Format, das
    parse_esol_belege_summary liefert, damit vo.gruppiere_positionen greift.
    """
    def g(i: int) -> str:
        if len(fields) <= i or fields[i] in (None, ""):
            return ""
        return ":".join(str(x) for x in fields[i]) if isinstance(fields[i], list) else str(fields[i])

    def num(i: int) -> float:
        try:
            return float(g(i).replace(",", ".")) if g(i) else 0.0
        except ValueError:
            return 0.0

    leg_index = 1 if tag == "ENF" else 0
    leg_raw = fields[leg_index] if len(fields) > leg_index else ""
    if isinstance(leg_raw, list):
        abr = str(leg_raw[0]) if leg_raw else ""
        tarif = str(leg_raw[1]) if len(leg_raw) > 1 else ""
    else:
        parts = str(leg_raw).split(":")
        abr = parts[0]
        tarif = parts[1] if len(parts) > 1 else ""

    # Feldpositionen je Segmenttyp (identisch zu parse_esol_belege_summary)
    layout = {
        "EHE": {"code": 1, "anzahl": 2, "einzel": 3, "datum": 4, "zuz": 5},
        "ENF": {"code": 2, "anzahl": 3, "einzel": 4, "datum": 5, "zuz": 6},
        "EHI": {"code": 1, "anzahl": 2, "einzel": 4, "datum": 5, "zuz": 6},
        "EHK": {"code": 1, "anzahl": 2, "einzel": 3, "datum": None, "zuz": 4},
        "ESP": {"code": 1, "anzahl": 2, "einzel": 3, "datum": None, "zuz": 4},
        "EKT": {"code": 1, "anzahl": 2, "einzel": 3, "datum": 4, "zuz": None},
        "EHB": {"code": 1, "anzahl": 2, "einzel": 3, "datum": None, "zuz": None},
    }.get(tag, {"code": 1, "anzahl": 2, "einzel": 3, "datum": 4, "zuz": 5})

    anzahl = num(layout["anzahl"]) if layout["anzahl"] is not None else 0.0
    einzel = num(layout["einzel"]) if layout["einzel"] is not None else 0.0
    zuz = num(layout["zuz"]) if layout["zuz"] is not None else 0.0

    return {
        "tag": tag,
        "code": g(layout["code"]) if layout["code"] is not None else "",
        "abr_code": abr,
        "tarif_kz": tarif,
        "datum": g(layout["datum"]) if layout["datum"] is not None else "",
        "anzahl": anzahl,
        "einzelbetrag": einzel,
        "gesamtbetrag": round(anzahl * einzel, 2),
        "zuzahlung": zuz,
        "zuzahlung_gesamt": round(anzahl * zuz, 2),
        "raw_fields": fields,
    }
