from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class NamContentRule(RuleInterface):
    """Rule 1.3.14 — NAM segment content validation (SLGA)."""

    def get_level(self) -> int:
        return 3

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        for msg in messages:
            if msg.get("type") != "SLGA":
                continue

            for seg_offset, seg in enumerate(msg.get("segments", [])):
                if seg.get("tag") != "NAM":
                    continue

                seg_index = msg["start"] + seg_offset

                # 1.3.14.1: Name 1 — max 30 chars
                name1 = ContentHelper.get_field(seg, 0)
                if name1 and len(name1) > 30:
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.14.1",
                            tr("NAM: Name 1 exceeds 30 characters (length: {n_name1}).").format(
                                n_name1=len(name1)
                            ),
                            "NAM",
                            seg_index,
                        )
                    )

                # 1.3.14.2: Name 4 (E-Mail) — if present, valid email, no umlauts
                name4 = ContentHelper.get_field(seg, 3)
                if name4 and not ContentHelper.is_valid_email(name4):
                    errors.append(
                        ValidationError.error(
                            3,
                            "1.3.14.2",
                            tr('NAM: E-mail address "{name4}" has an invalid format.').format(
                                name4=name4
                            ),
                            "NAM",
                            seg_index,
                        )
                    )

                break  # One NAM per SLGA

        return errors
