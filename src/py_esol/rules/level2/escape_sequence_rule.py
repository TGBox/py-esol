from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface


class EscapeSequenceRule(RuleInterface):
    """
    Rule 1.2.2.2 — Escape sequence validation.

    The EDIFACT escape character '?' must only appear before the special
    characters +, ', :, ,, and ? itself. Any other use of '?' is invalid.

    This rule checks the raw (un-parsed) segment strings before unescaping.
    """

    VALID_ESCAPED: tuple[str, ...] = ("+", "'", ":", ",", "?")

    def get_level(self) -> int:
        return 2

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        raw = context.get_raw_content()
        if isinstance(raw, bytes):
            raw = raw.decode("latin-1", errors="replace")

        # Check for unescaped single quotes or orphaned escape characters
        for idx, char in enumerate(raw):
            if char == "?" and (idx + 1 >= len(raw) or raw[idx + 1] not in ["+", ":", "'", "?"]):
                errors.append(
                    context.create_validation_error(
                        2, "1.2.3.1", tr("Invalid escaping at position {idx}.").format(idx=idx)
                    )
                )

        # Check if broken escaping produced empty/invalid segments during parsing:
        for seg in context.get_parsed_segments():
            if seg.get("tag") == "" or seg.get("raw") == "+":
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.3.1",
                        tr("Unescaped control character breaks the segment structure."),
                    )
                )

        return errors
