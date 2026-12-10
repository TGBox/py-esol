from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class BesContentRule(RuleInterface):
    """Rule 1.3.11 — BES segment content validation (amount totals)."""

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()
        vk = ContentHelper.get_file_vk(context.get_parsed_segments())

        for msg in messages:
            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                bes_seg = None
                bes_seg_index = None
                detail_segments = []
                mws_segments = []

                detail_tags = {
                    "EHE",
                    "EHI",
                    "EHK",
                    "EHH",
                    "EKT",
                    "EHB",
                    "ENF",
                    "ESP",
                    "EGV",
                    "EHP",
                    "AHK",
                    "EMP",
                }

                for seg in block:
                    tag = seg.get("tag")
                    if tag == "BES":
                        bes_seg = seg
                        bes_seg_index = self._find_global_index(msg, seg)
                    elif tag in detail_tags:
                        detail_segments.append(seg)
                    elif tag == "MWS":
                        mws_segments.append(seg)

                if vk == "03":
                    if bes_seg is not None:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.11.1",
                                tr(
                                    "BES (block {block_idx}): BES segment must not be present "
                                    "for VK 03 (co-payment claim)."
                                ).format(block_idx=block_idx),
                                "BES",
                                bes_seg_index,
                            )
                        )
                    continue

                if vk in ["01", "02", "04", "10"] and bes_seg is None:
                    inv_seg_index = self._find_global_index(msg, block[0])
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.11.1",
                            tr(
                                "INV block {block_idx}: BES segment missing. "
                                "With VK {vk} a BES segment must be present."
                            ).format(block_idx=block_idx, vk=vk),
                            "INV",
                            inv_seg_index,
                        )
                    )
                    continue

                if bes_seg is None:
                    continue

                # 1.3.11.2 Gross calculation
                calculated_gross = 0.0
                calculated_pct_copay = 0.0

                for seg in detail_segments:
                    tag = seg.get("tag")
                    if tag == "EHI":
                        qty_idx, amount_idx, copay_idx = 2, 4, None
                    elif tag == "ENF":
                        qty_idx, amount_idx, copay_idx = 3, 4, 6
                    elif tag == "EHE":
                        qty_idx, amount_idx, copay_idx = 2, 3, 5
                    else:
                        qty_idx, amount_idx, copay_idx = 2, 3, None

                    quantity = (
                        ContentHelper.parse_decimal(ContentHelper.get_field(seg, qty_idx)) or 0.0
                    )
                    unit_amount = (
                        ContentHelper.parse_decimal(ContentHelper.get_field(seg, amount_idx)) or 0.0
                    )
                    calculated_gross += unit_amount * quantity

                    if copay_idx is not None:
                        copay_amount = ContentHelper.parse_decimal(
                            ContentHelper.get_field(seg, copay_idx)
                        )
                        if copay_amount is not None:
                            calculated_pct_copay += copay_amount * quantity

                total_mws = 0.0
                for mws in mws_segments:
                    mws_amount = ContentHelper.parse_decimal(ContentHelper.get_field(mws, 1)) or 0.0
                    total_mws += mws_amount

                calculated_gross += total_mws
                calculated_gross = ContentHelper.round_commercial(calculated_gross)

                bes_gross = ContentHelper.parse_decimal(ContentHelper.get_field(bes_seg, 0)) or 0.0
                bes_gross = ContentHelper.round_commercial(bes_gross)

                if abs(bes_gross - calculated_gross) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.11.2",
                            tr(
                                "BES (block {block_idx}): Gross total {v2} does not match "
                                "calculated value {v3} (difference: {v4})."
                            ).format(
                                block_idx=block_idx,
                                v2=ContentHelper.format_decimal(bes_gross),
                                v3=ContentHelper.format_decimal(calculated_gross),
                                v4=ContentHelper.format_decimal(abs(bes_gross - calculated_gross)),
                            ),
                            "BES",
                            bes_seg_index,
                        )
                    )

                # 1.3.11.4 Percentage co-payment
                calculated_pct_copay = ContentHelper.round_commercial(calculated_pct_copay)

                bes_pct_copay = ContentHelper.parse_decimal(ContentHelper.get_field(bes_seg, 2))
                if bes_pct_copay is not None:
                    bes_pct_copay = ContentHelper.round_commercial(bes_pct_copay)
                    if abs(bes_pct_copay - calculated_pct_copay) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.11.4",
                                tr(
                                    "BES (block {block_idx}): Total percentage co-payment {v2} "
                                    "does not match calculated value {v3}."
                                ).format(
                                    block_idx=block_idx,
                                    v2=ContentHelper.format_decimal(bes_pct_copay),
                                    v3=ContentHelper.format_decimal(calculated_pct_copay),
                                ),
                                "BES",
                                bes_seg_index,
                            )
                        )

                # 1.3.11.3 Total co-payment
                bes_total_copay = ContentHelper.parse_decimal(ContentHelper.get_field(bes_seg, 1))
                bes_flat_copay = ContentHelper.parse_decimal(ContentHelper.get_field(bes_seg, 3))

                if bes_total_copay is not None:
                    calc_pct_copay = bes_pct_copay or 0.0
                    calc_flat_copay = bes_flat_copay or 0.0
                    calculated_total_copay = ContentHelper.round_commercial(
                        calc_pct_copay + calc_flat_copay
                    )
                    bes_total_copay = ContentHelper.round_commercial(bes_total_copay)

                    if abs(bes_total_copay - calculated_total_copay) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.11.3",
                                tr(
                                    "BES (block {block_idx}): Total co-payment {v2} "
                                    "≠ percentage co-payment {v3} + flat co-payment {v4} = {v5}."
                                ).format(
                                    block_idx=block_idx,
                                    v2=ContentHelper.format_decimal(bes_total_copay),
                                    v3=ContentHelper.format_decimal(calc_pct_copay),
                                    v4=ContentHelper.format_decimal(calc_flat_copay),
                                    v5=ContentHelper.format_decimal(calculated_total_copay),
                                ),
                                "BES",
                                bes_seg_index,
                            )
                        )

                # 1.3.11.5 Flat co-payment maximum limit
                if bes_flat_copay is not None and bes_flat_copay > 0:
                    max_flat = bes_gross - (bes_pct_copay or 0.0)
                    expected_flat = min(10.00, max_flat)
                    expected_flat = ContentHelper.round_commercial(max(0.0, expected_flat))

                    if abs(bes_flat_copay - expected_flat) > 0.005:
                        errors.append(
                            ValidationError.warning(
                                3,
                                "1.3.11.5",
                                tr(
                                    "BES (block {block_idx}): Flat co-payment {v2} "
                                    "— expected: {v3} (10.00 EUR, max gross - perc. co-payment)."
                                ).format(
                                    block_idx=block_idx,
                                    v2=ContentHelper.format_decimal(bes_flat_copay),
                                    v3=ContentHelper.format_decimal(expected_flat),
                                ),
                                "BES",
                                bes_seg_index,
                            )
                        )

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
