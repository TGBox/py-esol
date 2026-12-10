from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface


class EncodingRule(RuleInterface):
    """
    Rule 1.1.1 — Encoding validation.

    File MUST be ISO-8859-1. Detect and reject UTF-8 BOM or other encodings.
    """

    def get_level(self) -> int:
        return 1

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        content: str | bytes = context.get_raw_content()

        # Convert to bytes if provided as an ISO-8859-1 / Latin-1 string
        if isinstance(content, str):
            content_bytes = content.encode("latin-1", errors="replace")
        else:
            content_bytes = content

        # Check for UTF-8 BOM (EF BB BF)
        if content_bytes.startswith(b"\xef\xbb\xbf"):
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.1",
                    tr("File contains a UTF-8 BOM. The file must be ISO-8859-1 encoded."),
                )
            )
            return errors

        # Check for UTF-16 LE BOM (FF FE)
        if content_bytes.startswith(b"\xff\xfe"):
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.1",
                    tr("File contains a UTF-16 LE BOM. The file must be ISO-8859-1 encoded."),
                )
            )
            return errors

        # Check for UTF-16 BE BOM (FE FF)
        if content_bytes.startswith(b"\xfe\xff"):
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.1",
                    tr("File contains a UTF-16 BE BOM. The file must be ISO-8859-1 encoded."),
                )
            )
            return errors

        # Heuristic: check for multi-byte UTF-8 sequences
        if self._looks_like_utf8(content_bytes):
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.1",
                    tr(
                        "File appears to be UTF-8 encoded (multi-byte sequences detected). "
                        "The file must be ISO-8859-1 encoded."
                    ),
                )
            )

        return errors

    def _looks_like_utf8(self, content: bytes) -> bool:
        try:
            decoded = content.decode("utf-8")
            return sum(1 for ch in decoded if ord(ch) > 0x7F) >= 2
        except UnicodeDecodeError:
            return False
