from typing import Any

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface


class StructureRule(RuleInterface):
    """
    Rules 1.1.2-1.1.5 — File structure validation.

    1.1.2: Segment terminator — every segment ends with '
    1.1.3: UNB present & first
    1.1.4: UNZ present & last
    1.1.5: UNH/UNT pairing — every UNH has a matching UNT, no nesting
    """

    def get_level(self) -> int:
        return 1

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        segments = context.get_parsed_segments()

        if not segments:
            errors.append(
                context.create_validation_error(1, "1.1.2", tr("File contains no valid segments."))
            )
            return errors

        # 1.1.2: Check that raw content ends with segment terminator
        raw_content = context.get_raw_content()
        if isinstance(raw_content, bytes):
            raw_content = raw_content.decode("latin-1", errors="replace")

        raw_content = raw_content.rstrip()
        if not raw_content.endswith("'"):
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.2",
                    tr("File does not end with the segment terminator (')."),
                )
            )

        # 1.1.3: UNB present and first
        first_tag = segments[0].get("tag") if segments else None
        if first_tag != "UNB":
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.3",
                    tr("File does not start with a UNB segment. First segment: {v2}").format(
                        v2=first_tag or "(leer)"
                    ),
                    "UNB",
                    0,
                )
            )

        # 1.1.4: UNZ present and last
        last_index = len(segments) - 1
        last_tag = segments[last_index].get("tag") if segments else None
        if last_tag != "UNZ":
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.4",
                    tr("File does not end with a UNZ segment. Last segment: {v2}").format(
                        v2=last_tag or "(leer)"
                    ),
                    "UNZ",
                    last_index,
                )
            )

        # 1.1.5: UNH/UNT pairing — no nesting
        errors.extend(self._check_unh_unt_pairing(context, segments))

        return errors

    def _check_unh_unt_pairing(
        self, context: ValidationContext, segments: list[dict[str, Any]]
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []
        inside_message = False
        unh_index: int | None = None
        unh_count = 0
        unt_count = 0

        for index, seg in enumerate(segments):
            tag = seg.get("tag")

            if tag == "UNH":
                unh_count += 1
                if inside_message:
                    errors.append(
                        context.create_validation_error(
                            1,
                            "1.1.5",
                            tr(
                                "UNH segment at position {index} without preceding UNT segment "
                                "(nested messages are not allowed)."
                            ).format(index=index),
                            "UNH",
                            index,
                        )
                    )
                inside_message = True
                unh_index = index

            if tag == "UNT":
                unt_count += 1
                if not inside_message:
                    errors.append(
                        context.create_validation_error(
                            1,
                            "1.1.5",
                            tr(
                                "UNT segment at position {index} without preceding UNH segment."
                            ).format(index=index),
                            "UNT",
                            index,
                        )
                    )
                inside_message = False
                unh_index = None

        if inside_message and unh_index is not None:
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.5",
                    tr("UNH segment at position {unh_index} has no matching UNT segment.").format(
                        unh_index=unh_index
                    ),
                    "UNH",
                    unh_index,
                )
            )

        if unh_count != unt_count and not errors:
            errors.append(
                context.create_validation_error(
                    1,
                    "1.1.5",
                    tr(
                        "Number of UNH segments ({unh_count}) does not match "
                        "number of UNT segments ({unt_count})."
                    ).format(unh_count=unh_count, unt_count=unt_count),
                )
            )

        return errors
