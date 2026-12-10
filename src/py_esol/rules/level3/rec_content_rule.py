from typing import Any, Dict, List

from py_esol.core.error import ValidationError
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr


class RecContentRule(RuleInterface):
    """Rule 1.3.4 — REC segment content validation."""

    def get_stufe(self) -> int:
        return 3

    def validate(self, context: Any) -> List[Any]:
        errors = []
        messages = context.get_messages()
        slga_rec_data = None

        for msg in messages:
            for seg_offset, seg in enumerate(msg.get("segments", [])):
                if seg.get("tag") != "REC":
                    continue

                seg_index = msg["start"] + seg_offset

                sammel_nr = ContentHelper.get_field(seg, 0, 0)
                einzel_nr = ContentHelper.get_field(seg, 0, 1)

                # 1.3.4.2: Sammel-Rechnungsnummer
                if sammel_nr:
                    if len(sammel_nr) > 14:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.2",
                                tr("REC: Sammel-Rechnungsnummer \"{sammel_nr}\" überschreitet 14 Zeichen.").format(sammel_nr=sammel_nr),
                                "REC",
                                seg_index,
                            )
                        )
                    if not ContentHelper.is_valid_rechnungsnummer_part(
                        sammel_nr
                    ):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.1",
                                tr("REC: Sammel-Rechnungsnummer \"{sammel_nr}\" enthält ungültige Zeichen oder Formatierung.").format(sammel_nr=sammel_nr),
                                "REC",
                                seg_index,
                            )
                        )

                # 1.3.4.3: Einzel-Rechnungsnummer
                if einzel_nr:
                    if len(einzel_nr) > 6:
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.3",
                                tr("REC: Einzel-Rechnungsnummer \"{einzel_nr}\" überschreitet 6 Zeichen.").format(einzel_nr=einzel_nr),
                                "REC",
                                seg_index,
                            )
                        )
                    if (
                        einzel_nr != "0"
                        and not ContentHelper.is_valid_rechnungsnummer_part(
                            einzel_nr
                        )
                    ):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.1",
                                tr("REC: Einzel-Rechnungsnummer \"{einzel_nr}\" enthält ungültige Zeichen oder Formatierung.").format(einzel_nr=einzel_nr),
                                "REC",
                                seg_index,
                            )
                        )

                # 1.3.4.4: Rechnungsdatum
                datum = ContentHelper.get_field(seg, 1)
                if datum:
                    if not ContentHelper.is_valid_date(datum):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.4",
                                tr("REC: Rechnungsdatum \"{datum}\" ist kein gültiges Datum (JJJJMMTT).").format(datum=datum),
                                "REC",
                                seg_index,
                            )
                        )
                    elif ContentHelper.is_date_in_future(datum):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.4",
                                tr("REC: Rechnungsdatum \"{datum}\" liegt in der Zukunft.").format(datum=datum),
                                "REC",
                                seg_index,
                            )
                        )

                # 1.3.4.5: Rechnungsart — 1, 2, or 3
                art = ContentHelper.get_field(seg, 2)
                if art and art not in ["1", "2", "3"]:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.4.5",
                            tr("REC: Rechnungsart \"{art}\" ist ungültig. Erlaubt: 1, 2, 3.").format(art=art),
                            "REC",
                            seg_index,
                        )
                    )

                if msg.get("type") == "SLGA":
                    slga_rec_data = {
                        "sammelNr": sammel_nr,
                        "einzelNr": einzel_nr,
                        "datum": datum,
                        "art": art,
                    }

                # 1.3.4.6: SLLA.REC must match SLGA.REC
                if msg.get("type") == "SLLA" and slga_rec_data is not None:
                    if (
                        sammel_nr != slga_rec_data["sammelNr"]
                        or einzel_nr != slga_rec_data["einzelNr"]
                        or datum != slga_rec_data["datum"]
                        or art != slga_rec_data["art"]
                    ):
                        errors.append(
                            ValidationError.error(
                                3,
                                "1.3.4.6",
                                tr(
                                    "SLLA.REC: Rechnungsdaten stimmen nicht mit SLGA.REC überein (Sammel-Nr: "
                                    "\"{sammel_nr}\" vs \"{sammelNr}\", Einzel-Nr: \"{einzel_nr}\" vs "
                                    "\"{einzelNr}\", Datum: \"{datum}\" vs \"{datum2}\", Art: \"{art}\" vs "
                                    "\"{art2}\")."
                                ).format(sammel_nr=sammel_nr, sammelNr=slga_rec_data["sammelNr"], einzel_nr=einzel_nr, einzelNr=slga_rec_data["einzelNr"], datum=datum, datum2=slga_rec_data["datum"], art=art, art2=slga_rec_data["art"]),
                                "REC",
                                seg_index,
                            )
                        )

                break  # Only one REC per message

        return errors