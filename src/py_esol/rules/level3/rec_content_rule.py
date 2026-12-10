from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class RecContentRule(RuleInterface):
    """Rule 1.3.4 — REC segment content validation."""

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()
        slga_rec_data: dict[str, str | None] | None = None

        for msg in messages:
            for seg_offset, seg in enumerate(msg.get("segments", [])):
                if seg.get("tag") != "REC":
                    continue

                seg_index = msg["start"] + seg_offset

                collective_nr = ContentHelper.get_field(seg, 0, 0)
                single_nr = ContentHelper.get_field(seg, 0, 1)

                # 1.3.4.2: Collective invoice number
                if collective_nr:
                    if len(collective_nr) > 14:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.2",
                                tr(
                                    'REC: Collective invoice number "{batch_nr}" '
                                    "exceeds 14 characters."
                                ).format(batch_nr=collective_nr),
                                "REC",
                                seg_index,
                            )
                        )
                    if not ContentHelper.is_valid_invoice_number_part(collective_nr):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.1",
                                tr(
                                    'REC: Collective invoice number "{batch_nr}" '
                                    "contains invalid characters or formatting."
                                ).format(batch_nr=collective_nr),
                                "REC",
                                seg_index,
                            )
                        )

                # 1.3.4.3: Single invoice number
                if single_nr:
                    if len(single_nr) > 6:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.3",
                                tr(
                                    'REC: Single invoice number "{single_nr}" exceeds 6 characters.'
                                ).format(single_nr=single_nr),
                                "REC",
                                seg_index,
                            )
                        )
                    if single_nr != "0" and not ContentHelper.is_valid_invoice_number_part(
                        single_nr
                    ):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.1",
                                tr(
                                    'REC: Single invoice number "{single_nr}" '
                                    "contains invalid characters or formatting."
                                ).format(single_nr=single_nr),
                                "REC",
                                seg_index,
                            )
                        )

                # 1.3.4.4: Invoice date
                invoice_date = ContentHelper.get_field(seg, 1)
                if invoice_date:
                    if not ContentHelper.is_valid_date(invoice_date):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.4",
                                tr(
                                    'REC: Invoice date "{date_value}" is not a valid date '
                                    "(YYYYMMDD)."
                                ).format(date_value=invoice_date),
                                "REC",
                                seg_index,
                            )
                        )
                    elif ContentHelper.is_date_in_future(invoice_date):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.4",
                                tr('REC: Invoice date "{date_value}" is in the future.').format(
                                    date_value=invoice_date
                                ),
                                "REC",
                                seg_index,
                            )
                        )

                # 1.3.4.5: Invoice type — 1, 2, or 3
                invoice_type = ContentHelper.get_field(seg, 2)
                if invoice_type and invoice_type not in ["1", "2", "3"]:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.4.5",
                            tr('REC: Invoice type "{art}" is invalid. Permitted: 1, 2, 3.').format(
                                art=invoice_type
                            ),
                            "REC",
                            seg_index,
                        )
                    )

                if msg.get("type") == "SLGA":
                    slga_rec_data = {
                        "sammelNr": collective_nr,
                        "einzelNr": single_nr,
                        "datum": invoice_date,
                        "art": invoice_type,
                    }

                # 1.3.4.6: SLLA.REC must match SLGA.REC
                if (
                    msg.get("type") == "SLLA"
                    and slga_rec_data is not None
                    and (
                        collective_nr != slga_rec_data["sammelNr"]
                        or single_nr != slga_rec_data["einzelNr"]
                        or invoice_date != slga_rec_data["datum"]
                        or invoice_type != slga_rec_data["art"]
                    )
                ):
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.4.6",
                            tr(
                                "SLLA.REC: Invoice data does not match SLGA.REC "
                                '(collective no.: "{batch_nr}" vs "{batchNr}", '
                                'single no.: "{single_nr}" vs "{singleNr}", '
                                'date: "{date_value}" vs "{date_value2}", '
                                'type: "{art}" vs "{art2}").'
                            ).format(
                                batch_nr=collective_nr,
                                batchNr=slga_rec_data["sammelNr"],
                                single_nr=single_nr,
                                singleNr=slga_rec_data["einzelNr"],
                                date_value=invoice_date,
                                date_value2=slga_rec_data["datum"],
                                art=invoice_type,
                                art2=slga_rec_data["art"],
                            ),
                            "REC",
                            seg_index,
                        )
                    )

                break  # Only one REC per message

        return errors
