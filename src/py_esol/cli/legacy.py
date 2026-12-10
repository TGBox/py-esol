"""Backward-compatible aliases for the German CLI options used up to v1.1.0.

Scripts, shortcuts, and scheduled jobs written against v1.1.0 still pass the old
German option names (for example ``--stufe=4``). They are translated to the new
English names here, with a deprecation notice on stderr, so existing
integrations keep working. The aliases will be removed in a future major release.
"""

from __future__ import annotations

import sys

from py_esol.i18n import tr

LEGACY_OPTIONS: dict[str, str] = {
    "--stufe": "--level",
    "--belege": "--records",
    "--mengendifferenz": "--quantity-diff",
    "--zuzahlungskennzeichen": "--copayment-indicator",
    "--gruppen": "--groups",
    "--alle": "--all",
    "--ohne-begleitdatei": "--no-companion",
}


def translate_legacy_args(argv: list[str]) -> list[str]:
    """Return *argv* with deprecated German option names replaced by English ones.

    Both ``--stufe 4`` and ``--stufe=4`` forms are supported. Arguments after a
    literal ``--`` separator are left untouched.
    """
    result: list[str] = []
    passthrough = False
    for arg in argv:
        if passthrough or not arg.startswith("--"):
            result.append(arg)
            continue
        if arg == "--":
            passthrough = True
            result.append(arg)
            continue
        name, sep, value = arg.partition("=")
        new_name = LEGACY_OPTIONS.get(name)
        if new_name is None:
            result.append(arg)
            continue
        print(
            tr("Note: option {old} is deprecated, use {new} instead.").format(
                old=name, new=new_name
            ),
            file=sys.stderr,
        )
        result.append(f"{new_name}{sep}{value}")
    return result

