import re
from typing import Any, Dict, List

from py_esol.core.error import ValidationError
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr


class InvContentRule(RuleInterface):
    """Rule 1.3.5 — INV segment content validation."""

    # Schlüssel Beleginformation, Anlage 3 Abschnitt 8.1.18:
    #   0 = keine Belegübermittlung zum Fall
    #   1 = Belege zum Fall per Post übermittelt
    #   2 = Belege zum Fall elektronisch (z. B. Image) übermittelt
    # Vorher stand hier 0 bis 9 — die Werte 3 bis 9 kennt der Schlüssel nicht.
    VALID_BELEGINFORMATION = ["0", "1", "2"]

    def get_stufe(self) -> int:
        return 3

    def validate(self, context: Any) -> List[Any]:
        errors = []
        messages = context.get_messages()

        belegnummern_per_slga = {}
        current_slga_idx = 0

        for msg_idx, msg in enumerate(messages):
            if msg.get("type") == "SLGA":
                current_slga_idx = msg_idx
                belegnummern_per_slga[current_slga_idx] = []

            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                inv_seg = block[0]
                seg_index = msg["start"] + self._find_segment_global_offset(
                    msg, inv_seg
                )

                # 1.3.5.1: Versichertennummer
                vers_nr = ContentHelper.get_field(inv_seg, 0)
                if vers_nr:
                    if len(vers_nr) > 12:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.1",
                                tr("INV (block {block_idx}): Insurance number \"{vers_nr}\" exceeds 12 characters.").format(block_idx=block_idx, vers_nr=vers_nr),
                                "INV",
                                seg_index,
                            )
                        )

                    if not re.match(r"^[A-Za-z]\d+$", vers_nr):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.1",
                                tr("INV (block {block_idx}): Insurance number \"{vers_nr}\" has an invalid format (letter + digits expected).").format(block_idx=block_idx, vers_nr=vers_nr),
                                "INV",
                                seg_index,
                            )
                        )

                # 1.3.5.2: Versichertenstatus
                status = ContentHelper.get_field(inv_seg, 1)
                if status:
                    if len(status) != 5:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.2",
                                tr("INV (block {block_idx}): Insurance status \"{status}\" must have 5 digits.").format(block_idx=block_idx, status=status),
                                "INV",
                                seg_index,
                            )
                        )
                    elif not re.match(r"^\d{5}$", status):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.2",
                                tr("INV (block {block_idx}): Insurance status \"{status}\" must be numeric.").format(block_idx=block_idx, status=status),
                                "INV",
                                seg_index,
                            )
                        )

                # 1.3.5.3: Beleginformation
                beleg_info = ContentHelper.get_field(inv_seg, 2)
                if beleg_info:
                    if beleg_info not in self.VALID_BELEGINFORMATION:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.3",
                                tr("INV (block {block_idx}): Record information \"{beleg_info}\" is invalid according to key 8.1.18.").format(block_idx=block_idx, beleg_info=beleg_info),
                                "INV",
                                seg_index,
                            )
                        )

                # 1.3.5.4: Belegnummer — unique within Gesamtrechnung
                beleg_nr = ContentHelper.get_field(inv_seg, 3)
                if beleg_nr:
                    if len(beleg_nr) > 10:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.5.4",
                                tr("INV (block {block_idx}): Record number \"{beleg_nr}\" exceeds 10 characters.").format(block_idx=block_idx, beleg_nr=beleg_nr),
                                "INV",
                                seg_index,
                            )
                        )

                    if current_slga_idx in belegnummern_per_slga:
                        if (
                            beleg_nr
                            in belegnummern_per_slga[current_slga_idx]
                        ):
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.5.4",
                                    tr("INV (block {block_idx}): Record number \"{beleg_nr}\" is not unique within the overall invoice.").format(block_idx=block_idx, beleg_nr=beleg_nr),
                                    "INV",
                                    seg_index,
                                )
                            )
                        belegnummern_per_slga[current_slga_idx].append(beleg_nr)

        return errors

    def _find_segment_global_offset(
        self, msg: Dict[str, Any], target_seg: Dict[str, Any]
    ) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return idx
        return 0