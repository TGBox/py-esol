import re
from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class DiaContentRule(RuleInterface):
    """Rule 1.3.10 — DIA segment content validation."""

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
                dia_segments = []
                has_zhe = False

                for seg in block:
                    if seg.get("tag") == "ZHE":
                        has_zhe = True
                    if seg.get("tag") == "DIA":
                        dia_segments.append(seg)

                if has_zhe and not dia_segments:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.10.3",
                            tr(
                                "INV block {block_idx}: At least one DIA segment per ZHE required."
                            ).format(block_idx=block_idx),
                            "DIA",
                            msg["start"],
                        )
                    )

                for dia_seg in dia_segments:
                    seg_index = self._find_global_index(msg, dia_seg)
                    diag_code = ContentHelper.get_field(dia_seg, 0)
                    diag_text = ContentHelper.get_field(dia_seg, 1)

                    if diag_code:
                        if len(diag_code) > 12:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.10.1",
                                    tr(
                                        'DIA (block {block_idx}): Diagnosis code "{diag_code}" '
                                        "exceeds 12 characters."
                                    ).format(block_idx=block_idx, diag_code=diag_code),
                                    "DIA",
                                    seg_index,
                                )
                            )

                        if not re.match(
                            r"^[A-Z]\d{2}(\.\d{1,4})?(\s*[A-Z]+)*$",
                            diag_code,
                            re.IGNORECASE,
                        ):
                            errors.append(
                                ValidationError.warning(
                                    3,
                                    "1.3.10.1",
                                    tr(
                                        'DIA (block {block_idx}): Diagnosis code "{diag_code}" '
                                        "does not match the usual ICD-10 format."
                                    ).format(block_idx=block_idx, diag_code=diag_code),
                                    "DIA",
                                    seg_index,
                                )
                            )

                    if not diag_code and not diag_text:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.10.2",
                                tr(
                                    "DIA (block {block_idx}): Neither diagnosis code nor "
                                    "diagnosis text given. At least one must be filled."
                                ).format(block_idx=block_idx),
                                "DIA",
                                seg_index,
                            )
                        )

                    if diag_text and len(diag_text) > 70:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.10.2",
                                tr(
                                    "DIA (block {block_idx}): Diagnosis text exceeds 70 characters."
                                ).format(block_idx=block_idx),
                                "DIA",
                                seg_index,
                            )
                        )

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
