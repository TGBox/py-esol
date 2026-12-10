from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.schema.schema import SchemaFactory


class DecimalFormatRule(RuleInterface):
    """
    Rule 1.2.2.7 — Decimal format validation.

    Numeric decimal fields must use ',' as decimal separator and
    contain the specified number of decimal places.
    """

    def __init__(self, schema: Any | None = None):
        if schema is None:
            self.schema = SchemaFactory.create()
        else:
            self.schema = schema

    def get_level(self) -> int:
        return 2

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        for index, seg in enumerate(context.get_parsed_segments()):
            tag = seg.get("tag")

            msg_type = None
            if tag not in ("UNB", "UNZ", "UNH", "UNT"):
                msg_type = self._get_message_type_for_segment(index, messages)

            definition = self.schema.get(tag or "", msg_type) or self.schema.get(tag or "")
            if definition is None:
                continue

            errors.extend(self._check_decimal_formats(seg, definition, index, context))

        return errors

    def _check_decimal_formats(
        self, seg: dict[str, Any], definition: Any, seg_index: int, context: ValidationContext
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []
        tag = seg.get("tag", "")
        fields = seg.get("fields", [])

        count = min(len(fields), definition.field_count())
        for i in range(count):
            field_def = definition.get_field(i)
            if field_def is None:
                continue

            if field_def.get("type") != "N":
                continue
            decimals = field_def.get("decimals")
            if decimals is None:
                continue

            value = fields[i] if i < len(fields) else ""
            if isinstance(value, list) or value == "":
                continue

            error = self._validate_decimal_format(
                value, decimals, field_def.get("name", ""), tag, seg_index, i, context
            )
            if error is not None:
                errors.append(error)

        return errors

    def _validate_decimal_format(
        self,
        value: str,
        expected_decimals: int,
        field_name: str,
        tag: str,
        seg_index: int,
        field_index: int,
        context: ValidationContext,
    ) -> ValidationError | None:
        stripped = value.lstrip("-")

        if expected_decimals == 0:
            if "," in stripped:
                return context.create_validation_error(
                    2,
                    "1.2.2.7",
                    tr(
                        '{tag} segment at position {seg_index}: Field "{field_name}" '
                        "(field {field_index}) should have no decimal places, "
                        'but contains a comma: "{value}".'
                    ).format(
                        tag=tag,
                        seg_index=seg_index,
                        field_name=field_name,
                        field_index=field_index,
                        value=value,
                    ),
                    tag,
                    seg_index,
                )
            return None

        if "," not in stripped:
            return context.create_validation_error(
                2,
                "1.2.2.7",
                tr(
                    '{tag} segment at position {seg_index}: Field "{field_name}" '
                    "(field {field_index}) must have {expected_decimals} decimal places, "
                    'but contains no comma: "{value}".'
                ).format(
                    tag=tag,
                    seg_index=seg_index,
                    field_name=field_name,
                    field_index=field_index,
                    expected_decimals=expected_decimals,
                    value=value,
                ),
                tag,
                seg_index,
            )

        parts = stripped.split(",", 1)
        actual_decimals = len(parts[1]) if len(parts) > 1 else 0

        if actual_decimals != expected_decimals:
            return context.create_validation_error(
                2,
                "1.2.2.7",
                tr(
                    '{tag} segment at position {seg_index}: Field "{field_name}" '
                    "(field {field_index}) must have {expected_decimals} decimal places, "
                    'but has {actual_decimals}: "{value}".'
                ).format(
                    tag=tag,
                    seg_index=seg_index,
                    field_name=field_name,
                    field_index=field_index,
                    expected_decimals=expected_decimals,
                    actual_decimals=actual_decimals,
                    value=value,
                ),
                tag,
                seg_index,
            )

        return None

    def _get_message_type_for_segment(
        self, seg_index: int, messages: list[dict[str, Any]]
    ) -> str | None:
        for msg in messages:
            if msg["start"] <= seg_index <= msg["end"]:
                return msg.get("type")
        return None
