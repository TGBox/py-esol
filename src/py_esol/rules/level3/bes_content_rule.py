from typing import Any, Dict, List

from py_esol.core.error import ValidationError
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr

class BesContentRule(RuleInterface):
    """Rule 1.3.11 — BES segment content validation (Betrags-Summen)."""

    def get_stufe(self) -> int:
        return 3

    def validate(self, context: Any) -> List[Any]:
        errors = []
        messages = context.get_messages()
        vk = ContentHelper.get_file_vk(context.get_parsed_segments())

        for msg in messages:
            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                bes_seg = None
                bes_seg_index = None
                detail_segments = []
                mws_segments = []

                detail_tags = {"EHE", "EHI", "EHK", "EHH", "EKT", "EHB", "ENF", "ESP", "EGV", "EHP", "AHK", "EMP"}

                for seg in block:
                    tag = seg.get("tag")
                    if tag == "BES":
                        bes_seg = seg
                        bes_seg_index = self._find_global_index(msg, seg)
                    elif tag in detail_tags:
                        detail_segments.append(seg)
                    elif tag == "MWS":
                        mws_segments.append(seg)

                if vk == "03":
                    if bes_seg is not None:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.11.1",
                                tr("BES (Block {block_idx}): BES-Segment darf bei VK 03 (Zuzahlungsforderung) nicht vorhanden sein.").format(block_idx=block_idx),
                                "BES",
                                bes_seg_index,
                            )
                        )
                    continue

                if vk in ["01", "02", "04", "10"] and bes_seg is None:
                    inv_seg_index = self._find_global_index(msg, block[0])
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.11.1",
                            tr("INV-Block {block_idx}: BES-Segment fehlt. Bei VK {vk} muss ein BES-Segment vorhanden sein.").format(block_idx=block_idx, vk=vk),
                            "INV",
                            inv_seg_index,
                        )
                    )
                    continue

                if bes_seg is None:
                    continue

                # 1.3.11.2 Brutto Calculation
                calculated_brutto = 0.0
                calculated_proz_zuz = 0.0

                for seg in detail_segments:
                    tag = seg.get("tag")
                    if tag == "EHI":
                        anz_idx, betrag_idx, zuz_idx = 2, 4, None
                    elif tag == "ENF":
                        anz_idx, betrag_idx, zuz_idx = 3, 4, 6
                    elif tag == "EHE":
                        anz_idx, betrag_idx, zuz_idx = 2, 3, 5
                    else:
                        anz_idx, betrag_idx, zuz_idx = 2, 3, None

                    anzahl = (
                        ContentHelper.parse_decimal(
                            ContentHelper.get_field(seg, anz_idx)
                        )
                        or 0.0
                    )
                    einzelbetrag = (
                        ContentHelper.parse_decimal(
                            ContentHelper.get_field(seg, betrag_idx)
                        )
                        or 0.0
                    )
                    calculated_brutto += einzelbetrag * anzahl

                    if zuz_idx is not None:
                        betrag_zuz = ContentHelper.parse_decimal(
                            ContentHelper.get_field(seg, zuz_idx)
                        )
                        if betrag_zuz is not None:
                            calculated_proz_zuz += betrag_zuz * anzahl

                total_mws = 0.0
                for mws in mws_segments:
                    mws_betrag = (
                        ContentHelper.parse_decimal(
                            ContentHelper.get_field(mws, 1)
                        )
                        or 0.0
                    )
                    total_mws += mws_betrag

                calculated_brutto += total_mws
                calculated_brutto = ContentHelper.round_commercial(
                    calculated_brutto
                )

                bes_brutto = (
                    ContentHelper.parse_decimal(
                        ContentHelper.get_field(bes_seg, 0)
                    )
                    or 0.0
                )
                bes_brutto = ContentHelper.round_commercial(bes_brutto)

                if abs(bes_brutto - calculated_brutto) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.11.2",
                            tr(
                                "BES (Block {block_idx}): Gesamtbetrag Brutto {v2} stimmt nicht mit "
                                "berechnetem Wert {v3} überein (Differenz: {v4})."
                            ).format(block_idx=block_idx, v2=ContentHelper.format_decimal(bes_brutto), v3=ContentHelper.format_decimal(calculated_brutto), v4=ContentHelper.format_decimal(abs(bes_brutto - calculated_brutto))),
                            "BES",
                            bes_seg_index,
                        )
                    )

                # 1.3.11.4 Proz Zuzahlung
                calculated_proz_zuz = ContentHelper.round_commercial(
                    calculated_proz_zuz
                )

                bes_proz_zuz = ContentHelper.parse_decimal(
                    ContentHelper.get_field(bes_seg, 2)
                )
                if bes_proz_zuz is not None:
                    bes_proz_zuz = ContentHelper.round_commercial(bes_proz_zuz)
                    if abs(bes_proz_zuz - calculated_proz_zuz) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.11.4",
                                tr(
                                    "BES (Block {block_idx}): Gesamtbetrag prozentuale Zuzahlung {v2} stimmt "
                                    "nicht mit berechnetem Wert {v3} überein."
                                ).format(block_idx=block_idx, v2=ContentHelper.format_decimal(bes_proz_zuz), v3=ContentHelper.format_decimal(calculated_proz_zuz)),
                                "BES",
                                bes_seg_index,
                            )
                        )

                # 1.3.11.3 Gesamtbetrag Zuzahlung
                bes_ges_zuz = ContentHelper.parse_decimal(
                    ContentHelper.get_field(bes_seg, 1)
                )
                bes_pausch_zuz = ContentHelper.parse_decimal(
                    ContentHelper.get_field(bes_seg, 3)
                )

                if bes_ges_zuz is not None:
                    calc_proz_zuz = bes_proz_zuz or 0.0
                    calc_pausch_zuz = bes_pausch_zuz or 0.0
                    calculated_ges_zuz = ContentHelper.round_commercial(
                        calc_proz_zuz + calc_pausch_zuz
                    )
                    bes_ges_zuz = ContentHelper.round_commercial(bes_ges_zuz)

                    if abs(bes_ges_zuz - calculated_ges_zuz) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.11.3",
                                tr(
                                    "BES (Block {block_idx}): Gesamtbetrag Zuzahlung {v2} ≠ prozentuale "
                                    "Zuzahlung {v3} + pauschale Zuzahlung {v4} = {v5}."
                                ).format(block_idx=block_idx, v2=ContentHelper.format_decimal(bes_ges_zuz), v3=ContentHelper.format_decimal(calc_proz_zuz), v4=ContentHelper.format_decimal(calc_pausch_zuz), v5=ContentHelper.format_decimal(calculated_ges_zuz)),
                                "BES",
                                bes_seg_index,
                            )
                        )

                # 1.3.11.5 Pauschale Zuzahlung Max Limit
                if bes_pausch_zuz is not None and bes_pausch_zuz > 0:
                    max_pausch = bes_brutto - (bes_proz_zuz or 0.0)
                    expected_pausch = min(10.00, max_pausch)
                    expected_pausch = ContentHelper.round_commercial(
                        max(0.0, expected_pausch)
                    )

                    if abs(bes_pausch_zuz - expected_pausch) > 0.005:
                        errors.append(
                            ValidationError.warning(
                                3,
                                "1.3.11.5",
                                tr(
                                    "BES (Block {block_idx}): Pauschaler Zuzahlungsbetrag {v2} — erwartet: "
                                    "{v3} (10,00 EUR, max Brutto - proz. Zuzahlung)."
                                ).format(block_idx=block_idx, v2=ContentHelper.format_decimal(bes_pausch_zuz), v3=ContentHelper.format_decimal(expected_pausch)),
                                "BES",
                                bes_seg_index,
                            )
                        )

        return errors

    def _find_global_index(
        self, msg: Dict[str, Any], target_seg: Dict[str, Any]
    ) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]