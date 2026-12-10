import re
from typing import Any, Dict, List

from py_esol.core.error import ValidationError
from py_esol.rules.level3.content_helper import ContentHelper
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr


class ZheContentRule(RuleInterface):
    """Rule 1.3.9 — ZHE segment content validation (Zusatzinfo Verordnung Heilmittel)."""

    # Schlüssel Zuzahlung, Anlage 3 Abschnitt 8.1.3 — besetzt sind nur 0 bis 5.
    # Vorher stand hier 0 bis 9; 6, 7, 8 und 9 gibt es in dem Schlüssel nicht.
    VALID_ZUZAHLUNGSKZ = ["0", "1", "2", "3", "4", "5"]

    # Schlüssel Kennzeichen Verordnungsart bei Heilmitteln, Anlage 3 Abschnitt
    # 8.1.12: 01 bis 05, 10 und 11. Die 99 kommt aus Anlage 1 (Segment ZHE):
    # "nur zu verwenden für Fallkonstellationen außerhalb der beiden
    # Heilmittel-Richtlinien".
    #
    # Vorher stand hier 01 bis 20 und 99. Die Werte 06 bis 09 und 12 bis 20
    # kommen im Schlüsselverzeichnis nicht vor — und die Liste wurde ohnehin
    # nie benutzt, geprüft wurde nur "zwei Stellen, numerisch".
    VALID_VERORDNUNGSART = ["01", "02", "03", "04", "05", "10", "11", "99"]

    # Schlüssel Kennzeichen Verordnungsbesonderheiten, Anlage 3 Abschnitt 8.1.11
    VALID_VERORDNUNGSBESONDERHEIT = ["1", "2", "3", "4", "7", "8", "9"]

    # Schlüssel Unfall/Sonstiges, Anlage 3 Abschnitt 8.1.2
    VALID_UNFALLKENNZEICHEN = ["1", "2", "3"]

    # Schlüssel BVG/SER, Anlage 3 Abschnitt 8.1.2.1 — nur die 6 ist besetzt
    VALID_BVG_SER = ["6"]

    def get_stufe(self) -> int:
        return 3

    def validate(self, context: Any) -> List[Any]:
        errors = []
        messages = context.get_messages()

        for msg in messages:
            if msg.get("type") != "SLLA":
                continue

            inv_blocks = ContentHelper.extract_inv_blocks(msg)

            for block_idx, block in enumerate(inv_blocks):
                for seg in block:
                    if seg.get("tag") != "ZHE":
                        continue

                    seg_index = self._find_global_index(msg, seg)
                    self._validate_zhe(seg, seg_index, block_idx, errors)

                    break  # One ZHE per INV block

        return errors

    def _validate_zhe(
        self,
        seg: Dict[str, Any],
        seg_index: int,
        block_idx: int,
        errors: List[Any],
    ) -> None:
        # 1.3.9.1: BSNR
        bsnr = ContentHelper.get_field(seg, 0)
        if bsnr and not re.match(r"^\d{1,9}$", bsnr):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.1",
                    tr("ZHE (block {block_idx}): BSNR \"{bsnr}\" must be numeric (max. 9 digits).").format(block_idx=block_idx, bsnr=bsnr),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.2: LANR
        lanr = ContentHelper.get_field(seg, 1)
        if lanr and not re.match(r"^\d{1,9}$", lanr):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.2",
                    tr("ZHE (block {block_idx}): LANR \"{lanr}\" must be numeric (max. 9 digits).").format(block_idx=block_idx, lanr=lanr),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.3: Verordnungsdatum
        verordnungs_datum = ContentHelper.get_field(seg, 2)
        if verordnungs_datum and not ContentHelper.is_valid_date(
            verordnungs_datum
        ):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.3",
                    tr("ZHE (block {block_idx}): Prescription date \"{verordnungs_datum}\" is not a valid date.").format(block_idx=block_idx, verordnungs_datum=verordnungs_datum),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.4: Zuzahlungskennzeichen
        zuz_kz = ContentHelper.get_field(seg, 3)
        if zuz_kz and zuz_kz not in self.VALID_ZUZAHLUNGSKZ:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.4",
                    tr("ZHE (block {block_idx}): Co-payment indicator \"{zuz_kz}\" is invalid according to key 8.1.3.").format(block_idx=block_idx, zuz_kz=zuz_kz),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.5: Diagnosegruppe
        diag_gruppe = ContentHelper.get_field(seg, 4)
        if diag_gruppe:
            if len(diag_gruppe) > 4:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.5",
                        tr("ZHE (block {block_idx}): Diagnosis group \"{diag_gruppe}\" exceeds 4 characters.").format(block_idx=block_idx, diag_gruppe=diag_gruppe),
                        "ZHE",
                        seg_index,
                    )
                )
            if not re.match(r"^[0-9A-Za-z]+$", diag_gruppe):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.5",
                        tr("ZHE (block {block_idx}): Diagnosis group \"{diag_gruppe}\" may only contain digits and letters (no umlauts, no spaces).").format(block_idx=block_idx, diag_gruppe=diag_gruppe),
                        "ZHE",
                        seg_index,
                    )
                )

        # 1.3.9.6: Verordnungsart
        verordnungsart = ContentHelper.get_field(seg, 5)
        if verordnungsart and not re.match(r"^\d{2}$", verordnungsart):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.6",
                    tr("ZHE (block {block_idx}): Prescription type \"{verordnungsart}\" must be 2 numeric digits.").format(block_idx=block_idx, verordnungsart=verordnungsart),
                    "ZHE",
                    seg_index,
                )
            )
        elif verordnungsart and verordnungsart not in self.VALID_VERORDNUNGSART:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.6",
                    tr(
                        "ZHE (block {block_idx}): Prescription type \"{verordnungsart}\" is not a key value according to Annex 3 section 8.1.12. Permitted: {liste}."
                    ).format(block_idx=block_idx, verordnungsart=verordnungsart, liste=", ".join(self.VALID_VERORDNUNGSART)),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.12: Verordnungsbesonderheiten (Schlüssel 8.1.11)
        besonderheit = ContentHelper.get_field(seg, 6)
        if besonderheit and besonderheit not in self.VALID_VERORDNUNGSBESONDERHEIT:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.12",
                    tr(
                        "ZHE (block {block_idx}): Indicator prescription particularities \"{besonderheit}\" is not a key value according to Annex 3 section 8.1.11. Permitted: {liste}."
                    ).format(block_idx=block_idx, besonderheit=besonderheit, liste=", ".join(self.VALID_VERORDNUNGSBESONDERHEIT)),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.13: Unfallkennzeichen (Schlüssel 8.1.2)
        unfall = ContentHelper.get_field(seg, 7)
        if unfall and unfall not in self.VALID_UNFALLKENNZEICHEN:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.13",
                    tr(
                        "ZHE (block {block_idx}): Accident indicator \"{unfall}\" is not a key value according to Annex 3 section 8.1.2. Permitted: {liste}."
                    ).format(block_idx=block_idx, unfall=unfall, liste=", ".join(self.VALID_UNFALLKENNZEICHEN)),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.14: Kennzeichen BVG/Sonstiges/SER (Schlüssel 8.1.2.1)
        bvg = ContentHelper.get_field(seg, 8)
        if bvg and bvg not in self.VALID_BVG_SER:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.14",
                    tr(
                        "ZHE (block {block_idx}): Indicator BVG/other/SER \"{bvg}\" is not a key value according to Annex 3 section 8.1.2.1. Only 6 is permitted."
                    ).format(block_idx=block_idx, bvg=bvg),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.15: Behandlungsbeginn ist stillgelegt
        # Anlage 1, Segment ZHE: "Dieses Feld wird nicht mehr gefüllt. Das Feld
        # wird als Leerfeld übermittelt."
        behandlungsbeginn = ContentHelper.get_field(seg, 9)
        if behandlungsbeginn:
            errors.append(
                ValidationError.warning(
                    3,
                    "1.3.9.15",
                    tr(
                        "ZHE (block {block_idx}): The treatment start field is filled with \"{behandlungsbeginn}\". According to Annex 1 it is no longer filled and is transmitted as an empty field."
                    ).format(block_idx=block_idx, behandlungsbeginn=behandlungsbeginn),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.7: Leitsymptomatik
        leitsym = ContentHelper.get_field(seg, 12)
        if leitsym:
            if len(leitsym) != 4:
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.7",
                        tr("ZHE (block {block_idx}): Leading symptoms \"{leitsym}\" must have 4 digits.").format(block_idx=block_idx, leitsym=leitsym),
                        "ZHE",
                        seg_index,
                    )
                )
            elif leitsym != "9999" and not re.match(r"^[01]{4}$", leitsym):
                errors.append(
                    ValidationError.error(
                        3,
                        "1.3.9.7",
                        tr("ZHE (block {block_idx}): Leading symptoms \"{leitsym}\" must consist of 0 and 1 (or 9999).").format(block_idx=block_idx, leitsym=leitsym),
                        "ZHE",
                        seg_index,
                    )
                )

            # 1.3.9.8: Individuelle Leitsymptomatik
            ind_leitsym = ContentHelper.get_field(seg, 13)
            if leitsym != "9999":
                needs_individual = False
                if leitsym == "0000":
                    needs_individual = True
                elif len(leitsym) == 4 and leitsym[3] == "1":
                    needs_individual = True

                if needs_individual and not ind_leitsym:
                    errors.append(
                        ValidationError.warning(
                            3,
                            "1.3.9.8",
                            tr("ZHE (block {block_idx}): Individual leading symptoms missing (mandatory if leading symptoms=\"{leitsym}\").").format(block_idx=block_idx, leitsym=leitsym),
                            "ZHE",
                            seg_index,
                        )
                    )

        # 1.3.9.9: Dringlicher Behandlungsbedarf
        dringend = ContentHelper.get_field(seg, 14)
        if dringend and dringend not in ["0", "1"]:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.9",
                    tr("ZHE (block {block_idx}): Urgent need for treatment \"{dringend}\" must be 0 or 1.").format(block_idx=block_idx, dringend=dringend),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.10: Heilmittel-Bereich
        hm_bereich = ContentHelper.get_field(seg, 15)
        if hm_bereich and hm_bereich not in ["1", "2", "3", "4", "5"]:
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.10",
                    tr("ZHE (block {block_idx}): Remedy area \"{hm_bereich}\" must be 1-5.").format(block_idx=block_idx, hm_bereich=hm_bereich),
                    "ZHE",
                    seg_index,
                )
            )

        # 1.3.9.11: Therapiefrequenz
        therapie_freq = ContentHelper.get_field(seg, 16)
        if therapie_freq and not re.match(r"^\d$", therapie_freq):
            errors.append(
                ValidationError.error(
                    3,
                    "1.3.9.11",
                    tr("ZHE (block {block_idx}): Therapy frequency \"{therapie_freq}\" must be a single digit.").format(block_idx=block_idx, therapie_freq=therapie_freq),
                    "ZHE",
                    seg_index,
                )
            )

    def _find_global_index(
        self, msg: Dict[str, Any], target_seg: Dict[str, Any]
    ) -> int:
        for idx, seg in enumerate(msg.get("segments", [])):
            if seg == target_seg:
                return msg["start"] + idx
        return msg["start"]