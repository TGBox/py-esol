from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class SkzContentRule(RuleInterface):
    """Rule 1.3.14 — SKZ segment content validation (cost approval / authorization).

    Validates against:
    * TA1 section 5.5.3.3, segment SKZ: approval indicator (..20 AN M),
      approval date (8 N M), approval type (2 AN M).
    * Annex 3 section 8.1.17 (approval type): two-character code where the
      first character is the service area collective group key and the second
      is the type. For remedies (Heilmittel), only B2 is assigned; B1 is
      explicitly marked as unassigned.
    """

    # Annex 3, section 8.1.17 — complete key list
    ART_DER_GENEHMIGUNG = {
        "A1",
        "A2",
        "B1",
        "B2",
        "C1",
        "C2",
        "D1",
        "E1",
        "E2",
        "F1",
        "G1",
        "H1",
        "I1",
        "J1",
        "K1",
        "L1",
        "M1",
        "N1",
        "O1",
        "Q1",
        "R1",
        "R2",
    }

    # Values explicitly listed as unassigned in Annex 3
    NICHT_BELEGT = {"B1"}

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        service_area = (
            ContentHelper.get_file_leistungsbereich(context.get_parsed_segments()) or ""
        ).upper()

        for msg in context.get_messages():
            if msg.get("type") != "SLLA":
                continue

            for block_idx, block in enumerate(ContentHelper.extract_inv_blocks(msg)):
                for seg in block:
                    if seg.get("tag") != "SKZ":
                        continue
                    self._validate_skz(
                        seg,
                        self._index(msg, seg),
                        block_idx,
                        service_area,
                        errors,
                    )

        return errors

    def _validate_skz(
        self,
        seg: dict[str, Any],
        seg_index: int,
        block_idx: int,
        service_area: str,
        errors: list[ValidationError],
    ) -> None:
        indicator = ContentHelper.get_field(seg, 0)
        if indicator and len(indicator) > 20:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.14.1",
                    tr(
                        'SKZ (block {block_idx}): Approval indicator "{kennzeichen}" '
                        "exceeds 20 characters."
                    ).format(block_idx=block_idx, kennzeichen=indicator),
                    "SKZ",
                    seg_index,
                )
            )

        approval_date = ContentHelper.get_field(seg, 1)
        if approval_date and not ContentHelper.is_valid_date(approval_date):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.14.2",
                    tr(
                        'SKZ (block {block_idx}): Approval date "{datum}" '
                        "is not a valid date (YYYYMMDD expected)."
                    ).format(block_idx=block_idx, datum=approval_date),
                    "SKZ",
                    seg_index,
                )
            )
        elif approval_date and ContentHelper.is_date_in_future(approval_date):
            errors.append(
                ValidationError.warning(
                    3,
                    "1.3.14.2",
                    tr('SKZ (block {block_idx}): Approval date "{datum}" is in the future.').format(
                        block_idx=block_idx, datum=approval_date
                    ),
                    "SKZ",
                    seg_index,
                )
            )

        approval_type = (ContentHelper.get_field(seg, 2) or "").strip()
        if not approval_type:
            return

        if approval_type not in self.ART_DER_GENEHMIGUNG:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.14.3",
                    tr(
                        'SKZ (block {block_idx}): Approval type "{art}" is not a key value '
                        "according to Annex 3 section 8.1.17."
                    ).format(block_idx=block_idx, art=approval_type),
                    "SKZ",
                    seg_index,
                )
            )
            return

        if approval_type in self.NICHT_BELEGT:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.14.3",
                    tr(
                        'SKZ (block {block_idx}): Approval type "{art}" is listed as '
                        "unassigned in Annex 3 (section 8.1.17)."
                    ).format(block_idx=block_idx, art=approval_type),
                    "SKZ",
                    seg_index,
                )
            )
            return

        # The first character is the service area collective group key and
        # must match the service area declared in the file's UNB segment.
        if service_area and approval_type[0] != service_area:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.14.4",
                    tr(
                        'SKZ (block {block_idx}): Approval type "{art}" belongs to '
                        "service area '{v2}', but the file states '{leistungsbereich}' "
                        "in the UNB segment."
                    ).format(
                        block_idx=block_idx,
                        art=approval_type,
                        v2=approval_type[0],
                        leistungsbereich=service_area,
                    ),
                    "SKZ",
                    seg_index,
                )
            )

    @staticmethod
    def _index(msg: dict[str, Any], target: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg is target:
                return msg["start"] + idx
        return msg["start"]
