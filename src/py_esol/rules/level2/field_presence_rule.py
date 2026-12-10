from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.schema.schema import SchemaFactory


class FieldPresenceRule(RuleInterface):
    """Rules 1.2.2.3 and 1.2.2.8 — Presence and count of segment fields.

    1.2.2.3: Every mandatory field (M) must be present and non-empty. Optional
             fields at the end of a segment may be omitted.
    1.2.2.8: A segment must not contain more fields than specified in TA1.
             Section 6.2 of TA1 requires syntax validation within a segment
             regarding type, length, and presence — a surplus field violates
             presence rules and causes the file to be rejected (e.g., an extra
             '+' or a field carried over from another service area).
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

            # Service segments — use default (no message context)
            if tag in ("UNB", "UNZ", "UNH", "UNT"):
                definition = self.schema.get(tag)
            else:
                # Determine message context for context-specific segments (FKT)
                msg_type = self._get_message_type_for_segment(index, messages)
                definition = self.schema.get(tag or "", msg_type) or self.schema.get(tag or "")

            if definition is None:
                # 1.2.2.9: Segment tag check
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.2.9",
                        tr('Unknown segment "{tag}" at position {index}.').format(
                            tag=tag, index=index
                        ),
                        tag or "",
                        index,
                    )
                )
                continue

            errors.extend(self._check_presence(seg, definition, index, context))

        return errors

    def _check_presence(
        self, seg: dict[str, Any], definition: Any, seg_index: int, context: ValidationContext
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []
        tag = seg.get("tag", "")
        fields = seg.get("fields", [])

        # 1.2.2.8 — surplus fields
        expected_count = definition.field_count()
        if len(fields) > expected_count:
            extra_fields = [f for f in fields[expected_count:]]
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.2.8",
                    tr(
                        "{tag} segment at position {seg_index}: {n_fields} fields, "
                        "Technical Annex 1 provides for {expected}. Surplus: {listing}."
                    ).format(
                        tag=tag,
                        seg_index=seg_index,
                        n_fields=len(fields),
                        expected=expected_count,
                        listing=", ".join(f'"{f}"' for f in extra_fields),
                    ),
                    tag,
                    seg_index,
                )
            )

        for i in range(definition.field_count()):
            field_def = definition.get_field(i)
            if field_def is None:
                continue

            art = field_def.get("art", "K")
            if art != "M":
                continue

            # Field is mandatory
            value = fields[i] if i < len(fields) else None

            if value is None:
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.2.3",
                        tr(
                            '{tag} segment at position {seg_index}: Mandatory field "{name}" '
                            "(field {i}) is missing."
                        ).format(tag=tag, seg_index=seg_index, name=field_def.get("name"), i=i),
                        tag,
                        seg_index,
                    )
                )
                continue

            # Check if the field is empty
            is_empty = False
            if isinstance(value, str) and value == "":
                is_empty = True
            elif isinstance(value, list):
                # Composite field: check if all sub-elements are empty
                is_empty = all(sub == "" for sub in value)

            if is_empty:
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.2.3",
                        tr(
                            '{tag} segment at position {seg_index}: Mandatory field "{name}" '
                            "(field {i}) is empty."
                        ).format(tag=tag, seg_index=seg_index, name=field_def.get("name"), i=i),
                        tag,
                        seg_index,
                    )
                )

            # For composite mandatory fields, check mandatory sub-elements
            if isinstance(value, list) and "composite" in field_def:
                for sub_idx, sub_def in enumerate(field_def["composite"]):
                    sub_value = value[sub_idx] if sub_idx < len(value) else ""
                    if sub_value == "" and sub_def.get("art", "M") == "M":
                        errors.append(
                            context.create_validation_error(
                                2,
                                "1.2.2.3",
                                tr(
                                    "{tag} segment at position {seg_index}: Mandatory sub-field "
                                    '"{name}" in "{name2}" (field {i}.{sub_idx}) is empty.'
                                ).format(
                                    tag=tag,
                                    seg_index=seg_index,
                                    name=sub_def.get("name"),
                                    name2=field_def.get("name"),
                                    i=i,
                                    sub_idx=sub_idx,
                                ),
                                tag,
                                seg_index,
                            )
                        )

        return errors

    def _get_message_type_for_segment(
        self, seg_index: int, messages: list[dict[str, Any]]
    ) -> str | None:
        for msg in messages:
            if msg["start"] <= seg_index <= msg["end"]:
                return msg.get("type")
        return None
