import re

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class UntContentRule(RuleInterface):
    """Message trailer segment (UNT) content validation.

    - 0074: Number of units — 6-digit numeric, exact segment count (incl. UNH and UNT)
    - 0062: Message reference number — max 14 chars, must match UNH
    """

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        for msg in messages:
            unh_ref_number: str | None = None

            # Extract message reference number from UNH
            for seg in msg.get("segments", []):
                if seg.get("tag") == "UNH":
                    unh_ref_number = ContentHelper.get_field(seg, 0)
                    break

            # Validate UNT segment
            for seg_offset, seg in enumerate(msg.get("segments", [])):
                if seg.get("tag") != "UNT":
                    continue

                seg_index = msg.get("start", 0) + seg_offset

                # Field 0074: Number of units
                unit_count = ContentHelper.get_field(seg, 0)
                if unit_count is None or unit_count == "":
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.UNT.1",
                            tr("UNT: Field 'number of units' (0074) is mandatory."),
                            "UNT",
                            seg_index,
                        )
                    )
                else:
                    # Check 6 numeric digits with leading zeros
                    if not re.match(r"^\d{6}$", str(unit_count)):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.UNT.1",
                                tr(
                                    "UNT: 'Number of units' (\"{anzahl_einheiten}\") must be "
                                    "exactly 6 numeric digits (with leading zeros)."
                                ).format(anzahl_einheiten=unit_count),
                                "UNT",
                                seg_index,
                            )
                        )

                    # Compare against actual segment count in message
                    actual_segment_count = len(msg.get("segments", []))
                    try:
                        parsed_count = int(unit_count)
                        if parsed_count != actual_segment_count:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.UNT.1",
                                    tr(
                                        "UNT: Stated number of units ({anzahl_einheiten}) does not "
                                        "match the actual segment count ({actual_segment_count})."
                                    ).format(
                                        anzahl_einheiten=unit_count,
                                        actual_segment_count=actual_segment_count,
                                    ),
                                    "UNT",
                                    seg_index,
                                )
                            )
                    except ValueError:
                        # Fallback if int conversion fails (already caught by regex)
                        pass

                # Field 0062: Message reference number
                unt_ref_number = ContentHelper.get_field(seg, 1)
                if unt_ref_number is None or unt_ref_number == "":
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.UNT.2",
                            tr("UNT: Field 'message reference number' (0062) is mandatory."),
                            "UNT",
                            seg_index,
                        )
                    )
                else:
                    if len(unt_ref_number) > 14:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.UNT.2",
                                tr(
                                    'UNT: Message reference number "{unt_ref_number}" '
                                    "exceeds 14 characters."
                                ).format(unt_ref_number=unt_ref_number),
                                "UNT",
                                seg_index,
                            )
                        )

                    # Compare against UNH
                    if unh_ref_number is not None and unt_ref_number != unh_ref_number:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.UNT.2",
                                tr(
                                    'UNT: Message reference number ("{unt_ref_number}") does not '
                                    'match the one from the UNH segment ("{unh_ref_number}").'
                                ).format(
                                    unt_ref_number=unt_ref_number, unh_ref_number=unh_ref_number
                                ),
                                "UNT",
                                seg_index,
                            )
                        )

                break  # Max 1 UNT per message

        return errors
