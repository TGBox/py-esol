from typing import Any, TypedDict

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class _SlgaGroup(TypedDict):
    slga: dict[str, Any]
    slla: list[dict[str, Any]]


class CrossMessageRule(RuleInterface):
    """Rule 1.3.15 — Cross-message consistency validation."""

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        groups = self._group_messages_by_slga(messages)

        for group in groups:
            slga = group.get("slga")
            slla_list = group.get("slla", [])

            if not slga or not slla_list:
                continue

            slga_fkt = self._find_segment_in_message(slga, "FKT")
            slga_rec = self._find_segment_in_message(slga, "REC")

            if not slga_fkt:
                continue

            slga_ik_kt = ContentHelper.get_field(slga_fkt, 3)
            slga_ik_kk = ContentHelper.get_field(slga_fkt, 4)

            slga_collective_nr = ContentHelper.get_field(slga_rec, 0, 0) if slga_rec else None
            slga_single_nr = ContentHelper.get_field(slga_rec, 0, 1) if slga_rec else None
            slga_date = ContentHelper.get_field(slga_rec, 1) if slga_rec else None
            slga_kind = ContentHelper.get_field(slga_rec, 2) if slga_rec else None

            all_record_numbers: dict[str, int] = {}

            for slla in slla_list:
                slla_fkt = self._find_segment_in_message(slla, "FKT")
                slla_rec = self._find_segment_in_message(slla, "REC")

                if slla_fkt:
                    fkt_index = self._find_segment_global_index(slla, "FKT")

                    slla_ik_kt = ContentHelper.get_field(slla_fkt, 3)
                    if slla_ik_kt and slga_ik_kt and slla_ik_kt != slga_ik_kt:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.15.1",
                                tr(
                                    'SLLA.FKT: IK payer "{slla_ik_kt}" does not match '
                                    'SLGA.FKT "{slga_ik_kt}".'
                                ).format(slla_ik_kt=slla_ik_kt, slga_ik_kt=slga_ik_kt),
                                "FKT",
                                fkt_index,
                            )
                        )

                    slla_ik_kk = ContentHelper.get_field(slla_fkt, 4)
                    if slla_ik_kk and slga_ik_kk and slla_ik_kk != slga_ik_kk:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.15.1",
                                tr(
                                    'SLLA.FKT: IK health insurer "{slla_ik_kk}" does not match '
                                    'SLGA.FKT "{slga_ik_kk}".'
                                ).format(slla_ik_kk=slla_ik_kk, slga_ik_kk=slga_ik_kk),
                                "FKT",
                                fkt_index,
                            )
                        )

                if slla_rec and slga_rec:
                    rec_index = self._find_segment_global_index(slla, "REC")
                    slla_collective_nr = ContentHelper.get_field(slla_rec, 0, 0)
                    slla_single_nr = ContentHelper.get_field(slla_rec, 0, 1)
                    slla_date = ContentHelper.get_field(slla_rec, 1)
                    slla_kind = ContentHelper.get_field(slla_rec, 2)

                    if (
                        slla_collective_nr != slga_collective_nr
                        or slla_single_nr != slga_single_nr
                        or slla_date != slga_date
                        or slla_kind != slga_kind
                    ):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.15.2",
                                tr("SLLA.REC does not match SLGA.REC."),
                                "REC",
                                rec_index,
                            )
                        )

                inv_blocks = ContentHelper.extract_inv_blocks(slla)
                for _block_idx, block in enumerate(inv_blocks):
                    record_nr = ContentHelper.get_field(block[0], 3)
                    if record_nr:
                        inv_seg_index = self._find_global_index(slla, block[0])
                        if record_nr in all_record_numbers:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.15.4",
                                    tr(
                                        'INV: Record number "{record_no}" is not unique within '
                                        "the overall invoice (first at position {v2})."
                                    ).format(record_no=record_nr, v2=all_record_numbers[record_nr]),
                                    "INV",
                                    inv_seg_index,
                                )
                            )
                        else:
                            all_record_numbers[record_nr] = inv_seg_index

        return errors

    def _group_messages_by_slga(self, messages: list[dict[str, Any]]) -> list[_SlgaGroup]:
        groups: list[_SlgaGroup] = []
        current_group: _SlgaGroup | None = None

        for msg in messages:
            if msg.get("type") == "SLGA":
                if current_group is not None:
                    groups.append(current_group)
                current_group = {"slga": msg, "slla": []}
            elif msg.get("type") == "SLLA" and current_group is not None:
                current_group["slla"].append(msg)

        if current_group is not None:
            groups.append(current_group)

        return groups

    def _find_segment_in_message(self, msg: dict[str, Any], tag: str) -> dict[str, Any] | None:
        for seg in msg.get("segments", []):
            if seg.get("tag") == tag:
                return seg
        return None

    def _find_segment_global_index(self, msg: dict[str, Any], tag: str) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg.get("tag") == tag:
                return msg["start"] + idx
        return msg["start"]

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]
