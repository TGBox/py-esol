from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class UniqueEheDateServiceRule(RuleInterface):
    """Rule 1.4.1 — Unique service code per date within an INV..BES block.

    Within the same INV..BES section, if multiple EHE items share the same
    Datum Leistungserbringung (field 4), their Abrechnungspositionsnummer
    (field 1 / "third column") must be different.
    """

    def get_level(self) -> int:
        return 4

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        for msg in messages:
            if msg.get("type") != "SLLA":
                continue

            # ContentHelper.extract_inv_blocks(msg)
            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                # Collect (date -> serviceCode[]) mapping for this INV block
                date_service_map: dict[str, list[dict[str, Any]]] = {}

                for seg in block:
                    if seg.get("tag") != "EHE":
                        continue

                    service_code = ContentHelper.get_field(seg, 1)
                    service_date = ContentHelper.get_field(seg, 4)
                    seg_index = self._find_global_index(msg, seg)

                    if not service_date or not service_code:
                        continue

                    if service_date not in date_service_map:
                        date_service_map[service_date] = []

                    date_service_map[service_date].append(
                        {
                            "code": service_code,
                            "seg_index": seg_index,
                        }
                    )

                # Check for duplicate service codes on the same date
                for service_date, entries in date_service_map.items():
                    seen: dict[str, int] = {}
                    for entry in entries:
                        code = entry["code"]
                        if code in seen:
                            errors.append(
                                ValidationError.error(
                                    level=4,
                                    code="1.4.1",
                                    message=(
                                        tr(
                                            'INV block {block_idx}: Billing item number "{code}" '
                                            'appears more than once on date "{date_value}". The '
                                            "same "
                                            "service on the same day must have different item "
                                            "numbers or be merged via the quantity."
                                        ).format(
                                            block_idx=block_idx, code=code, date_value=service_date
                                        )
                                    ),
                                    segment="EHE",
                                    segment_index=entry["seg_index"],
                                )
                            )
                        else:
                            seen[code] = entry["seg_index"]

        return errors

    def _find_global_index(self, msg: dict[str, Any], target_seg: dict[str, Any]) -> int:
        segments = msg.get("segments", [])
        start = msg.get("start", 0)

        for idx, seg in enumerate(segments):
            if seg == target_seg:
                return start + idx
        return start
