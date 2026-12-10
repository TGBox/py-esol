import re
from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class InvContentRule(RuleInterface):
    """Rule 1.3.5 — INV segment content validation."""

    # Record information key, Annex 3 section 8.1.18:
    #   0 = no record transmission for the case
    #   1 = records transmitted by mail
    #   2 = records transmitted electronically (e.g., image)
    VALID_RECORD_INFORMATION = ["0", "1", "2"]

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        record_numbers_per_slga: dict[int, list[str]] = {}
        current_slga_idx = 0

        for msg_idx, msg in enumerate(messages):
            if msg.get("type") == "SLGA":
                current_slga_idx = msg_idx
                record_numbers_per_slga[current_slga_idx] = []

            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                inv_seg = block[0]
                seg_index = msg["start"] + self._find_segment_global_offset(msg, inv_seg)

                # 1.3.5.1: Insured number
                insured_nr = ContentHelper.get_field(inv_seg, 0)
                if insured_nr:
                    if len(insured_nr) > 12:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.1",
                                tr(
                                    'INV (block {block_idx}): Insurance number "{insured_nr}" '
                                    "exceeds 12 characters."
                                ).format(block_idx=block_idx, insured_nr=insured_nr),
                                "INV",
                                seg_index,
                            )
                        )

                    if not re.match(r"^[A-Za-z]\d+$", insured_nr):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.1",
                                tr(
                                    'INV (block {block_idx}): Insurance number "{insured_nr}" '
                                    "has an invalid format (letter + digits expected)."
                                ).format(block_idx=block_idx, insured_nr=insured_nr),
                                "INV",
                                seg_index,
                            )
                        )

                # 1.3.5.2: Insured status
                status = ContentHelper.get_field(inv_seg, 1)
                if status:
                    if len(status) != 5:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.2",
                                tr(
                                    'INV (block {block_idx}): Insurance status "{status}" '
                                    "must have 5 digits."
                                ).format(block_idx=block_idx, status=status),
                                "INV",
                                seg_index,
                            )
                        )
                    elif not re.match(r"^\d{5}$", status):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.2",
                                tr(
                                    'INV (block {block_idx}): Insurance status "{status}" '
                                    "must be numeric."
                                ).format(block_idx=block_idx, status=status),
                                "INV",
                                seg_index,
                            )
                        )

                # 1.3.5.3: Record information
                record_info = ContentHelper.get_field(inv_seg, 2)
                if record_info and record_info not in self.VALID_RECORD_INFORMATION:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.5.3",
                            tr(
                                'INV (block {block_idx}): Record information "{record_info}" '
                                "is invalid according to key 8.1.18."
                            ).format(block_idx=block_idx, record_info=record_info),
                            "INV",
                            seg_index,
                        )
                    )

                # 1.3.5.4: Record number — unique within the overall invoice
                record_nr = ContentHelper.get_field(inv_seg, 3)
                if record_nr:
                    if len(record_nr) > 10:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.4",
                                tr(
                                    'INV (block {block_idx}): Record number "{record_no}" '
                                    "exceeds 10 characters."
                                ).format(block_idx=block_idx, record_no=record_nr),
                                "INV",
                                seg_index,
                            )
                        )

                    if current_slga_idx in record_numbers_per_slga:
                        if record_nr in record_numbers_per_slga[current_slga_idx]:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.5.4",
                                    tr(
                                        'INV (block {block_idx}): Record number "{record_no}" '
                                        "is not unique within the overall invoice."
                                    ).format(block_idx=block_idx, record_no=record_nr),
                                    "INV",
                                    seg_index,
                                )
                            )
                        record_numbers_per_slga[current_slga_idx].append(record_nr)

        return errors

    def _find_segment_global_offset(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return idx
        return 0
