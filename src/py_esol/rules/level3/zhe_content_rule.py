import re
from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class ZheContentRule(RuleInterface):
    """Rule 1.3.9 — ZHE segment content validation (remedy prescription data)."""

    # Co-payment key, Annex 3 section 8.1.3 — only 0 through 5 are assigned.
    VALID_COPAYMENT_IND = ["0", "1", "2", "3", "4", "5"]

    # Prescription type key for remedies, Annex 3 section 8.1.12: 01-05, 10, 11.
    # Value 99 comes from TA1 (ZHE segment) for cases outside the two remedy
    # directives.
    VALID_PRESCRIPTION_TYPE = ["01", "02", "03", "04", "05", "10", "11", "99"]

    # Prescription particularities key, Annex 3 section 8.1.11
    VALID_PRESCRIPTION_SPECIAL = ["1", "2", "3", "4", "7", "8", "9"]

    # Accident/other key, Annex 3 section 8.1.2
    VALID_ACCIDENT_INDICATOR = ["1", "2", "3"]

    # BVG/SER key, Annex 3 section 8.1.2.1 — only 6 is assigned
    VALID_BVG_SER = ["6"]

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        for msg in messages:
            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                for seg in block:
                    if seg.get("tag") != "ZHE":
                        continue

                    seg_index = self._find_global_index(msg, seg)
                    self._validate_zhe(seg, seg_index, block_idx, errors)

                    break  # One ZHE per INV block

        return errors

    def _validate_zhe(
        self,
        seg: dict[str, Any],
        seg_index: int,
        block_idx: int,
        errors: list[ValidationError],
    ) -> None:
        # 1.3.9.1: BSNR
        bsnr = ContentHelper.get_field(seg, 0)
        if bsnr and not re.match(r"^\d{1,9}$", bsnr):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.1",
                    tr(
                        'ZHE (block {block_idx}): BSNR "{bsnr}" must be numeric (max. 9 digits).'
                    ).format(block_idx=block_idx, bsnr=bsnr),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.2: LANR
        lanr = ContentHelper.get_field(seg, 1)
        if lanr and not re.match(r"^\d{1,9}$", lanr):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.2",
                    tr(
                        'ZHE (block {block_idx}): LANR "{lanr}" must be numeric (max. 9 digits).'
                    ).format(block_idx=block_idx, lanr=lanr),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.3: Prescription date
        prescription_date = ContentHelper.get_field(seg, 2)
        if prescription_date and not ContentHelper.is_valid_date(prescription_date):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.3",
                    tr(
                        'ZHE (block {block_idx}): Prescription date "{prescription_date}" '
                        "is not a valid date."
                    ).format(block_idx=block_idx, prescription_date=prescription_date),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.4: Co-payment indicator
        copay_ind = ContentHelper.get_field(seg, 3)
        if copay_ind and copay_ind not in self.VALID_COPAYMENT_IND:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.4",
                    tr(
                        'ZHE (block {block_idx}): Co-payment indicator "{zuz_kz}" '
                        "is invalid according to key 8.1.3."
                    ).format(block_idx=block_idx, zuz_kz=copay_ind),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.5: Diagnosis group
        diag_group = ContentHelper.get_field(seg, 4)
        if diag_group:
            if len(diag_group) > 4:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.5",
                        tr(
                            'ZHE (block {block_idx}): Diagnosis group "{diag_group}" '
                            "exceeds 4 characters."
                        ).format(block_idx=block_idx, diag_group=diag_group),
                        "ZHE",
                        seg_index,
                    )
                )
            if not re.match(r"^[0-9A-Za-z]+$", diag_group):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.5",
                        tr(
                            'ZHE (block {block_idx}): Diagnosis group "{diag_group}" '
                            "may only contain digits and letters (no umlauts, no spaces)."
                        ).format(block_idx=block_idx, diag_group=diag_group),
                        "ZHE",
                        seg_index,
                    )
                )

        # 1.3.9.6: Prescription type
        prescription_type = ContentHelper.get_field(seg, 5)
        if prescription_type and not re.match(r"^\d{2}$", prescription_type):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.6",
                    tr(
                        'ZHE (block {block_idx}): Prescription type "{prescription_type}" '
                        "must be 2 numeric digits."
                    ).format(block_idx=block_idx, prescription_type=prescription_type),
                    "ZHE",
                    seg_index,
                )
            )
        elif prescription_type and prescription_type not in self.VALID_PRESCRIPTION_TYPE:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.6",
                    tr(
                        'ZHE (block {block_idx}): Prescription type "{prescription_type}" is not '
                        "a key value according to Annex 3 section 8.1.12. Permitted: {listing}."
                    ).format(
                        block_idx=block_idx,
                        prescription_type=prescription_type,
                        listing=", ".join(self.VALID_PRESCRIPTION_TYPE),
                    ),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.12: Prescription particularities (key 8.1.11)
        particularity = ContentHelper.get_field(seg, 6)
        if particularity and particularity not in self.VALID_PRESCRIPTION_SPECIAL:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.12",
                    tr(
                        "ZHE (block {block_idx}): Indicator prescription particularities "
                        '"{special}" is not a key value according to '
                        "Annex 3 section 8.1.11. Permitted: {listing}."
                    ).format(
                        block_idx=block_idx,
                        special=particularity,
                        listing=", ".join(self.VALID_PRESCRIPTION_SPECIAL),
                    ),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.13: Accident indicator (key 8.1.2)
        accident_ind = ContentHelper.get_field(seg, 7)
        if accident_ind and accident_ind not in self.VALID_ACCIDENT_INDICATOR:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.13",
                    tr(
                        'ZHE (block {block_idx}): Accident indicator "{accident}" is not '
                        "a key value according to Annex 3 section 8.1.2. Permitted: {listing}."
                    ).format(
                        block_idx=block_idx,
                        accident=accident_ind,
                        listing=", ".join(self.VALID_ACCIDENT_INDICATOR),
                    ),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.14: Indicator BVG/other/SER (key 8.1.2.1)
        bvg = ContentHelper.get_field(seg, 8)
        if bvg and bvg not in self.VALID_BVG_SER:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.14",
                    tr(
                        'ZHE (block {block_idx}): Indicator BVG/other/SER "{bvg}" is not '
                        "a key value according to Annex 3 section 8.1.2.1. Only 6 is permitted."
                    ).format(block_idx=block_idx, bvg=bvg),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.15: Treatment start field is deprecated
        # TA1, ZHE segment: this field is no longer populated and is transmitted empty.
        treatment_start = ContentHelper.get_field(seg, 9)
        if treatment_start:
            errors.append(
                ValidationError.warning(
                    3,
                    "1.3.9.15",
                    tr(
                        "ZHE (block {block_idx}): The treatment start field is filled with "
                        '"{treatment_start}". According to Annex 1 it is no longer filled '
                        "and is transmitted as an empty field."
                    ).format(block_idx=block_idx, treatment_start=treatment_start),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.7: Leading symptoms
        leading_sym = ContentHelper.get_field(seg, 12)
        if leading_sym:
            if len(leading_sym) != 4:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.7",
                        tr(
                            'ZHE (block {block_idx}): Leading symptoms "{lead_sym}" '
                            "must have 4 digits."
                        ).format(block_idx=block_idx, lead_sym=leading_sym),
                        "ZHE",
                        seg_index,
                    )
                )
            elif leading_sym != "9999" and not re.match(r"^[01]{4}$", leading_sym):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.7",
                        tr(
                            'ZHE (block {block_idx}): Leading symptoms "{lead_sym}" '
                            "must consist of 0 and 1 (or 9999)."
                        ).format(block_idx=block_idx, lead_sym=leading_sym),
                        "ZHE",
                        seg_index,
                    )
                )

            # 1.3.9.8: Individual leading symptoms
            indiv_leading_sym = ContentHelper.get_field(seg, 13)
            if leading_sym != "9999":
                needs_individual = False
                if leading_sym == "0000" or len(leading_sym) == 4 and leading_sym[3] == "1":
                    needs_individual = True

                if needs_individual and not indiv_leading_sym:
                    errors.append(
                        ValidationError.warning(
                            3,
                            "1.3.9.8",
                            tr(
                                "ZHE (block {block_idx}): Individual leading symptoms missing "
                                '(mandatory if leading symptoms="{lead_sym}").'
                            ).format(block_idx=block_idx, lead_sym=leading_sym),
                            "ZHE",
                            seg_index,
                        )
                    )

        # 1.3.9.9: Urgent need for treatment
        urgent = ContentHelper.get_field(seg, 14)
        if urgent and urgent not in ["0", "1"]:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.9",
                    tr(
                        'ZHE (block {block_idx}): Urgent need for treatment "{urgent}" '
                        "must be 0 or 1."
                    ).format(block_idx=block_idx, urgent=urgent),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.10: Remedy area
        remedy_area = ContentHelper.get_field(seg, 15)
        if remedy_area and remedy_area not in ["1", "2", "3", "4", "5"]:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.10",
                    tr('ZHE (block {block_idx}): Remedy area "{remedy_area}" must be 1-5.').format(
                        block_idx=block_idx, remedy_area=remedy_area
                    ),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.11: Therapy frequency
        therapy_freq = ContentHelper.get_field(seg, 16)
        if therapy_freq and not re.match(r"^\d$", therapy_freq):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.11",
                    tr(
                        'ZHE (block {block_idx}): Therapy frequency "{therapy_freq}" '
                        "must be a single digit."
                    ).format(block_idx=block_idx, therapy_freq=therapy_freq),
                    "ZHE",
                    seg_index,
                )
            )

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
