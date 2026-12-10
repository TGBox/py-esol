from typing import Any

from py_esol.core.error import ValidationError


class ValidationContext:
    """Holds the parsed representation of an ESOL file for validation.

    Built progressively during validation:
      - Raw content (for encoding checks)
      - Tokenized segments (raw strings)
      - Parsed segments (tag + fields)
      - Messages grouped by UNH..UNT blocks
    """

    def __init__(self) -> None:
        self.raw_content: str | bytes = ""
        self.file_path: str = ""
        self.raw_segments: list[str] = []
        self.parsed_segments: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []

    # Accessor aliases for compatibility
    def set_raw_content(self, c: str | bytes) -> None:
        self.raw_content = c

    def get_raw_content(self) -> str | bytes:
        return self.raw_content

    def set_file_path(self, p: str) -> None:
        self.file_path = p

    def get_file_path(self) -> str:
        return self.file_path

    def set_raw_segments(self, s: list[str]) -> None:
        self.raw_segments = s

    def get_raw_segments(self) -> list[str]:
        return self.raw_segments

    def set_parsed_segments(self, s: list[dict[str, Any]]) -> None:
        self.parsed_segments = s

    def get_parsed_segments(self) -> list[dict[str, Any]]:
        return self.parsed_segments

    def set_messages(self, m: list[dict[str, Any]]) -> None:
        self.messages = m

    def get_messages(self) -> list[dict[str, Any]]:
        return self.messages

    def find_first_segment(self, tag: str) -> dict[str, Any] | None:
        """Get the first parsed segment with a given tag."""
        return next((s for s in self.parsed_segments if s.get("tag") == tag), None)

    def find_last_segment(self, tag: str) -> dict[str, Any] | None:
        """Get the last parsed segment with a given tag."""
        return next((s for s in reversed(self.parsed_segments) if s.get("tag") == tag), None)

    def find_all_segments(self, tag: str) -> dict[int, dict[str, Any]]:
        """Get all parsed segments with a given tag mapped by index."""
        return {idx: s for idx, s in enumerate(self.parsed_segments) if s.get("tag") == tag}

    def find_first_segment_index(self, tag: str) -> int | None:
        """Get the index of the first segment with a given tag."""
        return next((i for i, s in enumerate(self.parsed_segments) if s.get("tag") == tag), None)

    def find_last_segment_index(self, tag: str) -> int | None:
        """Get the index of the last segment with a given tag."""
        return next(
            (
                i
                for i in range(len(self.parsed_segments) - 1, -1, -1)
                if self.parsed_segments[i].get("tag") == tag
            ),
            None,
        )

    @staticmethod
    def get_field_value(
        segment: dict[str, Any], field_index: int, sub_index: int | None = None
    ) -> str | None:
        """Get a field value from a parsed segment. Handles both simple and composite fields."""
        fields = segment.get("fields", [])
        if field_index >= len(fields):
            return None

        field = fields[field_index]

        if sub_index is not None:
            if isinstance(field, list):
                return field[sub_index] if sub_index < len(field) else None
            return field if sub_index == 0 else None

        if isinstance(field, list):
            return ":".join(str(val) for val in field)

        return str(field) if field is not None else None

    def create_validation_error(
        self,
        level: int,
        code: str,
        message: str,
        segment: str | None = None,
        segment_index: int | None = None,
        severity: str = "error",
    ) -> ValidationError:
        """Build a :class:`ValidationError` instance.

        Note on parameter ordering: ``severity`` is intentionally placed at the
        end because rule implementations pass ``segment`` positionally as the
        4th argument. Non-error severities must be passed by keyword.
        """
        return ValidationError(
            level=level,
            code=code,
            message=message,
            severity=severity,
            segment=segment,
            segment_index=segment_index,
        )
