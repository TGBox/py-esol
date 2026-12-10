"""Anonymization for reports, exports, and customer ESOL files.

Purpose: ticket reports and HTML validation reports contain patient names,
dates of birth, and insurance numbers. Pasting them into a ticket tracker or
sending them via email places personal health data into systems not intended
for it. This module replaces them with stable pseudonyms.

"Stable" means the same insured person always receives the same pseudonym
within a single operation. Multiple records for one person thus remain visibly
linked — which is essential for troubleshooting. Across separate operations,
pseudonyms are NOT stable: recognizing the same person in a different file
would defeat anonymization.

Two representations:

  STYLE_READABLE           for reports: "Versicherter A", "Jahrgang 2019".
  STYLE_FORMAT_PRESERVING  for ESOL files: preserves length and character class
                           of the original so the file continues to pass
                           validation. Dates of birth are set to January 1 of
                           the birth year — a placeholder that looks like a
                           valid date. Anyone reading the file needs to know
                           the day is synthetic, which is noted here and in the
                           companion header file.

What is NOT anonymized unless explicitly selected: record numbers and
institution codes (IK). Without them a case can no longer be traced with the
billing center, rendering the report useless.
"""

from __future__ import annotations

import copy
import datetime
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from py_esol.i18n import tr

STYLE_READABLE = "lesbar"
STYLE_FORMAT_PRESERVING = "formattreu"

# Selectable field groups. 'standard' marks the default preselection in the export dialog.
FIELD_GROUPS: dict[str, dict[str, Any]] = {
    "versicherter": {
        "label": tr("Insured person"),
        "felder": tr("Last name, first name, date of birth, insurance number"),
        "standard": True,
        "hinweis": tr(
            "The insurance status is kept — it is a key value, not an identifier, "
            "and is needed for troubleshooting."
        ),
    },
    "arzt": {
        "label": tr("Prescribing physician"),
        "felder": tr("LANR (lifetime physician number)"),
        "standard": True,
        "hinweis": tr(
            "The BSNR is kept — it identifies the practice site, not a person, "
            "and without it the case can hardly be traced."
        ),
    },
    "diagnosen": {
        "label": tr("Diagnoses"),
        "felder": tr("ICD-10 codes and diagnosis free text"),
        "standard": False,
        "hinweis": tr(
            "Health data. For troubleshooting, however, they are often exactly "
            "what matters — therefore off by default."
        ),
    },
    "praxis": {
        "label": tr("Practice / service provider"),
        "felder": tr("Name and e-mail from the NAM segment"),
        "standard": False,
        "hinweis": tr(
            "A business, not a private person — the e-mail address, however, "
            "is often a personal one."
        ),
    },
    "belegnummer": {
        "label": tr("Record numbers and institution codes"),
        "felder": tr("Record number, IK of payer, health insurer and service provider"),
        "standard": False,
        "hinweis": tr(
            "Only select if the report leaves the company: without this information "
            "the case can no longer be traced."
        ),
    },
}


def default_groups() -> set[str]:
    """Return the field groups preselected by default in the export dialog."""
    return {name for name, g in FIELD_GROUPS.items() if g["standard"]}


def _buchstaben(nummer: int) -> str:
    """Convert 1-based index to letters (1 -> A, 2 -> B, ..., 27 -> AA)."""
    text = ""
    while nummer > 0:
        nummer, remainder = divmod(nummer - 1, 26)
        text = chr(ord("A") + remainder) + text
    return text


class Anonymizer:
    """Replace personal values with stable pseudonyms within one operation.

    Each instance belongs to a single operation (one file or one report). The
    ``original -> pseudonym`` mapping lives only in memory for this instance
    and is never persisted; a new export assigns fresh pseudonyms.
    """

    def __init__(self, gruppen: Iterable[str] | None = None, stil: str = STYLE_READABLE):
        unknown = set(gruppen or ()) - set(FIELD_GROUPS)
        if unknown:
            raise ValueError(
                tr("Unknown field group(s): {liste}. Permitted: {liste2}").format(
                    liste=", ".join(sorted(unknown)), liste2=", ".join(sorted(FIELD_GROUPS))
                )
            )
        self.gruppen: set[str] = set(gruppen) if gruppen is not None else default_groups()
        self.stil = stil
        # category -> {original_value: pseudonym}
        self._zuordnung: dict[str, dict[str, str]] = {}
        # All replacements so they can also be applied to free text
        self._replacements: dict[str, str] = {}

    # ------------------------------------------------------------ Core helpers

    @property
    def aktiv(self) -> bool:
        """Return True if at least one field group is active for anonymization."""
        return bool(self.gruppen)

    def _pseudonym(self, category: str, original: Any, template: str = "") -> str:
        """Return a deterministic pseudonym for *original* within *category*.

        *template* supplies the shape mirrored in format-preserving style —
        usually the original value itself.
        """
        key = str(original)
        table = self._zuordnung.setdefault(category, {})
        if key in table:
            return table[key]

        number = len(table) + 1
        if category == "ik" and self.stil == STYLE_FORMAT_PRESERVING:
            pseudonym = self._ik_pseudonym(template or key, number)
        elif self.stil == STYLE_FORMAT_PRESERVING and category not in _FREE_TEXT_CATEGORIES:
            pseudonym = self._format_preserving(template or key, number, category)
        else:
            pseudonym = f"{_READABLE_NAMES.get(category, category)} {_buchstaben(number)}"

        table[key] = pseudonym
        if key:
            self._replacements[key] = pseudonym
        return pseudonym

    @staticmethod
    def _format_preserving(template: str, number: int, category: str) -> str:
        """Build a replacement value preserving length and character classes.

        Important for ESOL files: the insurance number must remain
        ``letter + digits`` (rule 1.3.5.1), and BSNR/LANR must remain numeric
        (rules 1.3.9.1 / 1.3.9.2).
        """
        template = str(template)
        if not template:
            return ""

        digits = f"{number:0{max(1, sum(c.isdigit() for c in template))}d}"
        digits_iter = iter(digits[-max(1, sum(c.isdigit() for c in template)) :])

        result = []
        for ch in template:
            if ch.isdigit():
                result.append(next(digits_iter, "0"))
            elif ch.isalpha():
                # Keep leading/alphabetic positions alphabetic (KVNR format)
                result.append(
                    _buchstaben(number)[0] if ch.isupper() else _buchstaben(number)[0].lower()
                )
            else:
                result.append(ch)
        return "".join(result)

    def _ik_pseudonym(self, original: str, number: int) -> str:
        """Generate a synthetic 9-digit IK that satisfies the check digit.

        An IK has 9 digits. The first two digits encode classification (health
        insurer, service provider, or billing center) and are preserved — they
        carry semantic meaning without identifying an individual. Digits 3-8
        are replaced, and digit 9 is computed using the same algorithm checked
        by ``ContentHelper.is_valid_ik_check_digit``. Without this step, the
        anonymized file would fail validation.
        """
        original = str(original).strip()
        if not re.match(r"^\d{9}$", original):
            return self._format_preserving(original, number, "ik")

        classification = original[:2]
        middle = f"{number:06d}"[-6:]

        weights = [2, 1, 2, 1, 2, 1]
        total = 0
        for digit, weight in zip((int(d) for d in middle), weights, strict=True):
            product = digit * weight
            total += (product // 10) + (product % 10)
        check_digit = total % 10

        return f"{classification}{middle}{check_digit}"

    def _birth_date(self, value: Any) -> str:
        """Shorten a date of birth while keeping the year for age-limit checks."""
        text = str(value or "").strip()
        match = re.match(r"^(\d{4})\d{4}$", text)
        if not match:
            return text
        year = match.group(1)
        if self.stil == STYLE_FORMAT_PRESERVING:
            # Valid date with synthetic day/month — see module docstring.
            return f"{year}0101"
        return f"Jahrgang {year}"

    # -------------------------------------------------------------- Reports

    def beleg(self, beleg: dict[str, Any]) -> dict[str, Any]:
        """Anonymize a single record dictionary from ``parse_esol_records_summary``."""
        return self.belege([beleg])[0]

    def belege(self, belege: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        """Deep-copy the record list and replace selected personal fields.

        The original sequence remains untouched so the interactive UI can
        continue displaying plain-text data.
        """
        if not self.aktiv:
            return list(belege)

        result = copy.deepcopy(list(belege))
        for rec in result:
            if "versicherter" in self.gruppen:
                # Identify insured person by insurance number, or fall back to name + DOB.
                person_key = str(rec.get("versichertennummer") or "").strip() or "|".join(
                    [
                        str(rec.get("nachname") or ""),
                        str(rec.get("vorname") or ""),
                        str(rec.get("geburtstag") or ""),
                    ]
                )
                alias = self._pseudonym("versicherter", person_key)

                if rec.get("nachname") or rec.get("vorname"):
                    self._remember(rec.get("nachname"), alias)
                    self._remember(rec.get("vorname"), "")
                    rec["nachname"] = alias
                    rec["vorname"] = ""
                if rec.get("versichertennummer"):
                    replacement = (
                        self._pseudonym(
                            "versichertennummer",
                            rec["versichertennummer"],
                            rec["versichertennummer"],
                        )
                        if self.stil == STYLE_FORMAT_PRESERVING
                        else alias
                    )
                    self._remember(rec["versichertennummer"], replacement)
                    rec["versichertennummer"] = replacement
                if rec.get("geburtstag"):
                    replacement = self._birth_date(rec["geburtstag"])
                    self._remember(rec["geburtstag"], replacement)
                    rec["geburtstag"] = replacement
                # Keep insurance status: it is a key value needed for debugging,
                # and clearing it in ESOL files triggers rule 1.3.7.4 (requiring
                # a full postal address when number or status is unknown).

            if "arzt" in self.gruppen:
                self._replace_physician(rec)

            if "diagnosen" in self.gruppen:
                for diag in rec.get("diagnosen") or []:
                    if diag.get("code"):
                        replacement = self._pseudonym("diagnose", diag["code"], diag["code"])
                        self._remember(diag["code"], replacement)
                        diag["code"] = replacement
                    if diag.get("text"):
                        self._remember(diag["text"], "")
                        diag["text"] = ""

            if "belegnummer" in self.gruppen:
                for field_name, category in (
                    ("belegnr", "beleg"),
                    ("kostentraeger_ik", "ik"),
                    ("krankenkasse_ik", "ik"),
                    ("leistungserbringer_ik", "ik"),
                ):
                    if rec.get(field_name):
                        replacement = self._pseudonym(category, rec[field_name], rec[field_name])
                        self._remember(rec[field_name], replacement)
                        rec[field_name] = replacement

        # Safety net: records also carry raw segments ('raw_segments',
        # 'raw_fields', 'rohfelder') that still contain plain text after the
        # targeted replacements above. Traverse the whole record to scrub any
        # remaining occurrences of known secrets.
        for rec in result:
            self._walk_and_scrub(rec)

        return result

    def _walk_and_scrub(self, node: Any) -> Any:
        """Apply known replacements to every string in a nested structure.

        Mutates dicts and lists in place; rebuilds tuples since they are immutable.
        """
        if isinstance(node, dict):
            for key, value in list(node.items()):
                node[key] = self._walk_and_scrub(value)
            return node
        if isinstance(node, list):
            for index, value in enumerate(node):
                node[index] = self._walk_and_scrub(value)
            return node
        if isinstance(node, tuple):
            return tuple(self._walk_and_scrub(item) for item in node)
        if isinstance(node, str):
            return self._replace_exact_field(node)
        return node

    def _replace_exact_field(self, value: str) -> str:
        """Replace *value* only when it matches a known original completely.

        Intentionally avoids substring replacement: short first names in real
        files appear inside unrelated words (e.g., "Anna" inside
        "Annahmestelle", "Ort" inside "Sortierung"). Structured fields hold
        one value per field, so exact equality is both sufficient and safe.

        For free-text messages where names appear mid-sentence, use ``text()``.
        """
        key = value.strip()
        if key in self._replacements:
            replacement = self._replacements[key]
            return replacement if replacement else "***"
        return value

    def _replace_physician(self, record: dict[str, Any]) -> None:
        """Replace only LANR (identifies a person) while keeping BSNR (practice site)."""
        zhe = record.get("verordnung")
        if not isinstance(zhe, dict) or not zhe.get("lanr"):
            return
        replacement = self._pseudonym("arzt", zhe["lanr"], zhe["lanr"])
        self._remember(zhe["lanr"], replacement)
        zhe["lanr"] = replacement
        # Rebuild the combined display string so the real LANR does not leak
        if zhe.get("arzt_text"):
            zhe["arzt_text"] = " · ".join(
                p
                for p in [
                    f"BSNR {zhe.get('bsnr')}" if zhe.get("bsnr") else "",
                    f"LANR {replacement}",
                ]
                if p
            )
        if isinstance(zhe.get("rohfelder"), list) and len(zhe["rohfelder"]) > 1:
            zhe["rohfelder"][1] = replacement

    def _remember(self, original: Any, replacement: str) -> None:
        """Record a replacement so it also applies to free-text error messages."""
        text = str(original or "").strip()
        if len(text) >= 3:  # Shorter values would cause too many false matches
            self._replacements[text] = replacement

    # -------------------------------------------------------------- Free text

    def text(self, wert: Any) -> str:
        """Apply all assigned replacements to a free-text string.

        Needed for error lists where validation rules quote field values in
        messages (e.g. ``Versichertennummer "E430685837" hat ungültiges Format``).
        Call after ``belege()`` so replacements have been populated.
        """
        result_text = str(wert or "")
        if not self.aktiv or not result_text:
            return result_text
        # Longest originals first so partial overlaps do not split tokens.
        # Word boundaries prevent short names like "Anna" from matching inside
        # unrelated words such as "Annahmestelle".
        for original in sorted(self._replacements, key=len, reverse=True):
            if original not in result_text:
                continue
            replacement = self._replacements[original] or "***"
            result_text = re.sub(
                rf"(?<![0-9A-Za-zÄÖÜäöüß]){re.escape(original)}(?![0-9A-Za-zÄÖÜäöüß])",
                replacement.replace("\\", "\\\\"),
                result_text,
            )
        return result_text

    def texte(self, werte: Iterable[Any]) -> list[str]:
        """Apply ``text()`` to each item in *werte*."""
        return [self.text(w) for w in werte]

    # ---------------------------------------------------------- ESOL file

    def esol(self, raw_content: str) -> str:
        """Anonymize a full ESOL file at segment level.

        Operates close to the raw text rather than round-tripping through the
        parser so the file stays byte-for-byte identical except for replaced
        fields, keeping segment structure, counters, and totals intact.
        """
        if not self.aktiv:
            return raw_content

        lines = raw_content.splitlines(keepends=True)
        result: list[str] = []

        for line in lines:
            body = line.rstrip("\r\n")
            line_ending = line[len(body) :]
            if not body:
                result.append(line)
                continue

            tag = body[:3]
            if tag == "NAD" and "versicherter" in self.gruppen:
                body = self._replace_fields(body, {0: "name", 1: "leer", 2: "geburt"})
            elif tag == "INV" and ("versicherter" in self.gruppen or "belegnummer" in self.gruppen):
                mapping = {}
                if "versicherter" in self.gruppen:
                    mapping[0] = "versnr"
                if "belegnummer" in self.gruppen:
                    mapping[3] = "beleg"
                body = self._replace_fields(body, mapping)
            elif tag == "FKT" and "belegnummer" in self.gruppen:
                # IK of service provider, payer, health insurer, sender
                body = self._replace_fields(body, {2: "ik", 3: "ik", 4: "ik", 5: "ik"})
            elif tag == "UNB" and "belegnummer" in self.gruppen:
                # Interchange sender and recipient
                body = self._replace_fields(body, {1: "ik", 2: "ik"})
            elif tag == "URI" and "belegnummer" in self.gruppen:
                # Original invoice: service provider IK and record number
                body = self._replace_fields(body, {0: "ik", 3: "beleg"})
            elif tag == "ZHE" and "arzt" in self.gruppen:
                body = self._replace_fields(body, {1: "lanr"})
            elif tag == "DIA" and "diagnosen" in self.gruppen:
                body = self._replace_fields(body, {0: "diagnose", 1: "leer"})
            elif tag == "NAM" and "praxis" in self.gruppen:
                body = self._replace_fields(body, {0: "praxis", 1: "leer", 2: "leer", 3: "leer"})

            result.append(body + line_ending)

        return "".join(result)

    def _replace_fields(self, segment: str, mapping: dict[int, str]) -> str:
        """Replace selected fields of *segment*, splitting on unescaped ``'+'``."""
        terminator = "'" if segment.endswith("'") else ""
        core = segment[:-1] if terminator else segment

        fields = _teile_felder(core)
        if not fields:
            return segment

        for index, kind in mapping.items():
            pos = index + 1  # Field 0 is the segment tag
            if pos >= len(fields) or not fields[pos]:
                continue
            fields[pos] = self._replacement_value(kind, fields[pos])

        return "+".join(fields) + terminator

    def _replacement_value(self, kind: str, original: str) -> str:
        if kind == "leer":
            return ""
        if kind == "geburt":
            return self._birth_date(original)
        category = {
            "name": "versicherter",
            "versnr": "versichertennummer",
            "lanr": "arzt",
            "diagnose": "diagnose",
            "praxis": "praxis",
            "beleg": "beleg",
        }.get(kind, kind)
        replacement = self._pseudonym(category, original, original)
        self._remember(original, replacement)
        return replacement

    # ------------------------------------------------------------- Summary

    def bericht(self) -> list[str]:
        """Return summary lines for a report header (categories and counts only)."""
        if not self.aktiv:
            return [tr("Anonymisation: off — the report contains plain-text data.")]

        lines = [tr("Anonymisation: on")]
        for name in sorted(self.gruppen):
            lines.append(f"  {FIELD_GROUPS[name]['label']}: {FIELD_GROUPS[name]['felder']}")
        for category, table in sorted(self._zuordnung.items()):
            lines.append(
                tr("  {n_tabelle}× {kategorie} replaced").format(
                    n_tabelle=len(table), kategorie=category
                )
            )
        if "versicherter" in self.gruppen:
            lines.append(tr("  Date of birth shortened to the year of birth"))
        lines.append(tr("  Pseudonyms are only valid within this export."))
        return lines


# Categories whose ESOL field is free text (type AN). A readable pseudonym is
# preferable to a character-preserving mask ("Stein" -> "Aaaaa" helps nobody),
# and field lengths (last name 47, first name 30) easily fit "Versicherter A".
_FREE_TEXT_CATEGORIES = {"versicherter", "praxis"}

_READABLE_NAMES = {
    "versicherter": "Versicherter",
    "versichertennummer": "Versicherter",
    "arzt": "Arzt",
    "praxis": "Praxis",
    "diagnose": "Diagnose",
    "beleg": "Beleg",
    "ik": "IK",
}


def _teile_felder(kern: str) -> list[str]:
    """Split a segment body on ``'+'`` while respecting the ESOL escape character ``'?'``.

    Example: ``'NAD+Mü?+ller+Max'`` yields three fields, not four.
    """
    fields: list[str] = []
    current: list[str] = []
    escaped = False
    for ch in kern:
        if escaped:
            current.append(ch)
            escaped = False
            continue
        if ch == "?":
            current.append(ch)
            escaped = True
            continue
        if ch == "+":
            fields.append("".join(current))
            current = []
            continue
        current.append(ch)
    fields.append("".join(current))
    return fields


def esol_header_lines(anonymisierer: Anonymizer, quelldatei: str = "") -> str:
    """Build companion notice text for an anonymized ESOL file.

    Intentionally NOT written into the ESOL file itself because ESOL has no
    comment syntax (any extra line would be an invalid segment).
    """
    lines = [
        tr("Anonymised copy of an ESOL billing file"),
        "=" * 48,
    ]
    if quelldatei:
        lines.append(tr("Source file: {quelldatei}").format(quelldatei=quelldatei))
    lines.append(
        tr("Generated on: {v2}").format(v2=datetime.datetime.now().strftime("%d.%m.%Y %H:%M"))
    )
    lines.append("")
    lines.extend(anonymisierer.bericht())
    lines.append("")
    lines.append(
        tr(
            "The date of birth was set to 1 January of the year of birth so that the file "
            "contains a valid date. The day is made up — only the year comes from the original."
        )
    )
    lines.append(tr("This file is intended for error analysis and must NOT be billed."))
    return "\n".join(lines) + "\n"


def anonymize_file(
    quelle: Path,
    ziel: Path,
    gruppen: Iterable[str] | None = None,
    begleitdatei: bool = True,
) -> tuple[Path, Anonymizer]:
    """Write an anonymized copy of *quelle* to *ziel* and return ``(target_path, anonymizer)``.

    Args:
        quelle: Path to the source ESOL file.
        ziel: Path for the anonymized output file.
        gruppen: Optional iterable of field group names to anonymize.
        begleitdatei: Whether to write an accompanying ``.anonym.txt`` summary.

    Returns:
        Tuple ``(ziel, Anonymizer)``.
    """
    from py_esol.core.correction import read_esol_file_text

    content = read_esol_file_text(quelle)
    anon = Anonymizer(gruppen=gruppen, stil=STYLE_FORMAT_PRESERVING)
    anonymized_content = anon.esol(content)

    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(anonymized_content, encoding="iso-8859-1")

    if begleitdatei:
        ziel.with_suffix(ziel.suffix + ".anonym.txt").write_text(
            esol_header_lines(anon, quelle.name), encoding="utf-8"
        )

    return ziel, anon
