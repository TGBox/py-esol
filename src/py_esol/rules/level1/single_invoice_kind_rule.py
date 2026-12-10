from typing import List
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr


class SingleRechnungsartRule(RuleInterface):
    """
    Rule 1.1.11 — Single Rechnungsart per file.

    All REC.Rechnungsart values within a file must be identical.
    """

    def get_stufe(self) -> int:
        return 1

    def validate(self, context) -> List:
        errors = []
        parsed_segments = context.get_parsed_segments()
        
        rechnungsarten = set()
        for seg in parsed_segments:
            if seg.get("tag") == "REC":
                fields = seg.get("fields", [])
                if len(fields) > 2 and fields[2] is not None:
                    art = str(fields[2])
                    rechnungsarten.add(art)

        if len(rechnungsarten) > 1:
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.11",
                    tr("Gemischte Rechnungsarten in einer Datei nicht erlaubt: {rechnungsarten}").format(rechnungsarten=rechnungsarten),
                    "REC",
                )
            )

        return errors