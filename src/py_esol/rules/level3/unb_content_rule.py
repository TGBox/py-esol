import re

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class UnbContentRule(RuleInterface):
    """Rule 1.3.1 — UNB segment content validation."""

    VALID_LEISTUNGSBEREICHE = [
        "A",
        "B",
        "C",
        "D",
        "E",
        "F",
        "G",
        "H",
        "I",
        "J",
        "K",
        "L",
        "M",
        "N",
        "O",
        "P",
        "Q",
        "R",
        "S",
    ]

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        unb = context.find_first_segment("UNB")

        if unb is None:
            return errors

        seg_index = context.find_first_segment_index("UNB") or 0

        # 1.3.1.1: Syntax identifier must be UNOC:3
        syntax_id = ContentHelper.get_field(unb, 0, 0)
        syntax_ver = ContentHelper.get_field(unb, 0, 1)
        if syntax_id != "UNOC" or syntax_ver != "3":
            actual = ContentHelper.get_field(unb, 0)
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.1.1",
                    tr('UNB: Syntax identifier must be "UNOC:3", found: "{actual}".').format(
                        actual=actual
                    ),
                    "UNB",
                    seg_index,
                )
            )

        # 1.3.1.2: Sender IK
        sender_ik = ContentHelper.get_field(unb, 1)
        if sender_ik:
            if not ContentHelper.is_valid_ik(sender_ik):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.1.2",
                        tr('UNB: Sender IK "{absender_ik}" is not a valid 9-digit IK.').format(
                            absender_ik=sender_ik
                        ),
                        "UNB",
                        seg_index,
                    )
                )
            elif not ContentHelper.is_valid_ik_check_digit(sender_ik):
                errors.append(
                    ValidationError.warning(
                        3,
                        "1.3.1.2",
                        tr('UNB: Sender IK "{absender_ik}" has an invalid check digit.').format(
                            absender_ik=sender_ik
                        ),
                        "UNB",
                        seg_index,
                    )
                )

            self._check_sender_match(context, sender_ik, seg_index, errors)

        # 1.3.1.3: Recipient IK
        recipient_ik = ContentHelper.get_field(unb, 2)
        if recipient_ik:
            if not ContentHelper.is_valid_ik(recipient_ik):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.1.3",
                        tr('UNB: Recipient IK "{empfaenger_ik}" is not a valid 9-digit IK.').format(
                            empfaenger_ik=recipient_ik
                        ),
                        "UNB",
                        seg_index,
                    )
                )
            elif not ContentHelper.is_valid_ik_check_digit(recipient_ik):
                errors.append(
                    ValidationError.warning(
                        3,
                        "1.3.1.3",
                        tr(
                            'UNB: Recipient IK "{empfaenger_ik}" has an invalid check digit.'
                        ).format(empfaenger_ik=recipient_ik),
                        "UNB",
                        seg_index,
                    )
                )

        # 1.3.1.4: Date/Time
        creation_date = ContentHelper.get_field(unb, 3, 0)
        creation_time = ContentHelper.get_field(unb, 3, 1)

        if creation_date and not ContentHelper.is_valid_date(creation_date):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.1.4",
                    tr('UNB: Creation date "{datum}" is not a valid date (YYYYMMDD).').format(
                        datum=creation_date
                    ),
                    "UNB",
                    seg_index,
                )
            )

        if creation_time and not ContentHelper.is_valid_time(creation_time):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.1.4",
                    tr('UNB: Creation time "{uhrzeit}" is not a valid time (HHMM).').format(
                        uhrzeit=creation_time
                    ),
                    "UNB",
                    seg_index,
                )
            )

        # 1.3.1.5: Interchange reference — 5 digits, 00001–99999
        ref = ContentHelper.get_field(unb, 4)
        if ref:
            if not re.match(r"^\d{5}$", ref):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.1.5",
                        tr(
                            'UNB: Interchange reference "{ref}" must be 5 numeric digits '
                            "(00001-99999)."
                        ).format(ref=ref),
                        "UNB",
                        seg_index,
                    )
                )
            elif ref == "00000":
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.1.5",
                        tr('UNB: Interchange reference must not be "00000" (range: 00001-99999).'),
                        "UNB",
                        seg_index,
                    )
                )

        # 1.3.1.6: Service area
        service_area = ContentHelper.get_field(unb, 5)
        if service_area and service_area not in self.VALID_LEISTUNGSBEREICHE:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.1.6",
                    tr(
                        'UNB: Service area "{lb}" is not a valid collective group key (A-S).'
                    ).format(lb=service_area),
                    "UNB",
                    seg_index,
                )
            )

        # 1.3.1.7: Application reference
        app_ref = ContentHelper.get_field(unb, 6)
        if app_ref and len(app_ref) < 11:
            errors.append(
                ValidationError.warning(
                    3,
                    "1.3.1.7",
                    tr(
                        'UNB: Application reference "{anw_ref}" should be 11 characters long '
                        "(logical file name)."
                    ).format(anw_ref=app_ref),
                    "UNB",
                    seg_index,
                )
            )

        # 1.3.1.8: Test indicator — 0, 1, or 2
        test_ind = ContentHelper.get_field(unb, 7)
        if test_ind and test_ind not in ["0", "1", "2"]:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.1.8",
                    tr(
                        'UNB: Test indicator "{test_ind}" is invalid. '
                        "Permitted: 0 (test), 1 (trial), 2 (live data)."
                    ).format(test_ind=test_ind),
                    "UNB",
                    seg_index,
                )
            )

        return errors

    def _check_sender_match(
        self,
        context: ValidationContext,
        unb_sender: str,
        seg_index: int,
        errors: list[ValidationError],
    ) -> None:
        messages = context.get_messages()
        for msg in messages:
            if msg.get("type") != "SLGA":
                continue
            for seg in msg.get("segments", []):
                if seg.get("tag") == "FKT":
                    fkt_sender = ContentHelper.get_field(seg, 5)
                    if fkt_sender and fkt_sender != unb_sender:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.1.2",
                                tr(
                                    'UNB: Sender IK "{unb_absender}" does not match '
                                    'SLGA.FKT.IK sender "{fkt_absender}".'
                                ).format(unb_absender=unb_sender, fkt_absender=fkt_sender),
                                "UNB",
                                seg_index,
                            )
                        )
                    break
            break
