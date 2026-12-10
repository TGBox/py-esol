from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class GesContentRule(RuleInterface):
    """Rule 1.3.13 — GES segment content validation (SLGA invoice totals)."""

    # Total status key, Annex 3 section 8.1.6
    VALID_SUMMARY_STATUS = {"00", "11", "31", "51", "99"}

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()
        vk = ContentHelper.get_file_vk(context.get_parsed_segments())

        for msg_idx, msg in enumerate(messages):
            if msg.get("type") != "SLGA":
                continue

            ges_segments = []
            for seg_offset, seg in enumerate(msg.get("segments", [])):
                if seg.get("tag") == "GES":
                    ges_segments.append({"seg": seg, "index": msg["start"] + seg_offset})

            if not ges_segments:
                continue

            if len(ges_segments) < 2:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.2",
                        tr(
                            "SLGA: At least 2 GES segments required (status 00 + at least one "
                            "insurance status), found: {n_ges_segments}."
                        ).format(n_ges_segments=len(ges_segments)),
                        "GES",
                        ges_segments[0]["index"],
                    )
                )

            if len(ges_segments) > 9:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.2",
                        tr("SLGA: At most 9 GES segments allowed, found: {n_ges_segments}.").format(
                            n_ges_segments=len(ges_segments)
                        ),
                        "GES",
                        ges_segments[0]["index"],
                    )
                )

            for ges_item in ges_segments:
                status = (ContentHelper.get_field(ges_item["seg"], 0) or "").strip()
                if status and status not in self.VALID_SUMMARY_STATUS:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.8",
                            tr(
                                'GES: Total status "{status}" is not a key value according to '
                                "Annex 3 section 8.1.6. Permitted: {listing}."
                            ).format(
                                status=status, listing=", ".join(sorted(self.VALID_SUMMARY_STATUS))
                            ),
                            "GES",
                            ges_item["index"],
                        )
                    )

            first_status = ContentHelper.get_field(ges_segments[0]["seg"], 0)
            if first_status != "00":
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.1",
                        tr(
                            'SLGA: First GES segment must have total status "00", '
                            'found: "{first_status}".'
                        ).format(first_status=first_status),
                        "GES",
                        ges_segments[0]["index"],
                    )
                )

            ges_data = []
            for ges_item in ges_segments:
                ges_seg = ges_item["seg"]
                ges_data.append(
                    {
                        "status": ContentHelper.get_field(ges_seg, 0),
                        "rechnungsbetrag": ContentHelper.parse_decimal(
                            ContentHelper.get_field(ges_seg, 1)
                        )
                        or 0.0,
                        "brutto": ContentHelper.parse_decimal(ContentHelper.get_field(ges_seg, 2))
                        or 0.0,
                        "zuzahlung": ContentHelper.parse_decimal(
                            ContentHelper.get_field(ges_seg, 3)
                        ),
                        "index": ges_item["index"],
                    }
                )

            for ges in ges_data:
                seg_index = ges["index"]

                if vk == "03":
                    # Rule 1.3.13.5: With VK 03, the gross total must be 0.00;
                    # otherwise insurers reject the entire submission (error code 30209).
                    if abs(ges["brutto"]) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.13.5",
                                tr(
                                    "GES (status {status}): Gross total must be 0.00 with FKT "
                                    "processing code 03 (is {v2}; insurer error code 30209)."
                                ).format(
                                    status=ges["status"],
                                    v2=ContentHelper.format_decimal(ges["brutto"]),
                                ),
                                "GES",
                                seg_index,
                            )
                        )
                    if ges["zuzahlung"] is not None:
                        expected_invoice = ContentHelper.round_commercial(ges["zuzahlung"])
                        actual_invoice = ContentHelper.round_commercial(ges["rechnungsbetrag"])
                        if abs(actual_invoice - expected_invoice) > 0.005:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.13.4",
                                    tr(
                                        "GES (status {status}): With VK 03 the total invoice "
                                        "amount must equal the total co-payment. "
                                        "Invoice amount: {v2}, co-payment: {v3}."
                                    ).format(
                                        status=ges["status"],
                                        v2=ContentHelper.format_decimal(actual_invoice),
                                        v3=ContentHelper.format_decimal(expected_invoice),
                                    ),
                                    "GES",
                                    seg_index,
                                )
                            )
                else:
                    copay = ges["zuzahlung"] or 0.0
                    expected_invoice = ContentHelper.round_commercial(ges["brutto"] - copay)
                    actual_invoice = ContentHelper.round_commercial(ges["rechnungsbetrag"])

                    if abs(actual_invoice - expected_invoice) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.13.3",
                                tr(
                                    "GES (status {status}): Total invoice amount {v2} "
                                    "≠ gross {v3} - co-payment {v4} = {v5}."
                                ).format(
                                    status=ges["status"],
                                    v2=ContentHelper.format_decimal(actual_invoice),
                                    v3=ContentHelper.format_decimal(ges["brutto"]),
                                    v4=ContentHelper.format_decimal(copay),
                                    v5=ContentHelper.format_decimal(expected_invoice),
                                ),
                                "GES",
                                seg_index,
                            )
                        )

            if len(ges_data) >= 2 and ges_data[0]["status"] == "00":
                sum_invoice = sum(g["rechnungsbetrag"] for g in ges_data[1:])
                sum_gross = sum(g["brutto"] for g in ges_data[1:])
                sum_copay = sum(g["zuzahlung"] or 0.0 for g in ges_data[1:])

                sum_invoice = ContentHelper.round_commercial(sum_invoice)
                sum_gross = ContentHelper.round_commercial(sum_gross)
                sum_copay = ContentHelper.round_commercial(sum_copay)

                ges00 = ges_data[0]

                if abs(ges00["rechnungsbetrag"] - sum_invoice) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.1",
                            tr(
                                "GES(00): Total invoice amount {v2} ≠ sum of the status lines {v3}."
                            ).format(
                                v2=ContentHelper.format_decimal(ges00["rechnungsbetrag"]),
                                v3=ContentHelper.format_decimal(sum_invoice),
                            ),
                            "GES",
                            ges00["index"],
                        )
                    )

                if abs(ges00["brutto"] - sum_gross) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.1",
                            tr("GES(00): Gross total {v2} ≠ sum of the status lines {v3}.").format(
                                v2=ContentHelper.format_decimal(ges00["brutto"]),
                                v3=ContentHelper.format_decimal(sum_gross),
                            ),
                            "GES",
                            ges00["index"],
                        )
                    )

                if ges00["zuzahlung"] is not None and abs(ges00["zuzahlung"] - sum_copay) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.1",
                            tr(
                                "GES(00): Total co-payment {v2} ≠ sum of the status lines {v3}."
                            ).format(
                                v2=ContentHelper.format_decimal(ges00["zuzahlung"]),
                                v3=ContentHelper.format_decimal(sum_copay),
                            ),
                            "GES",
                            ges00["index"],
                        )
                    )

            self._cross_check_with_slla(msg, msg_idx, ges_data, messages, vk, errors)

        return errors

    def _cross_check_with_slla(
        self,
        slga_msg: dict[str, Any],
        slga_msg_idx: int,
        ges_data: list[dict[str, Any]],
        messages: list[dict[str, Any]],
        vk: str | None,
        errors: list[ValidationError],
    ) -> None:
        slla_messages = []
        found_slga = False

        for idx, msg in enumerate(messages):
            if idx == slga_msg_idx:
                found_slga = True
                continue
            if found_slga:
                if msg.get("type") == "SLGA":
                    break
                if msg.get("type") == "SLLA":
                    slla_messages.append(msg)

        if not slla_messages:
            return

        gross_by_status: dict[str, float] = {}
        copay_by_status: dict[str, float] = {}
        total_gross = 0.0
        total_copay = 0.0

        for slla_msg in slla_messages:
            inv_blocks = ContentHelper.extract_inv_blocks(slla_msg)

            for block in inv_blocks:
                # Total status per Annex 3, 8.1.6: only the first digit of the
                # insured status counts (e.g., "10", "30", "50" are not valid
                # total status keys).
                insured_status = ContentHelper.get_field(block[0], 1)
                status_key = ContentHelper.summary_status(insured_status)

                for seg in block:
                    if seg.get("tag") == "BES":
                        gross = ContentHelper.parse_decimal(ContentHelper.get_field(seg, 0)) or 0.0
                        copay = ContentHelper.parse_decimal(ContentHelper.get_field(seg, 1)) or 0.0

                        gross_by_status[status_key] = gross_by_status.get(status_key, 0.0) + gross
                        copay_by_status[status_key] = copay_by_status.get(status_key, 0.0) + copay
                        total_gross += gross
                        total_copay += copay

                    if seg.get("tag") == "GZF" and vk == "03":
                        gzf_total = (
                            ContentHelper.parse_decimal(ContentHelper.get_field(seg, 0)) or 0.0
                        )
                        copay_by_status[status_key] = (
                            copay_by_status.get(status_key, 0.0) + gzf_total
                        )
                        total_copay += gzf_total

        if ges_data and ges_data[0]["status"] == "00":
            ges00 = ges_data[0]

            # Under VK 03, records carry GZF instead of BES, so there are no
            # record gross totals to cross-check against the overall gross total.
            if vk != "03":
                rounded_total_gross = ContentHelper.round_commercial(total_gross)
                if abs(ges00["brutto"] - rounded_total_gross) > 0.01:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.6",
                            tr(
                                "GES(00): Gross total {v2} does not match the sum of all "
                                "SLLA.BES gross amounts {v3}."
                            ).format(
                                v2=ContentHelper.format_decimal(ges00["brutto"]),
                                v3=ContentHelper.format_decimal(rounded_total_gross),
                            ),
                            "GES",
                            ges00["index"],
                        )
                    )

            if ges00["zuzahlung"] is not None and total_copay > 0:
                rounded_total_copay = ContentHelper.round_commercial(total_copay)
                if abs(ges00["zuzahlung"] - rounded_total_copay) > 0.01:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.6",
                            tr(
                                "GES(00): Total co-payment {v2} does not match the sum of all "
                                "SLLA co-payments {v3}."
                            ).format(
                                v2=ContentHelper.format_decimal(ges00["zuzahlung"]),
                                v3=ContentHelper.format_decimal(rounded_total_copay),
                            ),
                            "GES",
                            ges00["index"],
                        )
                    )

        self._check_by_status(ges_data, gross_by_status, vk, errors)

    def _check_by_status(
        self,
        ges_data: list[dict[str, Any]],
        gross_by_status: dict[str, float],
        vk: str | None,
        errors: list[ValidationError],
    ) -> None:
        """Rule 1.3.13.7 — validate each GES status line against its records.

        Per TA1 section 5.5.2 (GES segment), the amount total for each insured
        status in SLGA must match the sum of the SLLA billing cases with that
        status (mapped via Annex 3, 8.1.6).

        Skipped for processing code 03 because records carry GZF instead of BES
        and thus have no record gross totals to compare against.
        """
        if vk == "03":
            return

        for ges in ges_data:
            status = ges["status"]
            if status == "00":
                continue
            expected = ContentHelper.round_commercial(gross_by_status.get(status, 0.0))
            actual = ContentHelper.round_commercial(ges["brutto"])
            if abs(actual - expected) > 0.01:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.7",
                        tr(
                            "GES (status {status}): Gross total {v2} does not match the sum of "
                            "the billing cases of this insurance status {v3}."
                        ).format(
                            status=status,
                            v2=ContentHelper.format_decimal(actual),
                            v3=ContentHelper.format_decimal(expected),
                        ),
                        "GES",
                        ges["index"],
                    )
                )

        # Status present in records without a corresponding GES line
        present_statuses = {g["status"] for g in ges_data}
        for status, amount in sorted(gross_by_status.items()):
            if status not in present_statuses and ContentHelper.round_commercial(amount) != 0.0:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.7",
                        tr(
                            "GES: A status line for total status {status} is missing although "
                            "billing cases of this insurance status amounting to {v2} exist."
                        ).format(status=status, v2=ContentHelper.format_decimal(amount)),
                        "GES",
                        ges_data[0]["index"] if ges_data else None,
                    )
                )
