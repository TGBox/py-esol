from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class UriContentRule(RuleInterface):
    """Rule 1.3.6 — URI segment content validation (correction procedure)."""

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
                has_uri = False
                uri_seg = None
                uri_seg_index = None

                for seg in block:
                    if seg.get("tag") == "URI":
                        has_uri = True
                        uri_seg = seg
                        uri_seg_index = self._find_global_index(msg, seg)
                        break

                # 1.3.6.1: URI presence based on VK
                if vk == "01" and has_uri:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.6.1",
                            tr(
                                "URI (INV block {block_idx}): URI segment must not be present "
                                "with VK 01 (initial invoice)."
                            ).format(block_idx=block_idx),
                            "URI",
                            uri_seg_index
                            if uri_seg_index is not None
                            else (msg["start"] + block_idx),
                        )
                    )

                if vk in ["02", "03", "04", "10"] and not has_uri:
                    inv_seg_index = self._find_global_index(msg, block[0])
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.6.1",
                            tr(
                                "INV block {block_idx}: URI segment missing. "
                                "With VK {vk} a URI segment must be present."
                            ).format(block_idx=block_idx, vk=vk),
                            "INV",
                            inv_seg_index,
                        )
                    )

                if has_uri and uri_seg is not None:
                    errors.extend(self._validate_uri_content(uri_seg, uri_seg_index, block_idx))

        return errors

    def _validate_uri_content(
        self, seg: dict[str, Any], seg_index: int | None, block_idx: int
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []

        # 1.3.6.2: URI IK
        ik = ContentHelper.get_field(seg, 0)
        if ik and not ContentHelper.is_valid_ik(ik):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.6.2",
                    tr('URI (block {block_idx}): IK "{ik}" is not a valid 9-digit IK.').format(
                        block_idx=block_idx, ik=ik
                    ),
                    "URI",
                    seg_index,
                )
            )

        # 1.3.6.3: URI invoice number format
        collective_nr = ContentHelper.get_field(seg, 1, 0)
        single_nr = ContentHelper.get_field(seg, 1, 1)

        if collective_nr:
            if len(collective_nr) > 14:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.6.3",
                        tr(
                            'URI (block {block_idx}): Collective invoice number "{batch_nr}" '
                            "exceeds 14 characters."
                        ).format(block_idx=block_idx, batch_nr=collective_nr),
                        "URI",
                        seg_index,
                    )
                )
            if not ContentHelper.is_valid_invoice_number_part(collective_nr):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.6.3",
                        tr(
                            'URI (block {block_idx}): Collective invoice number "{batch_nr}" '
                            "has an invalid format."
                        ).format(block_idx=block_idx, batch_nr=collective_nr),
                        "URI",
                        seg_index,
                    )
                )

        if single_nr and len(single_nr) > 6:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.6.3",
                    tr(
                        'URI (block {block_idx}): Single invoice number "{single_nr}" '
                        "exceeds 6 characters."
                    ).format(block_idx=block_idx, single_nr=single_nr),
                    "URI",
                    seg_index,
                )
            )

        # 1.3.6.4: URI invoice date
        invoice_date = ContentHelper.get_field(seg, 2)
        if invoice_date and not ContentHelper.is_valid_date(invoice_date):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.6.4",
                    tr(
                        'URI (block {block_idx}): Invoice date "{date_value}" '
                        "is not a valid date (YYYYMMDD)."
                    ).format(block_idx=block_idx, date_value=invoice_date),
                    "URI",
                    seg_index,
                )
            )

        # 1.3.6.5: URI record number
        record_nr = ContentHelper.get_field(seg, 3)
        if record_nr and len(record_nr) > 10:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.6.5",
                    tr(
                        'URI (block {block_idx}): Record number "{record_no}" exceeds 10 '
                        "characters."
                    ).format(block_idx=block_idx, record_no=record_nr),
                    "URI",
                    seg_index,
                )
            )

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
