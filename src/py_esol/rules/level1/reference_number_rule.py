import re

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface


class ReferenceNumberRule(RuleInterface):
    """
    Rules 1.1.7, 1.1.8, 1.1.10 — Reference number validation.

    1.1.7:  UNZ.Datenaustauschreferenz must equal UNB.Datenaustauschreferenz.
    1.1.8:  UNT.Nachrichtenreferenznummer must equal corresponding UNH.Nachrichtenreferenznummer.
    1.1.10: UNH.Nachrichtenreferenznummer must be sequential (00001, 00002, ...)
            with 5-digit leading zeros.
    """

    def get_level(self) -> int:
        return 1

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []

        errors.extend(self._check_interchange_reference(context))
        errors.extend(self._check_message_reference_numbers(context))
        errors.extend(self._check_sequential_numbering(context))

        return errors

    def _check_interchange_reference(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []

        unb_segment = context.find_first_segment("UNB")
        unz_segment = context.find_last_segment("UNZ")

        if unb_segment is None or unz_segment is None:
            return errors  # StructureRule handles missing UNB/UNZ

        unb_ref = context.get_field_value(unb_segment, 4)
        unz_ref = context.get_field_value(unz_segment, 1)

        if unb_ref is not None and unz_ref is not None and unb_ref != unz_ref:
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.7",
                    tr(
                        "UNZ interchange reference ({unz_ref}) does not match "
                        "UNB interchange reference ({unb_ref})."
                    ).format(unz_ref=unz_ref, unb_ref=unb_ref),
                    "UNZ",
                    context.find_last_segment_index("UNZ"),
                )
            )

        return errors

    def _check_message_reference_numbers(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        for msg in messages:
            msg_segments = msg.get("segments", [])
            if len(msg_segments) < 2:
                continue

            unh_seg = msg_segments[0]
            unt_seg = msg_segments[-1]

            if unh_seg.get("tag") != "UNH" or unt_seg.get("tag") != "UNT":
                continue

            unh_ref_nr = context.get_field_value(unh_seg, 0)
            unt_ref_nr = context.get_field_value(unt_seg, 1)

            if unh_ref_nr is not None and unt_ref_nr is not None and unh_ref_nr != unt_ref_nr:
                errors.append(
                    context.create_validation_error(
                        1,
                        "1.1.8",
                        tr(
                            "UNT message reference number ({unt_ref_nr}) does not match "
                            "UNH message reference number ({unh_ref_nr}) "
                            "(message at position {start})."
                        ).format(unt_ref_nr=unt_ref_nr, unh_ref_nr=unh_ref_nr, start=msg["start"]),
                        "UNT",
                        msg["end"],
                    )
                )

        return errors

    def _check_sequential_numbering(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        unh_segments = context.find_all_segments("UNH")
        expected_number = 1

        for index, seg in unh_segments.items():
            ref_nr = context.get_field_value(seg, 0)

            if not ref_nr:
                errors.append(
                    context.create_validation_error(
                        1,
                        "1.1.10",
                        tr(
                            "UNH segment at position {index}: Message reference number missing."
                        ).format(index=index),
                        "UNH",
                        index,
                    )
                )
                expected_number += 1
                continue

            expected_str = str(expected_number).zfill(5)

            if ref_nr != expected_str:
                if not re.match(r"^\d{5}$", ref_nr):
                    errors.append(
                        context.create_validation_error(
                            1,
                            "1.1.10",
                            tr(
                                "UNH segment at position {index}: Message reference number "
                                '"{ref_nr}" does not have the expected format (5 digits with '
                                "leading zeros). Expected: {expected_str}."
                            ).format(index=index, ref_nr=ref_nr, expected_str=expected_str),
                            "UNH",
                            index,
                        )
                    )
                else:
                    errors.append(
                        context.create_validation_error(
                            1,
                            "1.1.10",
                            tr(
                                "UNH segment at position {index}: Message reference number "
                                '"{ref_nr}" is not sequential. Expected: {expected_str}.'
                            ).format(index=index, ref_nr=ref_nr, expected_str=expected_str),
                            "UNH",
                            index,
                        )
                    )

            expected_number += 1

        return errors
