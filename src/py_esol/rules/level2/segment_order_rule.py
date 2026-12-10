from typing import Any, TypedDict

from py_esol.core.context import ValidationContext
from py_esol.core.error import ValidationError
from py_esol.i18n import tr
from py_esol.rules.base import RuleInterface
from py_esol.rules.level3.content_helper import ContentHelper


class _BlockOccurrenceConfig(TypedDict):
    mandatory: tuple[str, ...]
    max: dict[str, int]


class _GroupConfig(TypedDict):
    primary: tuple[str, ...]
    allowed: set[str]


class _InvBlock(TypedDict):
    tags: list[str]
    start: int


class SegmentOrderRule(RuleInterface):
    """
    Rules 1.2.1.1–1.2.1.5 — Segment order validation.

    1.2.1.1: SLGA segment order: FKT, REC, [UST], [SKO]*, GES+, NAM
    1.2.1.2: SLLA base segment order: FKT, REC, (INV block)*
    1.2.1.3: SLLA INV block order across all Sammelgruppenschlüssel A-S
    1.2.1.4: SLGA before SLLA for each group
    1.2.1.5: No mixed VK in file
    1.2.1.6: Segment occurrence per INV block — mandatory segments present,
             maximum counts respected (TA1 segment layout, sections 5.5.3.1
             and 5.5.3.x).
    """

    # Segments that may appear at most once per INV block and mandatory base
    # segments per TA1 5.5.3.1 (base segments) and 5.5.3.3 (service area B).
    _BASE_MAX = {"INV": 1, "URI": 1, "NAD": 1, "IMG": 1, "EVO": 1}
    _BASE_MANDATORY = ("NAD",)

    # Per service area group key: mandatory segments in an INV block and their
    # maximum counts as specified by TA1. TXT and MWS are specified as "0-1 per
    # EHE", so their maximum depends on the number of line item segments and
    # is omitted from this table.
    _BLOCK_OCCURRENCE: dict[str, _BlockOccurrenceConfig] = {
        "A": {"mandatory": ("MEH", "ZHI", "BES"), "max": {"ZHI": 1, "MEH": 1, "SKZ": 1, "BES": 1}},
        "B": {"mandatory": ("ZHE",), "max": {"ZHE": 1, "SKZ": 1, "BES": 1, "GZF": 1}},
        "C": {"mandatory": ("BES",), "max": {"BES": 1}},
        "F": {"mandatory": ("ZHB", "BES"), "max": {"ZHB": 1, "SKZ": 1, "BES": 1}},
        "G-N": {"mandatory": ("BES",), "max": {"SUT": 1, "ZUV": 1, "SKZ": 1, "BES": 1}},
        "Q": {"mandatory": ("BES",), "max": {"BES": 1}},
        "R": {"mandatory": ("BES",), "max": {"BES": 1}},
        "S": {"mandatory": ("BES",), "max": {"BES": 1}},
    }

    def __init__(self, _schema: Any | None = None) -> None:
        pass

    def get_level(self) -> int:
        return 2

    def validate(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        messages = context.get_messages()

        errors.extend(self._check_slga_before_slla(messages, context))
        errors.extend(self._check_no_mixed_vk(context))

        for msg_index, msg in enumerate(messages):
            if msg.get("type") == "SLGA":
                errors.extend(self._validate_slga_order(msg, msg_index, context))
            elif msg.get("type") == "SLLA":
                errors.extend(self._validate_slla_order(msg, msg_index, context))

        return errors

    def _validate_slga_order(
        self, msg: dict[str, Any], msg_index: int, context: ValidationContext
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []
        segments = msg.get("segments", [])
        tags = [s["tag"] for s in segments]

        inner_tags = tags[1:-1]  # Strip UNH and UNT

        pattern = [
            {"tag": "FKT", "optional": False, "repeatable": False},
            {"tag": "REC", "optional": False, "repeatable": False},
            {"tag": "UST", "optional": True, "repeatable": False},
            {"tag": "SKO", "optional": True, "repeatable": True},
            {"tag": "GES", "optional": False, "repeatable": True},
            {"tag": "NAM", "optional": False, "repeatable": False},
        ]

        # 1.2.1.6 — Segment occurrence counts in the SLGA message.
        # The loop below only validates ordering of present segments; missing
        # mandatory segments like NAM or GES must be checked explicitly
        # (TA1 section 5.5.2, SLGA segment layout).
        slga_counts: dict[str, int] = {}
        for t in inner_tags:
            slga_counts[t] = slga_counts.get(t, 0) + 1
        for t, min_count, max_count in (
            ("FKT", 1, 1),
            ("REC", 1, 1),
            ("UST", 0, 1),
            ("SKO", 0, 9),
            ("GES", 2, 9),
            ("NAM", 1, 1),
        ):
            actual_count = slga_counts.get(t, 0)
            if actual_count < min_count or actual_count > max_count:
                limit_desc = (
                    f"genau {min_count}-mal"
                    if min_count == max_count
                    else f"{min_count}- bis {max_count}-mal"
                )
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.1.6",
                        tr(
                            "SLGA message {refNr}: Segment {t} occurs {ist} times, "
                            "according to the segment layout {grenze}."
                        ).format(refNr=msg.get("refNr"), t=t, ist=actual_count, grenze=limit_desc),
                        t,
                        msg["start"],
                    )
                )

        pos = 0
        seen_count: dict[int, int] = {}

        for inner_idx, tag in enumerate(inner_tags):
            global_idx = msg["start"] + 1 + inner_idx
            matched = False
            search_pos = pos

            while search_pos < len(pattern):
                rule = pattern[search_pos]

                if tag == rule["tag"]:
                    matched = True
                    seen_count[search_pos] = seen_count.get(search_pos, 0) + 1
                    pos = search_pos
                    if not rule["repeatable"]:
                        pos += 1
                    break

                seen = seen_count.get(search_pos, 0)
                can_skip = rule["optional"] or (rule["repeatable"] and seen > 0)

                if can_skip:
                    search_pos += 1
                    continue

                break

            if not matched:
                if tag in ("FKT", "REC", "UST", "SKO", "GES", "NAM"):
                    errors.append(
                        context.create_validation_error(
                            2,
                            "1.2.1.1",
                            tr(
                                "SLGA message {refNr}: Segment {tag} in the wrong position "
                                "(position {global_idx}). Expected order: "
                                "FKT, REC, [UST], [SKO]*, GES+, NAM."
                            ).format(refNr=msg.get("refNr"), tag=tag, global_idx=global_idx),
                            tag,
                            global_idx,
                        )
                    )
                else:
                    errors.append(
                        context.create_validation_error(
                            2,
                            "1.2.1.1",
                            tr(
                                "SLGA message {refNr}: Unexpected segment {tag} "
                                "(position {global_idx}). Permitted in SLGA: "
                                "FKT, REC, UST, SKO, GES, NAM."
                            ).format(refNr=msg.get("refNr"), tag=tag, global_idx=global_idx),
                            tag,
                            global_idx,
                        )
                    )

        return errors

    def _validate_slla_order(
        self, msg: dict[str, Any], msg_index: int, context: ValidationContext
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []
        segments = msg.get("segments", [])
        tags = [s["tag"] for s in segments]
        inner_tags = tags[1:-1]

        if len(inner_tags) < 2:
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.2",
                    tr("SLLA message {refNr}: Too few segments.").format(refNr=msg.get("refNr")),
                    "SLLA",
                    msg["start"],
                )
            )
            return errors

        if not inner_tags or inner_tags[0] != "FKT":
            found_tag = inner_tags[0] if inner_tags else tr("(missing)")
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.2",
                    tr(
                        "SLLA message {refNr}: First payload segment must be FKT, "
                        "found: {found_tag}."
                    ).format(refNr=msg.get("refNr"), found_tag=found_tag),
                    found_tag,
                    msg["start"] + 1,
                )
            )

        if len(inner_tags) < 2 or inner_tags[1] != "REC":
            found_tag = inner_tags[1] if len(inner_tags) > 1 else tr("(missing)")
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.2",
                    tr(
                        "SLLA message {refNr}: Second payload segment must be REC, "
                        "found: {found_tag}."
                    ).format(refNr=msg.get("refNr"), found_tag=found_tag),
                    found_tag,
                    msg["start"] + 2,
                )
            )

        remaining = inner_tags[2:]
        remaining_start = msg["start"] + 3

        inv_blocks: list[_InvBlock] = []
        current_block: list[str] = []
        current_block_start = remaining_start

        for i, tag in enumerate(remaining):
            if tag == "INV" and current_block:
                inv_blocks.append({"tags": current_block, "start": current_block_start})
                current_block = [tag]
                current_block_start = remaining_start + i
            else:
                current_block.append(tag)

        if current_block:
            inv_blocks.append({"tags": current_block, "start": current_block_start})

        if not inv_blocks:
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.2",
                    tr("SLLA message {refNr}: No INV blocks found.").format(refNr=msg.get("refNr")),
                    "SLLA",
                    msg["start"],
                )
            )
            return errors

        if inv_blocks[0]["tags"][0] != "INV":
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.2",
                    tr("SLLA message {refNr}: INV expected after FKT+REC, found: {v2}.").format(
                        refNr=msg.get("refNr"), v2=inv_blocks[0]["tags"][0]
                    ),
                    inv_blocks[0]["tags"][0],
                    inv_blocks[0]["start"],
                )
            )

        for block_idx, block in enumerate(inv_blocks):
            errors.extend(
                self._validate_inv_block(
                    block["tags"],
                    block["start"],
                    msg.get("refNr", ""),
                    block_idx + 1,
                    context,
                )
            )

        return errors

    def _validate_inv_block(
        self,
        tags: list[str],
        global_start: int,
        msg_ref_nr: str,
        block_num: int,
        context: ValidationContext,
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []

        if not tags:
            return errors

        lb = ContentHelper.get_file_leistungsbereich(context.get_parsed_segments()) or "B"
        lb = lb.upper()
        lb_group = "G-N" if lb in ("G", "H", "I", "J", "K", "L", "M", "N") else lb

        # Configuration of allowed tags and primary service tags per billing group key
        group_config: dict[str, _GroupConfig] = {
            "A": {
                "primary": ("EHI", "HIL"),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "HIL",
                    "EHI",
                    "TXT",
                    "MWS",
                    "ZUH",
                    "MEH",
                    "ZHI",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "B": {
                "primary": ("EHE",),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "EHE",
                    "TXT",
                    "MWS",
                    "ZHE",
                    "DIA",
                    "SKZ",
                    "BES",
                    "GZF",
                },
            },
            "C": {
                "primary": ("EHK", "ESK"),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "ESK",
                    "EHK",
                    "TXT",
                    "ELP",
                    "ZHK",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "D": {
                "primary": ("EHH", "ESH"),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "ESH",
                    "EHH",
                    "TXT",
                    "ELP",
                    "ZHH",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "E": {
                "primary": ("EKT", "KTL"),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "KTL",
                    "EKT",
                    "TXT",
                    "MWS",
                    "ZUK",
                    "ZKT",
                    "SKZ",
                    "BES",
                },
            },
            "F": {
                "primary": ("EHB", "HEB", "HEL"),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "HEB",
                    "HEL",
                    "EHB",
                    "TXT",
                    "MWS",
                    "ZHB",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "G-N": {
                "primary": ("ENF",),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "ENF",
                    "SUT",
                    "TXT",
                    "MWS",
                    "ZUZ",
                    "ZUV",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "O": {
                "primary": ("ESP", "ERS"),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "ERS",
                    "ESP",
                    "TXT",
                    "ZZL",
                    "ZSP",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "P": {
                "primary": ("EGV",),
                "allowed": {"INV", "URI", "NAD", "IMG", "EVO", "EGV", "IBP", "TXT", "BES"},
            },
            "Q": {
                "primary": ("EHP",),
                "allowed": {"INV", "URI", "NAD", "IMG", "EVO", "EHP", "TXT", "DIA", "SKZ", "BES"},
            },
            "R": {
                "primary": ("AHK",),
                "allowed": {
                    "INV",
                    "URI",
                    "NAD",
                    "IMG",
                    "EVO",
                    "AHK",
                    "ASK",
                    "TXT",
                    "ZHK",
                    "DIA",
                    "SKZ",
                    "BES",
                },
            },
            "S": {
                "primary": ("EMP",),
                "allowed": {"INV", "URI", "NAD", "IMG", "EVO", "EMP", "TXT", "BES"},
            },
        }

        config = group_config.get(lb_group, group_config["B"])
        primary_tags = config["primary"]
        allowed_tags = config["allowed"]

        if tags[0] != "INV":
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.3",
                    tr(
                        "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                        "First segment must be INV, found: {v2}."
                    ).format(msg_ref_nr=msg_ref_nr, block_num=block_num, v2=tags[0]),
                    tags[0],
                    global_start,
                )
            )
            return errors

        # Check allowed tags in block
        for i, tag in enumerate(tags):
            global_idx = global_start + i
            if tag not in allowed_tags:
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.1.3",
                        tr(
                            "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                            "Segment {tag} is not permitted in service area '{lb}' "
                            "(position {global_idx})."
                        ).format(
                            msg_ref_nr=msg_ref_nr,
                            block_num=block_num,
                            tag=tag,
                            lb=lb,
                            global_idx=global_idx,
                        ),
                        tag,
                        global_idx,
                    )
                )

        # Check primary service segment presence
        if not any(pt in tags for pt in primary_tags):
            p_name = " oder ".join(primary_tags)
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.3",
                    tr(
                        "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                        "At least one {p_name} segment is required in service area '{lb}'."
                    ).format(msg_ref_nr=msg_ref_nr, block_num=block_num, p_name=p_name, lb=lb),
                    primary_tags[0],
                    global_start,
                )
            )

        # Check DIA requirement for B
        if lb_group == "B" and "DIA" not in tags:
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.3",
                    tr(
                        "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                        "At least one DIA segment is required."
                    ).format(msg_ref_nr=msg_ref_nr, block_num=block_num),
                    "DIA",
                    global_start,
                )
            )

        errors.extend(
            self._check_block_occurrence(
                tags, global_start, msg_ref_nr, block_num, lb, lb_group, context
            )
        )

        # Check terminator segment presence
        if tags[-1] not in ("BES", "GZF"):
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.3",
                    tr(
                        "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                        "Closing BES or GZF segment missing (found: {v2})."
                    ).format(msg_ref_nr=msg_ref_nr, block_num=block_num, v2=tags[-1]),
                    "BES",
                    global_start,
                )
            )

        return errors

    def _check_block_occurrence(
        self,
        tags: list[str],
        global_start: int,
        msg_ref_nr: str,
        block_num: int,
        lb: str,
        lb_group: str,
        context: ValidationContext,
    ) -> list[ValidationError]:
        """Rule 1.2.1.6 — Segment occurrence counts per INV block.

        Validates against TA1 segment layouts: mandatory segments and maximum
        occurrences. Service areas D, E, O, and P do not have a dedicated table
        here, so only base segment rules apply.
        """
        errors: list[ValidationError] = []
        counts: dict[str, int] = {}
        for t in tags:
            counts[t] = counts.get(t, 0) + 1

        occurrence = self._BLOCK_OCCURRENCE.get(lb_group)
        mandatory_tags = tuple(self._BASE_MANDATORY) + (
            tuple(occurrence["mandatory"]) if occurrence is not None else ()
        )
        max_limits = dict(self._BASE_MAX)
        if occurrence is not None:
            max_limits.update(occurrence["max"])

        for tag in mandatory_tags:
            if counts.get(tag, 0) == 0:
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.1.6",
                        tr(
                            "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                            "Mandatory segment {tag} missing (service area '{lb}')."
                        ).format(msg_ref_nr=msg_ref_nr, block_num=block_num, tag=tag, lb=lb),
                        tag,
                        global_start,
                    )
                )

        for tag, max_limit in sorted(max_limits.items()):
            actual_count = counts.get(tag, 0)
            if actual_count > max_limit:
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.1.6",
                        tr(
                            "SLLA message {msg_ref_nr}, INV block #{block_num}: "
                            "Segment {tag} occurs {ist} times, at most {grenze} times permitted "
                            "(service area '{lb}')."
                        ).format(
                            msg_ref_nr=msg_ref_nr,
                            block_num=block_num,
                            tag=tag,
                            ist=actual_count,
                            grenze=max_limit,
                            lb=lb,
                        ),
                        tag,
                        global_start,
                    )
                )

        # BES and GZF are mutually exclusive: regular billing and supplementary
        # claims end with BES, whereas co-payment claims end with GZF. Having
        # both would double-count co-payments.
        if counts.get("BES", 0) and counts.get("GZF", 0):
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.6",
                    tr(
                        "SLLA message {msg_ref_nr}, INV block #{block_num}: BES and GZF are both "
                        "in the block. The billing case closes either with BES "
                        "(processing code 01, 02, 04, 10) or with GZF (03)."
                    ).format(msg_ref_nr=msg_ref_nr, block_num=block_num),
                    "GZF",
                    global_start,
                )
            )

        return errors

    def _check_slga_before_slla(
        self, messages: list[dict[str, Any]], context: ValidationContext
    ) -> list[ValidationError]:
        errors: list[ValidationError] = []
        seen_slga = False

        for msg in messages:
            if msg.get("type") == "SLGA":
                seen_slga = True
            elif msg.get("type") == "SLLA" and not seen_slga:
                errors.append(
                    context.create_validation_error(
                        2,
                        "1.2.1.4",
                        tr(
                            "SLLA message {refNr} appears before an SLGA message. "
                            "The SLGA message must precede its SLLA messages."
                        ).format(refNr=msg.get("refNr")),
                        "SLLA",
                        msg["start"],
                    )
                )

        return errors

    def _check_no_mixed_vk(self, context: ValidationContext) -> list[ValidationError]:
        errors: list[ValidationError] = []
        fkt_segments = context.find_all_segments("FKT")
        vks: dict[str, list[int]] = {}

        for index, seg in fkt_segments.items():
            vk = context.get_field_value(seg, 0)
            if vk:
                if vk not in vks:
                    vks[vk] = []
                vks[vk].append(index)

        if len(vks) > 1:
            found = ", ".join(vks.keys())
            errors.append(
                context.create_validation_error(
                    2,
                    "1.2.1.5",
                    tr(
                        "Different processing codes found in one file: {found}. "
                        "All FKT processing codes within a file must be identical."
                    ).format(found=found),
                    "FKT",
                )
            )

        return errors
