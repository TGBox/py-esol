from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface


class SingleInvoiceKindRule(RuleInterface):
    """
    Rule 1.1.11 — Single Rechnungsart per file.

    All REC.Rechnungsart values within a file must be identical.
    """

    def get_level(self) -> int:
        return 1

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        parsed_segments = context.get_parsed_segments()

        invoice_kinds = set()
        for seg in parsed_segments:
            if seg.get("tag") == "REC":
                fields = seg.get("fields", [])
                if len(fields) > 2 and fields[2] is not None:
                    invoice_kind = str(fields[2])
                    invoice_kinds.add(invoice_kind)

        if len(invoice_kinds) > 1:
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.11",
                    tr("Mixed invoice types in one file are not allowed: {rechnungsarten}").format(
                        rechnungsarten=invoice_kinds
                    ),
                    "REC",
                )
            )

        return errors
