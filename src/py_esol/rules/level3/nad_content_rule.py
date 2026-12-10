import re
from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class NadContentRule(RuleInterface):
    """Rule 1.3.7 — NAD segment content validation."""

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
                inv_seg = block[0]
                insured_nr = ContentHelper.get_field(inv_seg, 0)
                insured_status = ContentHelper.get_field(inv_seg, 1)
                has_insured_info = bool(insured_nr or insured_status)

                for seg in block:
                    if seg.get("tag") != "NAD":
                        continue

                    seg_index = self._find_global_index(msg, seg)

                    # 1.3.7.1: Last name
                    last_name = ContentHelper.get_field(seg, 0)
                    if last_name and len(last_name) > 47:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.7.1",
                                tr(
                                    "NAD (block {block_idx}): Last name exceeds 47 characters."
                                ).format(block_idx=block_idx),
                                "NAD",
                                seg_index,
                            )
                        )

                    # 1.3.7.2: First name
                    first_name = ContentHelper.get_field(seg, 1)
                    if first_name and len(first_name) > 30:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.7.2",
                                tr(
                                    "NAD (block {block_idx}): First name exceeds 30 characters."
                                ).format(block_idx=block_idx),
                                "NAD",
                                seg_index,
                            )
                        )

                    # 1.3.7.3: Date of birth
                    birth_date = ContentHelper.get_field(seg, 2)
                    if birth_date:
                        if not ContentHelper.is_valid_date(birth_date, allow_partial_zero=True):
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.7.3",
                                    tr(
                                        'NAD (block {block_idx}): Date of birth "{birth_date}" '
                                        "is not a valid date."
                                    ).format(block_idx=block_idx, birth_date=birth_date),
                                    "NAD",
                                    seg_index,
                                )
                            )
                        elif ContentHelper.is_date_in_future(birth_date):
                            errors.append(
                                ValidationError.warning(
                                    3,
                                    "1.3.7.3",
                                    tr(
                                        'NAD (block {block_idx}): Date of birth "{birth_date}" '
                                        "is in the future."
                                    ).format(block_idx=block_idx, birth_date=birth_date),
                                    "NAD",
                                    seg_index,
                                )
                            )

                    # 1.3.7.4: Address mandatory if insurance number/status is unknown
                    if not has_insured_info:
                        street = ContentHelper.get_field(seg, 3)
                        postal_code = ContentHelper.get_field(seg, 4)
                        city = ContentHelper.get_field(seg, 5)

                        if not street:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.7.4",
                                    tr(
                                        "NAD (block {block_idx}): Street is mandatory if "
                                        "insurance number/status is unknown."
                                    ).format(block_idx=block_idx),
                                    "NAD",
                                    seg_index,
                                )
                            )
                        if not postal_code:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.7.4",
                                    tr(
                                        "NAD (block {block_idx}): Postal code is mandatory if "
                                        "insurance number/status is unknown."
                                    ).format(block_idx=block_idx),
                                    "NAD",
                                    seg_index,
                                )
                            )
                        if not city:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.7.4",
                                    tr(
                                        "NAD (block {block_idx}): City is mandatory if "
                                        "insurance number/status is unknown."
                                    ).format(block_idx=block_idx),
                                    "NAD",
                                    seg_index,
                                )
                            )

                        country = ContentHelper.get_field(seg, 6)
                        if not country and postal_code and not re.match(r"^\d{5}$", postal_code):
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.7.4",
                                    tr(
                                        'NAD (block {block_idx}): Postal code "{plz}" '
                                        "must be 5 numeric digits (domestic)."
                                    ).format(block_idx=block_idx, plz=postal_code),
                                    "NAD",
                                    seg_index,
                                )
                            )

                    break  # One NAD per INV block

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
