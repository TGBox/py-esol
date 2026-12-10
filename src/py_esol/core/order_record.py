"""Read and validate order records (.auf) and determine the delivery route.

Each ESOL payload file is accompanied by a 348-character order record
(Richtlinien für den Datenaustausch im Gesundheits- und Sozialwesen). If its
contents disagree with the payload file, the receiving office rejects the
delivery before inspecting the payload. This module formats fields as plain
text and checks:

  - length and identifier of the order record,
  - file name and logical file name against the payload file,
  - payload file size in the order record against the actual file,
  - sender and recipient against UNB (including swapped values),
  - recipient against the data receiving office from the payer directory,

and outputs the target receiving office and e-mail address.

The field layout matches what ``core/auf_generator.py`` writes. Only codes
whose meaning is documented receive plain text; everything else is shown raw.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from py_esol.core import code_lists
from py_esol.i18n import tr
from py_esol.parser.segment_tokenizer import SegmentTokenizer
from py_esol.rules.level3.content_helper import ContentHelper

RECORD_LENGTH = 348

ERROR = "ERROR"
WARNING = "WARNING"
NOTE = "NOTE"
OK = "OK"

# (key, 1-based start position, length, label)
FIELDS: list[tuple[str, int, int, str]] = [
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

# Fields shown in the plain-text summary (remaining fields are technical)
DISPLAY = [
    "dateiname",
    "absender_eigner",
    "absender_physisch",
    "empfaenger_nutzer",
    "empfaenger_physisch",
    "logischer_name",
    "erstellt",
    "gesendet",
    "groesse_nutzdaten",
    "groesse_uebertragen",
    "zeichensatz",
    "komprimierung",
    "verschluesselung",
    "fehler_nummer",
]

# Documented by the GKV guidelines and auf_generator.py
_CHARSETS = {"I1": "ISO-8859-1", "I5": "ISO-8859-15"}
_NONE_MAP = {"00": tr("none")}

_IK_FIELDS = ("absender_eigner", "absender_physisch", "empfaenger_nutzer", "empfaenger_physisch")


@dataclass
class OrderFinding:
    """Single finding produced when checking an order record."""

    level: str
    text: str


@dataclass
class OrderReport:
    """Aggregated check result and delivery routing information for an ``.auf`` file."""

    auf_path: Path
    payload_path: Path | None
    fields: dict[str, str] = field(default_factory=dict)
    findings: list[OrderFinding] = field(default_factory=list)
    routing_lines: list[str] = field(default_factory=list)

    def add(self, level: str, text: str) -> None:
        """Append a finding to the report."""
        self.findings.append(OrderFinding(level, text))

    @property
    def has_errors(self) -> bool:
        """Return True if at least one error-level finding is present."""
        return any(finding.level == ERROR for finding in self.findings)


# ---------------------------------------------------------------------------
# Locating and reading files
# ---------------------------------------------------------------------------


def find_order_file(payload_path: Path) -> Path | None:
    """Locate ``<file>.auf`` next to *payload_path* case-insensitively."""
    payload_path = Path(payload_path)
    expected_name = (payload_path.name + ".auf").lower()
    try:
        for candidate in payload_path.parent.iterdir():
            if candidate.name.lower() == expected_name and candidate.is_file():
                return candidate
    except OSError:
        return None
    return None


def find_payload_file(auf_path: Path) -> Path | None:
    """Locate the payload file corresponding to ``<file>.auf``."""
    auf_path = Path(auf_path)
    if auf_path.suffix.lower() != ".auf":
        return None
    candidate = auf_path.with_suffix("")
    return candidate if candidate.is_file() else None


def read_fields(roh: bytes) -> dict[str, str]:
    """Slice raw ISO-8859-1 order record bytes into named fixed-width fields."""
    text = roh.decode("iso-8859-1")
    return {name: text[start - 1 : start - 1 + length] for name, start, length, _ in FIELDS}


def _parse_int(value: str) -> int | None:
    stripped = value.strip()
    return int(stripped) if stripped.isdigit() else None


def _format_timestamp(value: str) -> str:
    """Format ``CCYYMMDDhhmmss`` as ``DD.MM.YYYY hh:mm:ss``; all zeros yield empty."""
    stripped = value.strip()
    if not stripped.strip("0"):
        return ""
    if len(stripped) == 14 and stripped.isdigit():
        return (
            f"{stripped[6:8]}.{stripped[4:6]}.{stripped[0:4]} "
            f"{stripped[8:10]}:{stripped[10:12]}:{stripped[12:14]}"
        )
    return stripped


def _lookup_code(value: str, table: dict[str, str]) -> str:
    stripped = value.strip()
    if stripped in table:
        return f"{stripped} ({table[stripped]})"
    return tr("{w} (meaning not available)").format(w=stripped) if stripped else "—"


def plain_text(name: str, value: str) -> str:
    """Return a human-readable display string for an order-record field."""
    if name in _IK_FIELDS:
        return code_lists.describe_ik(value.strip())
    if name in ("erstellt", "gesendet"):
        return _format_timestamp(value) or "—"
    if name in ("groesse_nutzdaten", "groesse_uebertragen"):
        num = _parse_int(value)
        return f"{num} Bytes" if num is not None else repr(value)
    if name == "zeichensatz":
        return _lookup_code(value, _CHARSETS)
    if name in ("komprimierung", "verschluesselung"):
        return _lookup_code(value, _NONE_MAP)
    if name == "fehler_nummer":
        return value.strip() if value.strip("0 ") else "—"
    return value.strip() or "—"


# ---------------------------------------------------------------------------
# Payload file inspection
# ---------------------------------------------------------------------------


@dataclass
class _PayloadInfo:
    size: int
    crlf: int
    unb_sender: str
    unb_recipient: str
    unb_timestamp: str
    logical_name: str
    provider_ik: str
    payer_info: list[str]


def _read_payload_info(path: Path) -> _PayloadInfo:
    raw_bytes = path.read_bytes()
    text = raw_bytes.decode("iso-8859-1")
    tok = SegmentTokenizer()
    segments = [tok.parse_segment(s) for s in tok.tokenize_segments(text)]
    unb = next((s for s in segments if s.get("tag") == "UNB"), None)
    if unb is None:
        raise ValueError(tr("No UNB segment in the payload file."))
    g = ContentHelper.get_field
    payer_info: list[str] = []
    provider_ik = ""
    for seg in segments:
        if seg.get("tag") != "FKT":
            continue
        provider_ik = provider_ik or (g(seg, 2) or "").strip()
        ik = (g(seg, 3) or "").strip()
        if ik and ik not in payer_info:
            payer_info.append(ik)
    return _PayloadInfo(
        size=len(raw_bytes),
        crlf=raw_bytes.count(b"\r\n"),
        unb_sender=(g(unb, 1) or "").strip(),
        unb_recipient=(g(unb, 2) or "").strip(),
        unb_timestamp=f"{g(unb, 3, 0) or ''}{g(unb, 3, 1) or ''}".strip(),
        logical_name=(g(unb, 6) or "").strip(),
        provider_ik=provider_ik,
        payer_info=payer_info,
    )


# ---------------------------------------------------------------------------
# Delivery route according to payer directory
# ---------------------------------------------------------------------------


def data_receiving_office(payer_ik: str, max_steps: int = 4) -> tuple[dict[str, str], list[str]]:
    """Resolve the DFÜ data receiving office for a payer IK.

    Many health-insurer IKs have no direct receiving office in the payer file
    and instead link to another payer IK ("payment" link) that has one — e.g.
    BARMER 104080005 -> 104940005 -> DDG. Follows links up to *max_schritte*
    hops.

    Args:
        kostentraeger_ik: Payer institution code (IK).
        max_schritte: Maximum number of referral hops to follow.

    Returns:
        Tuple ``(receiving_office_dict, ik_chain)``.
    """
    chain = [payer_ik]
    ik = payer_ik
    for _ in range(max_steps):
        office = code_lists.receiving_office(ik, "dfu")
        if office.get("ik"):
            return office, chain
        next_ik = code_lists.receiving_office(ik, "zahlung").get("ik", "")
        if not next_ik or next_ik in chain:
            break
        chain.append(next_ik)
        ik = next_ik
    return {}, chain


def _routing_lines(payer_ik: str, office: dict[str, str], chain: list[str]) -> list[str]:
    lines = [tr("Payer: {v2}").format(v2=code_lists.describe_ik(payer_ik))]
    if len(chain) > 1:
        lines.append(
            tr("  refers in the payer file to: {listing}").format(listing=" -> ".join(chain[1:]))
        )
    if not office:
        lines.append(
            tr(
                "  No data receiving office found in the payer file — "
                "please check the current payer file."
            )
        )
        return lines
    text = code_lists.describe_ik(office["ik"])
    if office.get("art_text"):
        text += f" [{office['art_text']}]"
    lines.append(tr("  Data receiving office (DFÜ): {text}").format(text=text))
    entry = code_lists.payer_info(office["ik"])
    if entry.get("email"):
        lines.append(tr("  E-mail address: {email}").format(email=entry["email"]))
    else:
        lines.append(tr("  E-mail address: not in the payer file"))
    address = ", ".join(
        p
        for p in [
            str(entry.get("strasse", "")).strip(),
            f"{entry.get('plz', '')} {entry.get('ort', '')}".strip(),
        ]
        if p
    )
    if address:
        lines.append(tr("  Address: {address}").format(address=address))
    return lines


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _check_size(report: OrderReport, payload: _PayloadInfo, payload_path: Path) -> None:
    fields = report.fields
    expected_payload = _parse_int(fields["groesse_nutzdaten"])
    expected_transferred = _parse_int(fields["groesse_uebertragen"])
    actual_size = payload.size
    if expected_payload is None or expected_transferred is None:
        report.add(
            ERROR,
            tr(
                "File size in the order record is not a number "
                "({size_payload_data!r} / {size_transferred!r})."
            ).format(
                size_payload_data=fields["groesse_nutzdaten"],
                size_transferred=fields["groesse_uebertragen"],
            ),
        )
        return

    unmodified = fields["verschluesselung"].strip() in ("00", "") and fields[
        "komprimierung"
    ].strip() in ("00", "")
    if unmodified:
        if expected_payload == actual_size and expected_transferred == actual_size:
            report.add(OK, tr("File size matches ({ist} bytes).").format(ist=actual_size))
            return
        declared = (
            f"{expected_payload}"
            if expected_payload == expected_transferred
            else f"{expected_payload} / {expected_transferred}"
        )
        report.add(
            ERROR,
            tr(
                "File size does not match: order record {per_auf} bytes, "
                "file {ist} bytes (difference {v2:+d})."
            ).format(per_auf=declared, ist=actual_size, v2=actual_size - expected_payload),
        )
        if payload.crlf and expected_payload == actual_size - payload.crlf:
            report.add(
                NOTE,
                tr(
                    "The file is larger by exactly the number of its Windows line breaks (CR LF). "
                    "It was probably saved in an editor after the order record was created."
                ),
            )
        elif expected_payload != expected_transferred:
            report.add(
                NOTE,
                tr(
                    "The two size fields differ although according to the order record "
                    "the file was neither compressed nor encrypted."
                ),
            )
        _note_if_payload_newer(report, payload_path)
        return

    # Encrypted or compressed: payload = original, transferred = transmitted file
    if actual_size == expected_transferred:
        report.add(
            OK,
            tr(
                "File size matches the transferred size ({ist} bytes; "
                "unencrypted {target_payload} bytes)."
            ).format(ist=actual_size, target_payload=expected_payload),
        )
    elif actual_size == expected_payload:
        report.add(
            NOTE,
            tr(
                "The file has the unencrypted size ({ist} bytes). According to the order record "
                "it is transferred encrypted or compressed with {target_transferred} bytes — "
                "the deviation is therefore not an error."
            ).format(ist=actual_size, target_transferred=expected_transferred),
        )
    else:
        report.add(
            ERROR,
            tr(
                "File size does not match: order record {target_payload} (unencrypted) / "
                "{target_transferred} (transferred) bytes, file {ist} bytes."
            ).format(
                target_payload=expected_payload,
                target_transferred=expected_transferred,
                ist=actual_size,
            ),
        )
        _note_if_payload_newer(report, payload_path)


def _note_if_payload_newer(report: OrderReport, payload_path: Path) -> None:
    try:
        if payload_path.stat().st_mtime > report.auf_path.stat().st_mtime + 2:
            report.add(
                NOTE,
                tr(
                    "According to the modification date, the payload file was saved after "
                    "the order record — probably changed afterwards. Recreate the order record."
                ),
            )
    except OSError:
        pass


def _check_iks(report: OrderReport, payload: _PayloadInfo) -> list[str]:
    fields = {k: report.fields[k].strip() for k in _IK_FIELDS}
    senders = {fields["absender_eigner"], fields["absender_physisch"]}
    recipients = {fields["empfaenger_nutzer"], fields["empfaenger_physisch"]}

    swapped = payload.unb_recipient in senders and (
        payload.unb_sender in recipients
        or (payload.provider_ik and payload.provider_ik in recipients)
    )
    if swapped:
        report.add(
            ERROR,
            tr(
                "Sender and recipient are swapped in the order record: "
                "the receiving office {v2} is entered as sender."
            ).format(v2=code_lists.describe_ik(payload.unb_recipient)),
        )
    else:
        if payload.unb_sender in senders:
            report.add(OK, tr("Sender matches the UNB of the payload file."))
        else:
            report.add(
                ERROR,
                tr(
                    "Sender in the order record ({listing}) does not match "
                    "the UNB sender {unb_sender}."
                ).format(listing=" / ".join(sorted(senders)), unb_sender=payload.unb_sender),
            )
        if fields["empfaenger_physisch"] == payload.unb_recipient:
            report.add(OK, tr("Recipient matches the UNB of the payload file."))
        else:
            report.add(
                ERROR,
                tr(
                    "Recipient in the order record ({v2}) does not match "
                    "the UNB recipient {unb_recipient}."
                ).format(
                    v2=fields["empfaenger_physisch"] or "leer", unb_recipient=payload.unb_recipient
                ),
            )
        if fields["empfaenger_nutzer"] != fields["empfaenger_physisch"]:
            report.add(NOTE, tr("Recipient (user) and recipient (physical) differ."))
    return [fields["empfaenger_physisch"]]


def _check_routing(report: OrderReport, payload: _PayloadInfo, auf_recipient: str) -> None:
    if not payload.payer_info:
        report.add(WARNING, tr("No payer IK found in FKT — delivery route cannot be determined."))
        return
    offices: dict[str, list[str]] = {}
    for payer_ik in payload.payer_info:
        office, chain = data_receiving_office(payer_ik)
        report.routing_lines.extend(_routing_lines(payer_ik, office, chain))
        if office.get("ik"):
            offices.setdefault(office["ik"], []).append(payer_ik)

    if not offices:
        report.add(WARNING, tr("Data receiving office unknown according to the payer file."))
        return
    if len(offices) > 1:
        report.add(
            ERROR,
            tr(
                "The file contains invoices for different data receiving offices: {listing}. "
                "A separate delivery is needed per receiving office."
            ).format(listing=", ".join(code_lists.describe_ik(ik) for ik in offices)),
        )
        return
    expected_ik = next(iter(offices))
    to_check = {"Auftragssatz": auf_recipient, "UNB": payload.unb_recipient}
    mismatches = [where for where, ik in to_check.items() if ik != expected_ik]
    if not mismatches:
        report.add(OK, tr("Recipient is the data receiving office according to the payer file."))
    else:
        report.add(
            ERROR,
            tr(
                "Recipient ({listing}: {v2}) is not the data receiving office according to the "
                "payer file ({v3}). If the payer file is outdated, compare with the "
                "current version."
            ).format(
                listing=" / ".join(mismatches),
                v2=code_lists.describe_ik(to_check[mismatches[0]]),
                v3=code_lists.describe_ik(expected_ik),
            ),
        )


def check_order_record(path: Path) -> OrderReport:
    """Validate an order record (``.auf``) against its companion ESOL payload file.

    Args:
        pfad: Path to either the ``.auf`` file or the payload file; the
            corresponding companion file is searched next to it.

    Returns:
        Populated ``OrderReport`` instance with findings and routing info.
    """
    path = Path(path)
    if path.suffix.lower() == ".auf":
        auf_path, payload_path = path, find_payload_file(path)
    else:
        found_auf = find_order_file(path)
        if found_auf is None:
            report = OrderReport(auf_path=Path(str(path) + ".auf"), payload_path=path)
            report.add(
                WARNING,
                tr("No order record {name}.auf found next to the file.").format(name=path.name),
            )
            return report
        auf_path, payload_path = found_auf, path

    report = OrderReport(auf_path=auf_path, payload_path=payload_path)
    raw_bytes = auf_path.read_bytes()
    report.fields = read_fields(raw_bytes)
    fields = report.fields

    # Structure checks
    is_reliable = len(raw_bytes) == RECORD_LENGTH
    if not is_reliable:
        extra = ""
        if raw_bytes.endswith((b"\r\n", b"\n")) and len(raw_bytes.rstrip(b"\r\n")) == RECORD_LENGTH:
            extra = tr(" There is a line break at the end that does not belong there.")
        report.add(
            ERROR,
            tr(
                "Order record has {n_roh} instead of {RECORD_LENGTH} characters — "
                "the fields after the deviation are shifted and not reliable below.{extra}"
            ).format(n_roh=len(raw_bytes), RECORD_LENGTH=RECORD_LENGTH, extra=extra),
        )
    else:
        report.add(OK, tr("Length {RECORD_LENGTH} characters.").format(RECORD_LENGTH=RECORD_LENGTH))
    if fields["kennung"] != "500000" or _parse_int(fields["laenge"]) != RECORD_LENGTH:
        report.add(
            ERROR,
            tr(
                "Header of the order record invalid (identifier {identifier!r}, length {length!r})."
            ).format(identifier=fields["kennung"], length=fields["laenge"]),
        )
    charset = fields["zeichensatz"].strip()
    if is_reliable and charset != "I1":
        report.add(
            NOTE,
            tr("Character set {v2} — ESOL files are ISO-8859-1 (I1).").format(
                v2=_lookup_code(charset, _CHARSETS)
            ),
        )
    if fields["fehler_nummer"].strip("0 "):
        report.add(
            WARNING,
            tr("An error number is entered in the order record: {v2}.").format(
                v2=fields["fehler_nummer"].strip()
            ),
        )

    if payload_path is None:
        report.add(
            WARNING,
            tr("Payload file {name} not found — only the order record was checked.").format(
                name=auf_path.with_suffix("").name
            ),
        )
        return report

    try:
        payload = _read_payload_info(payload_path)
    except (OSError, ValueError) as exc:
        report.add(ERROR, tr("Payload file not readable: {exc}").format(exc=exc))
        return report

    if not is_reliable:
        # Shifted fixed-width fields would only produce cascading errors,
        # whereas routing comes from the payload file and remains reliable.
        _check_routing(report, payload, fields["empfaenger_physisch"].strip())
        return report

    if fields["dateiname"].strip() == payload_path.name:
        report.add(OK, tr("File name matches."))
    else:
        report.add(
            ERROR,
            tr("File name in the order record ({v2!r}) does not match the file {name}.").format(
                v2=fields["dateiname"].strip(), name=payload_path.name
            ),
        )
    if fields["logischer_name"].strip() == payload.logical_name:
        report.add(OK, tr("Logical file name matches the UNB."))
    else:
        report.add(
            ERROR,
            tr(
                "Logical file name in the order record ({v2!r}) does not match "
                "the UNB ({logical_name!r})."
            ).format(v2=fields["logischer_name"].strip(), logical_name=payload.logical_name),
        )

    _check_size(report, payload, payload_path)
    recipients = _check_iks(report, payload)
    _check_routing(report, payload, recipients[0])
    return report


# ---------------------------------------------------------------------------
# Report formatting
# ---------------------------------------------------------------------------

_FIELD_LABELS = {name: text for name, _, _, text in FIELDS}


def format_report(b: OrderReport) -> str:
    """Format an ``OrderReport`` as a multi-line human-readable report."""
    lines = [tr("Order record: {name}").format(name=b.auf_path.name)]
    if b.fields:
        lines.append("")
        width = max(len(_FIELD_LABELS[n]) for n in DISPLAY) + 1
        for name in DISPLAY:
            lines.append(
                f"  {(_FIELD_LABELS[name] + ':').ljust(width)} {plain_text(name, b.fields[name])}"
            )
    lines.append("")
    lines.append(tr("Check:"))
    for finding in b.findings:
        lines.append(f"  {tr(finding.level):<8}{finding.text}")
    if b.routing_lines:
        lines.append("")
        lines.append(tr("Delivery according to the payer file:"))
        lines.extend(f"  {line}" for line in b.routing_lines)
    return "\n".join(lines) + "\n"
