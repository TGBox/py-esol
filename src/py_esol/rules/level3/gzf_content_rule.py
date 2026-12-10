from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper

# Prescription segments by service area. The co-payment indicator is at the
# same field position (4th field, index 3) in all of them.
_PRESCRIPTION_SEGMENTS = ("ZHE", "ZHI", "ZHK", "ZHH", "ZKT", "ZHB", "ZSP")
_COPAY_IND_FIELD = 3

# Co-payment indicators for which no co-payment exists that could be reclaimed
# (Annex 3 to TP 5, section 8.1.3).
#
# Only "0" (no statutory co-payment) belongs here. Indicator "1" (exempt from
# co-payment) is a valid case for a co-payment claim per TA1 section 7.4.2.2:
# the original invoice was reduced by the co-payment, the insured does not pay
# due to reaching the burden limit, and the provider reclaims it from the payer
# under SGB V § 43c.
_NO_COPAY_INDICATORS = {
    "0": tr("No statutory co-payment"),
}


class GzfContentRule(RuleInterface):
    """Rule 1.3.12 — GZF segment content validation (VK 03 only)."""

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
                gzf_seg = None
                gzf_seg_index = None
                ehe_segments = []
                zhe_seg = None

                for seg in block:
                    if seg.get("tag") == "GZF":
                        gzf_seg = seg
                        gzf_seg_index = self._find_global_index(msg, seg)
                    if seg.get("tag") == "EHE":
                        ehe_segments.append(seg)
                    if seg.get("tag") in _PRESCRIPTION_SEGMENTS and zhe_seg is None:
                        zhe_seg = seg

                if vk != "03" and gzf_seg is not None:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.12.1",
                            tr(
                                "GZF (block {block_idx}): GZF segment may only be present with "
                                "VK 03 (co-payment claim)."
                            ).format(block_idx=block_idx),
                            "GZF",
                            gzf_seg_index,
                        )
                    )

                if vk == "03" and gzf_seg is None:
                    inv_seg_index = self._find_global_index(msg, block[0])
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.12.1",
                            tr(
                                "INV block {block_idx}: GZF segment missing. "
                                "With VK 03 a GZF segment must be present."
                            ).format(block_idx=block_idx),
                            "INV",
                            inv_seg_index,
                        )
                    )
                    continue

                if gzf_seg is None:
                    continue

                gzf_total = ContentHelper.parse_decimal(ContentHelper.get_field(gzf_seg, 0))
                gzf_pct = ContentHelper.parse_decimal(ContentHelper.get_field(gzf_seg, 1))
                gzf_flat = ContentHelper.parse_decimal(ContentHelper.get_field(gzf_seg, 2))

                # 1.3.12.3 — Claim despite exemption / no co-payment.
                # The prescription segment indicates no statutory co-payment,
                # yet GZF claims an amount.
                if zhe_seg is not None and gzf_total is not None:
                    copay_ind = (ContentHelper.get_field(zhe_seg, _COPAY_IND_FIELD) or "").strip()
                    if copay_ind in _NO_COPAY_INDICATORS and abs(gzf_total) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.12.3",
                                tr(
                                    "GZF (block {block_idx}): Claim of {v2} although {tag} "
                                    "carries co-payment indicator {zkz} ({v3}). "
                                    "There is no co-payment that could be claimed."
                                ).format(
                                    block_idx=block_idx,
                                    v2=ContentHelper.format_decimal(gzf_total),
                                    tag=zhe_seg.get("tag"),
                                    zkz=copay_ind,
                                    v3=_NO_COPAY_INDICATORS[copay_ind],
                                ),
                                "GZF",
                                gzf_seg_index,
                            )
                        )

                # 1.3.12.4 — Zero-amount claim.
                # Mathematically valid, but semantically claims nothing.
                if gzf_total is not None and abs(gzf_total) <= 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.12.4",
                            tr(
                                "GZF (block {block_idx}): Total claim is 0.00. A co-payment claim "
                                "without an amount serves no purpose — the record does not belong "
                                "in a VK 03 file."
                            ).format(block_idx=block_idx),
                            "GZF",
                            gzf_seg_index,
                        )
                    )

                if gzf_total is not None:
                    calc_pct = gzf_pct or 0.0
                    calc_flat = gzf_flat or 0.0
                    calculated = ContentHelper.round_commercial(calc_pct + calc_flat)
                    gzf_total = ContentHelper.round_commercial(gzf_total)

                    if abs(gzf_total - calculated) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.12.2",
                                tr(
                                    "GZF (block {block_idx}): Total claim {v2} ≠ percentage "
                                    "co-payment {v3} + flat co-payment {v4} = {v5}."
                                ).format(
                                    block_idx=block_idx,
                                    v2=ContentHelper.format_decimal(gzf_total),
                                    v3=ContentHelper.format_decimal(calc_pct),
                                    v4=ContentHelper.format_decimal(calc_flat),
                                    v5=ContentHelper.format_decimal(calculated),
                                ),
                                "GZF",
                                gzf_seg_index,
                            )
                        )

                if gzf_pct is not None:
                    calculated_pct_copay = 0.0
                    for ehe in ehe_segments:
                        quantity = (
                            ContentHelper.parse_decimal(ContentHelper.get_field(ehe, 2)) or 0.0
                        )
                        copay_amount = ContentHelper.parse_decimal(ContentHelper.get_field(ehe, 5))
                        if copay_amount is not None:
                            calculated_pct_copay += copay_amount * quantity

                    calculated_pct_copay = ContentHelper.round_commercial(calculated_pct_copay)
                    gzf_pct_rounded = ContentHelper.round_commercial(gzf_pct)

                    if abs(gzf_pct_rounded - calculated_pct_copay) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.12.2",
                                tr(
                                    "GZF (block {block_idx}): Claimed percentage co-payment {v2} "
                                    "does not match SUM(EHE.co-payment × quantity) = {v3}."
                                ).format(
                                    block_idx=block_idx,
                                    v2=ContentHelper.format_decimal(gzf_pct_rounded),
                                    v3=ContentHelper.format_decimal(calculated_pct_copay),
                                ),
                                "GZF",
                                gzf_seg_index,
                            )
                        )

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
