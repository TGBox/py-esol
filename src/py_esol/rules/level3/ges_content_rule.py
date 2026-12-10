from typing import Any, Dict, List, Optional

from py_esol.core.error import ValidationError
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr


class GesContentRule(RuleInterface):
    """Rule 1.3.13 — GES segment content validation (SLGA Rechnungssummen)."""

    # Schlüssel Summenstatus, Anlage 3 Abschnitt 8.1.6
    VALID_SUMMENSTATUS = {"00", "11", "31", "51", "99"}

    def get_stufe(self) -> int:
        return 3

    def validate(self, context: Any) -> List[Any]:
        errors = []
        messages = context.get_messages()
        vk = ContentHelper.get_file_vk(context.get_parsed_segments())

        for msg_idx, msg in enumerate(messages):
            if msg.get("type") != "SLGA":
                continue

            ges_segments = []
            for seg_offset, seg in enumerate(msg.get("segments", [])):
                if seg.get("tag") == "GES":
                    ges_segments.append(
                        {"seg": seg, "index": msg["start"] + seg_offset}
                    )

            if not ges_segments:
                continue

            if len(ges_segments) < 2:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.2",
                        tr("SLGA: Mindestens 2 GES-Segmente erforderlich (Status 00 + mindestens ein Versichertenstatus), gefunden: {n_ges_segments}.").format(n_ges_segments=len(ges_segments)),
                        "GES",
                        ges_segments[0]["index"],
                    )
                )

            if len(ges_segments) > 9:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.2",
                        tr("SLGA: Maximal 9 GES-Segmente erlaubt, gefunden: {n_ges_segments}.").format(n_ges_segments=len(ges_segments)),
                        "GES",
                        ges_segments[0]["index"],
                    )
                )

            for ges_item in ges_segments:
                status = (ContentHelper.get_field(ges_item["seg"], 0) or "").strip()
                if status and status not in self.VALID_SUMMENSTATUS:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.8",
                            tr(
                                "GES: Summenstatus \"{status}\" ist kein Schlüsselwert nach Anlage 3 "
                                "Abschnitt 8.1.6. Zulässig: {liste}."
                            ).format(status=status, liste=", ".join(sorted(self.VALID_SUMMENSTATUS))),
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
                        tr("SLGA: Erstes GES-Segment muss Summenstatus \"00\" haben, gefunden: \"{first_status}\".").format(first_status=first_status),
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
                        "brutto": ContentHelper.parse_decimal(
                            ContentHelper.get_field(ges_seg, 2)
                        )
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
                    # Regel 1.3.13.5: Bei VK 03 muss der Gesamtbruttobetrag
                    # 0,00 sein. Die Kassen weisen sonst die ganze Lieferung
                    # ab (Fehlercode 30209, so geschehen am 05.10.2026).
                    if abs(ges["brutto"]) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.13.5",
                                tr(
                                    "GES (Status {status}): Gesamtbruttobetrag muss 0,00 sein bei "
                                    "FKT-Verarbeitungskennzeichen 03 (ist {v2}; Kassen-Fehlercode 30209)."
                                ).format(status=ges['status'], v2=ContentHelper.format_decimal(ges['brutto'])),
                                "GES",
                                seg_index,
                            )
                        )
                    if ges["zuzahlung"] is not None:
                        expected_rechnung = ContentHelper.round_commercial(
                            ges["zuzahlung"]
                        )
                        actual_rechnung = ContentHelper.round_commercial(
                            ges["rechnungsbetrag"]
                        )
                        if abs(actual_rechnung - expected_rechnung) > 0.005:
                            errors.append(
                                ValidationError.error(
                                    3,
                                    "1.3.13.4",
                                    tr(
                                        "GES (Status {status}): Bei VK 03 muss Gesamtrechnungsbetrag = "
                                        "Gesamtbetrag Zuzahlung sein. Rechnungsbetrag: {v2}, Zuzahlung: {v3}."
                                    ).format(status=ges['status'], v2=ContentHelper.format_decimal(actual_rechnung), v3=ContentHelper.format_decimal(expected_rechnung)),
                                    "GES",
                                    seg_index,
                                )
                            )
                else:
                    zuzahlung = ges["zuzahlung"] or 0.0
                    expected_rechnung = ContentHelper.round_commercial(
                        ges["brutto"] - zuzahlung
                    )
                    actual_rechnung = ContentHelper.round_commercial(
                        ges["rechnungsbetrag"]
                    )

                    if abs(actual_rechnung - expected_rechnung) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.13.3",
                                tr(
                                    "GES (Status {status}): Gesamtrechnungsbetrag {v2} ≠ Brutto {v3} - "
                                    "Zuzahlung {v4} = {v5}."
                                ).format(status=ges['status'], v2=ContentHelper.format_decimal(actual_rechnung), v3=ContentHelper.format_decimal(ges['brutto']), v4=ContentHelper.format_decimal(zuzahlung), v5=ContentHelper.format_decimal(expected_rechnung)),
                                "GES",
                                seg_index,
                            )
                        )

            if len(ges_data) >= 2 and ges_data[0]["status"] == "00":
                sum_rechnung = sum(
                    g["rechnungsbetrag"] for g in ges_data[1:]
                )
                sum_brutto = sum(g["brutto"] for g in ges_data[1:])
                sum_zuzahlung = sum(
                    g["zuzahlung"] or 0.0 for g in ges_data[1:]
                )

                sum_rechnung = ContentHelper.round_commercial(sum_rechnung)
                sum_brutto = ContentHelper.round_commercial(sum_brutto)
                sum_zuzahlung = ContentHelper.round_commercial(sum_zuzahlung)

                ges00 = ges_data[0]

                if abs(ges00["rechnungsbetrag"] - sum_rechnung) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.1",
                            tr("GES(00): Gesamtrechnungsbetrag {v2} ≠ Summe der Statuszeilen {v3}.").format(v2=ContentHelper.format_decimal(ges00['rechnungsbetrag']), v3=ContentHelper.format_decimal(sum_rechnung)),
                            "GES",
                            ges00["index"],
                        )
                    )

                if abs(ges00["brutto"] - sum_brutto) > 0.005:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.1",
                            tr("GES(00): Gesamtbruttobetrag {v2} ≠ Summe der Statuszeilen {v3}.").format(v2=ContentHelper.format_decimal(ges00['brutto']), v3=ContentHelper.format_decimal(sum_brutto)),
                            "GES",
                            ges00["index"],
                        )
                    )

                if ges00["zuzahlung"] is not None:
                    if abs(ges00["zuzahlung"] - sum_zuzahlung) > 0.005:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.13.1",
                                tr("GES(00): Gesamtbetrag Zuzahlung {v2} ≠ Summe der Statuszeilen {v3}.").format(v2=ContentHelper.format_decimal(ges00['zuzahlung']), v3=ContentHelper.format_decimal(sum_zuzahlung)),
                                "GES",
                                ges00["index"],
                            )
                        )

            self._cross_check_with_slla(
                msg, msg_idx, ges_data, messages, vk, errors
            )

        return errors

    def _cross_check_with_slla(
        self,
        slga_msg: Dict[str, Any],
        slga_msg_idx: int,
        ges_data: List[Dict[str, Any]],
        messages: List[Dict[str, Any]],
        vk: Optional[str],
        errors: List[Any],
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

        brutto_by_status = {}
        zuzahlung_by_status = {}
        total_brutto = 0.0
        total_zuzahlung = 0.0

        for slla_msg in slla_messages:
            inv_blocks = ContentHelper.extract_inv_blocks(slla_msg)

            for block in inv_blocks:
                # Summenstatus nach Anlage 3, 8.1.6: es zählt allein die erste
                # Ziffer des Versichertenstatus. Vorher standen hier die ersten
                # zwei Stellen — daraus wurde "10", "30", "50", also Werte, die
                # der Schlüssel nicht kennt. Kein GES-Status stimmte damit je
                # überein, und der Abgleich je Status lief ins Leere.
                vers_status = ContentHelper.get_field(block[0], 1)
                status_key = ContentHelper.summenstatus(vers_status)

                for seg in block:
                    if seg.get("tag") == "BES":
                        brutto = (
                            ContentHelper.parse_decimal(
                                ContentHelper.get_field(seg, 0)
                            )
                            or 0.0
                        )
                        zuzahlung = (
                            ContentHelper.parse_decimal(
                                ContentHelper.get_field(seg, 1)
                            )
                            or 0.0
                        )

                        brutto_by_status[status_key] = (
                            brutto_by_status.get(status_key, 0.0) + brutto
                        )
                        zuzahlung_by_status[status_key] = (
                            zuzahlung_by_status.get(status_key, 0.0) + zuzahlung
                        )
                        total_brutto += brutto
                        total_zuzahlung += zuzahlung

                    if seg.get("tag") == "GZF" and vk == "03":
                        gzf_ges = (
                            ContentHelper.parse_decimal(
                                ContentHelper.get_field(seg, 0)
                            )
                            or 0.0
                        )
                        zuzahlung_by_status[status_key] = (
                            zuzahlung_by_status.get(status_key, 0.0) + gzf_ges
                        )
                        total_zuzahlung += gzf_ges

        if ges_data and ges_data[0]["status"] == "00":
            ges00 = ges_data[0]

            # Bei VK 03 tragen die Belege GZF statt BES. Es gibt dort also
            # keine Belegbruttosummen, gegen die sich der Gesamtbruttobetrag
            # abgleichen ließe.
            if vk != "03":
                rounded_total_brutto = ContentHelper.round_commercial(
                    total_brutto
                )
                if abs(ges00["brutto"] - rounded_total_brutto) > 0.01:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.6",
                            tr(
                                "GES(00): Gesamtbruttobetrag {v2} stimmt nicht mit Summe aller "
                                "SLLA.BES.Brutto {v3} überein."
                            ).format(v2=ContentHelper.format_decimal(ges00['brutto']), v3=ContentHelper.format_decimal(rounded_total_brutto)),
                            "GES",
                            ges00["index"],
                        )
                    )

            if ges00["zuzahlung"] is not None and total_zuzahlung > 0:
                rounded_total_zuz = ContentHelper.round_commercial(
                    total_zuzahlung
                )
                if abs(ges00["zuzahlung"] - rounded_total_zuz) > 0.01:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.13.6",
                            tr(
                                "GES(00): Gesamtbetrag Zuzahlung {v2} stimmt nicht mit Summe aller SLLA "
                                "Zuzahlungen {v3} überein."
                            ).format(v2=ContentHelper.format_decimal(ges00['zuzahlung']), v3=ContentHelper.format_decimal(rounded_total_zuz)),
                            "GES",
                            ges00["index"],
                        )
                    )

        self._pruefe_je_status(ges_data, brutto_by_status, vk, errors)

    def _pruefe_je_status(
        self,
        ges_data: List[Dict[str, Any]],
        brutto_by_status: Dict[str, float],
        vk: Optional[str],
        errors: List[Any],
    ) -> None:
        """
        Regel 1.3.13.7 — jede GES-Statuszeile gegen die Belege dieses Status.

        Anlage 1, Abschnitt 5.5.2 zum GES-Segment: "Die Betragssumme des
        Versichertenstatus (SLGA) entspricht den Summen der Abrechnungsfälle
        (SLLA), die diesen Status beinhalten." Welcher Summenstatus zu einem
        Versichertenstatus gehört, sagt Anlage 3, 8.1.6.

        Bisher wurde nur die Zeile mit Summenstatus 00 gegen die Gesamtsumme
        gestellt. Damit fiel eine Datei nicht auf, in der die Beträge in der
        Summe stimmen, aber in der falschen Statuszeile stehen — genau der
        Fehler, den das Erzeugen einer Korrekturrechnung produziert hat.

        Bei Verarbeitungskennzeichen 03 wird nicht geprüft: dort tragen die
        Belege GZF statt BES, es gibt also keine Belegbruttosummen, gegen die
        sich abgleichen ließe.
        """
        if vk == "03":
            return

        for ges in ges_data:
            status = ges["status"]
            if status == "00":
                continue
            erwartet = ContentHelper.round_commercial(
                brutto_by_status.get(status, 0.0)
            )
            ist = ContentHelper.round_commercial(ges["brutto"])
            if abs(ist - erwartet) > 0.01:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.7",
                        tr(
                            "GES (Status {status}): Gesamtbruttobetrag {v2} stimmt nicht mit der "
                            "Summe der Abrechnungsfälle dieses Versichertenstatus {v3} überein."
                        ).format(status=status, v2=ContentHelper.format_decimal(ist), v3=ContentHelper.format_decimal(erwartet)),
                        "GES",
                        ges["index"],
                    )
                )

        # Ein Status, für den es Belege gibt, aber keine GES-Zeile
        vorhanden = {g["status"] for g in ges_data}
        for status, betrag in sorted(brutto_by_status.items()):
            if status not in vorhanden and ContentHelper.round_commercial(betrag) != 0.0:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.13.7",
                        tr(
                            "GES: Für den Summenstatus {status} fehlt eine Statuszeile, obwohl "
                            "Abrechnungsfälle dieses Versichertenstatus über {v2} vorliegen."
                        ).format(status=status, v2=ContentHelper.format_decimal(betrag)),
                        "GES",
                        ges_data[0]["index"] if ges_data else None,
                    )
                )