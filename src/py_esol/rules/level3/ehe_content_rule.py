import re
from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class EheContentRule(RuleInterface):
    """Rule 1.3.8 — EHE segment content validation."""

    # Service provider billing group key, Annex 3 section 8.1.14:
    # maps each service area (from the UNB segment) to its permitted billing codes.
    BILLING_CODES_PER_SERVICE_SECTOR = {
        "A": {"11", "12", "13", "14", "15", "16", "17", "18", "19"},
        "B": {"21", "22", "23", "24", "25", "26", "27", "28", "29", "71", "72", "73", "74"},
        "C": {"31", "32", "33", "34"},
        "D": {"31", "32", "33", "34"},
        "E": {"41", "42", "43", "44", "45", "46", "47", "48", "49"},
        "F": {"50"},
        "G": {"55", "56", "57"},
        "H": {"61"},
        "I": {"62"},
        "J": {"65"},
        "K": {"66"},
        "L": {"63", "67"},
        "M": {"68"},
        "N": {"69"},
        "O": {"75"},
        "P": {"76"},
        "Q": {"91", "92", "93", "94"},
        "R": {"A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8"},
        "S": {"B1"},
    }

    @staticmethod
    def _is_tariff_area_assigned(area: str) -> bool:
        """Annex 3, 8.1.5.2: assigned ranges are 00-25, 50-75, and 90-99."""
        num = int(area)
        return 0 <= num <= 25 or 50 <= num <= 75 or 90 <= num <= 99

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        invoice_date = None
        for seg in context.get_parsed_segments():
            if seg.get("tag") == "REC":
                invoice_date = ContentHelper.get_field(seg, 1)
                break

        service_area = (
            ContentHelper.get_file_service_sector(context.get_parsed_segments()) or ""
        ).upper()
        allowed_codes = self.BILLING_CODES_PER_SERVICE_SECTOR.get(service_area)

        for msg in messages:
            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                pos_date_combos: dict[str, int] = {}

                for seg in block:
                    if seg.get("tag") != "EHE":
                        continue

                    seg_index = self._find_global_index(msg, seg)

                    billing_code = ContentHelper.get_field(seg, 0, 0)
                    tariff_code = ContentHelper.get_field(seg, 0, 1)

                    if billing_code and len(billing_code) != 2:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.8.1",
                                tr(
                                    'EHE (block {block_idx}): Billing code "{abr_code}" '
                                    "must have 2 digits."
                                ).format(block_idx=block_idx, abr_code=billing_code),
                                "EHE",
                                seg_index,
                            )
                        )
                    elif (
                        billing_code
                        and allowed_codes is not None
                        and billing_code not in allowed_codes
                    ):
                        # 1.3.8.7 — Billing code and service area do not match.
                        # Annex 3 section 8.1.14 assigns billing codes to service
                        # area group keys (for service area B / Heilmittel: 21-29
                        # and 71-74). A file with "B" in UNB and an aid code in
                        # EHE is internally inconsistent.
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.8.7",
                                tr(
                                    'EHE (block {block_idx}): Billing code "{abr_code}" does not '
                                    "belong to service area '{service_sector}' of the UNB "
                                    "segment. Permitted according to Annex 3 section 8.1.14: "
                                    "{listing}."
                                ).format(
                                    block_idx=block_idx,
                                    abr_code=billing_code,
                                    service_sector=service_area,
                                    listing=", ".join(sorted(allowed_codes)),
                                ),
                                "EHE",
                                seg_index,
                            )
                        )

                    if tariff_code:
                        if len(tariff_code) != 5:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.8.1",
                                    tr(
                                        'EHE (block {block_idx}): Tariff code "{tariff_code}" '
                                        "must have 5 digits."
                                    ).format(block_idx=block_idx, tariff_code=tariff_code),
                                    "EHE",
                                    seg_index,
                                )
                            )

                        # 1.3.8.8 — Tariff area (1st and 2nd digits).
                        # Annex 3 section 8.1.5.2 assigns 00-25, 50-75, 90, and
                        # 91-99; ranges 26-49 and 76-89 are reserved ("to be
                        # assigned") and do not designate a valid tariff area.
                        area = tariff_code[:2]
                        if area.isdigit() and not self._is_tariff_area_assigned(area):
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.8.8",
                                    tr(
                                        'EHE (block {block_idx}): Tariff area "{area}" from '
                                        'tariff code "{tariff_code}" is not yet assigned '
                                        "according to "
                                        "Annex 3 section 8.1.5.2 (assigned are 00-25, 50-75 "
                                        "and 90-99)."
                                    ).format(
                                        block_idx=block_idx, area=area, tariff_code=tariff_code
                                    ),
                                    "EHE",
                                    seg_index,
                                )
                            )

                        special_tariff = tariff_code[2:5]
                        if re.search(r"[a-z]", special_tariff):
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.8.1",
                                    tr(
                                        'EHE (block {block_idx}): Tariff code "{tariff_code}" '
                                        "— special tariff letters must be upper case."
                                    ).format(block_idx=block_idx, tariff_code=tariff_code),
                                    "EHE",
                                    seg_index,
                                )
                            )

                    item_nr = ContentHelper.get_field(seg, 1)
                    if item_nr and len(item_nr) != 5:
                        # TA1 for EHE field "Type of service provided":
                        # the contractually agreed 5-digit nationwide item
                        # number must be transmitted (Annex 3 section 8.2.1
                        # specifies a fixed 5-character key length).
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.8.2",
                                tr(
                                    'EHE (block {block_idx}): Billing item number "{pos_nr}" '
                                    "must have exactly 5 digits (Annex 3 section 8.2.1), "
                                    "found: {n_pos_nr} characters."
                                ).format(
                                    block_idx=block_idx, pos_nr=item_nr, n_pos_nr=len(item_nr)
                                ),
                                "EHE",
                                seg_index,
                            )
                        )

                    quantity = ContentHelper.parse_decimal(ContentHelper.get_field(seg, 2))
                    if quantity is not None and quantity <= 0:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.8.3",
                                tr(
                                    "EHE (block {block_idx}): Quantity must be > 0, found: {v2}."
                                ).format(block_idx=block_idx, v2=ContentHelper.get_field(seg, 2)),
                                "EHE",
                                seg_index,
                            )
                        )

                    unit_amount = ContentHelper.parse_decimal(ContentHelper.get_field(seg, 3))
                    if unit_amount is not None and unit_amount < 0:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.8.4",
                                tr(
                                    "EHE (block {block_idx}): Unit amount must be >= 0, "
                                    "found: {v2}."
                                ).format(block_idx=block_idx, v2=ContentHelper.get_field(seg, 3)),
                                "EHE",
                                seg_index,
                            )
                        )

                    service_date = ContentHelper.get_field(seg, 4)
                    if service_date:
                        if not ContentHelper.is_valid_date(service_date):
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.8.5",
                                    tr(
                                        'EHE (block {block_idx}): Date of service "{date_le}" '
                                        "is not a valid date."
                                    ).format(block_idx=block_idx, date_le=service_date),
                                    "EHE",
                                    seg_index,
                                )
                            )
                        elif invoice_date and service_date > invoice_date:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.8.5",
                                    tr(
                                        'EHE (block {block_idx}): Date of service "{date_le}" '
                                        'is after the invoice date "{invoice_date}".'
                                    ).format(
                                        block_idx=block_idx,
                                        date_le=service_date,
                                        invoice_date=invoice_date,
                                    ),
                                    "EHE",
                                    seg_index,
                                )
                            )

                    if item_nr and service_date:
                        key = f"{item_nr}:{service_date}"
                        pos_date_combos[key] = pos_date_combos.get(key, 0) + 1

                for key, count in pos_date_combos.items():
                    if count > 1:
                        item_nr, service_date_str = key.split(":", 1)
                        errors.append(
                            ValidationError.warning(
                                3,
                                "1.3.8.7",
                                tr(
                                    'INV block {block_idx}: Billing item number "{pos_nr}" '
                                    'appears {count}x on date "{date_value}". Identical items on '
                                    "the "
                                    "same day should be merged in one EHE (via the quantity)."
                                ).format(
                                    block_idx=block_idx,
                                    pos_nr=item_nr,
                                    count=count,
                                    date_value=service_date_str,
                                ),
                                "EHE",
                                None,
                            )
                        )

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
