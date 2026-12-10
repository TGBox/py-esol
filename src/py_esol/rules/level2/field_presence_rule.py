from typing import List, Optional, Dict, Any

from py_esol.schema.schema import SchemaFactory
from py_esol.rules.base import RuleInterface
from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr


class FieldPresenceRule(RuleInterface):
    """
    Regeln 1.2.2.3 und 1.2.2.8 — Vorkommen der Felder eines Segmentes.

    1.2.2.3: Jedes Muss-Feld (M) muss vorhanden und gefüllt sein. Kann-Felder
             am Segmentende dürfen fehlen.
    1.2.2.8: Ein Segment darf nicht mehr Felder enthalten, als die Technische
             Anlage 1 für dieses Segment vorsieht. Kapitel 6.2 der Anlage
             verlangt die Syntaxprüfung "innerhalb eines Segmentes ... in Bezug
             auf Typ, Länge und Vorkommen" — ein überzähliges Feld ist eine
             Verletzung des Vorkommens und führt zur Abweisung der Datei.
             Praktisch ist es der Fall, in dem ein '+' zu viel geschrieben oder
             ein Feld aus einem anderen Leistungsbereich mitgeschleppt wurde.
    """

    def __init__(self, schema: Optional[Any] = None):
        if schema is None:
            self.schema = SchemaFactory.create()
        else:
            self.schema = schema

    def get_stufe(self) -> int:
        return 2

    def validate(self, context) -> List:
        errors = []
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
                        tr("Unbekanntes Segment \"{tag}\" an Position {index}.").format(tag=tag, index=index),
                        tag or "",
                        f"{index}",
                    )
                )
                continue

            errors.extend(self._check_presence(seg, definition, index, context))

        return errors

    def _check_presence(
        self, seg: Dict[str, Any], definition: Any, seg_index: int, context: Any
    ) -> List:
        errors = []
        tag = seg.get("tag", "")
        fields = seg.get("fields", [])

        # 1.2.2.8 — überzählige Felder
        erwartet = definition.field_count()
        if len(fields) > erwartet:
            zusatz = [f for f in fields[erwartet:]]
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.2.8",
                    tr(
                        "{tag}-Segment an Position {seg_index}: {n_fields} Felder, die "
                        "Technische Anlage 1 sieht {erwartet} vor. Überzählig: {liste}."
                    ).format(tag=tag, seg_index=seg_index, n_fields=len(fields), erwartet=erwartet, liste=", ".join(f'"{f}"' for f in zusatz)),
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
                            "{tag}-Segment an Position {seg_index}: Pflichtfeld \"{name}\" (Feld "
                            "{i}) fehlt."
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
                            "{tag}-Segment an Position {seg_index}: Pflichtfeld \"{name}\" (Feld "
                            "{i}) ist leer."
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
                                    "{tag}-Segment an Position {seg_index}: Pflicht-Unterfeld \"{name}\" in "
                                    "\"{name2}\" (Feld {i}.{sub_idx}) ist leer."
                                ).format(tag=tag, seg_index=seg_index, name=sub_def.get("name"), name2=field_def.get("name"), i=i, sub_idx=sub_idx),
                                tag,
                                seg_index,
                            )
                        )

        return errors

    def _get_message_type_for_segment(
        self, seg_index: int, messages: List[Dict[str, Any]]
    ) -> Optional[str]:
        for msg in messages:
            if msg["start"] <= seg_index <= msg["end"]:
                return msg.get("type")
        return None