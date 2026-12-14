"""Central CLI subcommand dispatcher and GUI launcher for py-esol."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

from py_esol.i18n import tr


def build_subcommand_argv(subcommand: str, *args: str) -> list[str]:
    """Build subprocess argv for invoking an internal CLI subcommand.

    In a PyInstaller frozen executable, ``sys.executable`` is the bundle itself
    and receives ``subcommand`` as ``argv[1]``. In normal Python environments,
    ``python -m py_esol <subcommand>`` is used.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, subcommand, *args]
    return [sys.executable, "-m", "py_esol", subcommand, *args]


def build_gui_argv() -> list[str]:
    """Build subprocess argv for restarting the desktop GUI."""
    if getattr(sys, "frozen", False):
        return [sys.executable]
    return [sys.executable, "-m", "py_esol"]


def build_gui_restart_env(base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Build the subprocess environment for restarting the desktop GUI.

    Args:
        base_env: Optional environment mapping to copy instead of ``os.environ``.

    Returns:
        Sanitized environment dictionary for launching an independent GUI process.
    """
    env = dict(os.environ if base_env is None else base_env)
    # Drop any inherited language override so the newly persisted config takes effect.
    env.pop("PYESOL_LANG", None)

    if getattr(sys, "frozen", False):
        # Tell PyInstaller 6.9+ to unpack a fresh _MEI* folder instead of reusing
        # the exiting parent's temporary directory, and clear stale Tcl/Tk paths.
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        meipass = getattr(sys, "_MEIPASS", None)
        if isinstance(meipass, str) and meipass:
            try:
                meipass_path = Path(meipass).resolve()
            except OSError:
                meipass_path = None
            if meipass_path is not None:
                for var in ("TCL_LIBRARY", "TK_LIBRARY"):
                    raw = env.get(var)
                    if not raw:
                        continue
                    try:
                        if Path(raw).resolve().is_relative_to(meipass_path):
                            env.pop(var, None)
                    except OSError:
                        pass

    return env


def main() -> None:
    """Dispatch CLI subcommands or launch the Tkinter GUI when no subcommand is given."""
    if len(sys.argv) <= 1:
        from py_esol.gui.main_window import EsolValidatorGUI

        app = EsolValidatorGUI()
        app.mainloop()
        return

    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    target = sys.argv[1]
    sys.argv.pop(1)
    # Show "py-esol <subcommand>" in argparse usage/error lines instead of "__main__.py".
    sys.argv[0] = f"py-esol {target}"

    if target in ("validate", "validate.py") or "validate" in target and "batch" not in target:
        from py_esol.cli import validate

        validate.main()
    elif target in ("batch-validate", "batch_validate", "batch_validate.py"):
        from py_esol.cli import batch_validate

        batch_validate.main()
    elif target in ("convert", "convert-encoding") or "convert" in target:
        from py_esol.cli import convert_encoding

        convert_encoding.main()
    elif target in ("generate-auf", "generate_auf") or "generate_auf" in target:
        from py_esol.cli import generate_auf

        generate_auf.main()
    elif target in ("merge-ehe", "ehe_zusammenfassen") or "ehe_zusammenfassen" in target:
        from py_esol.cli import merge_ehe

        merge_ehe.main()
    elif (
        target in ("generate-correction", "generate_correction") or "generate_correction" in target
    ):
        from py_esol.cli import generate_correction

        generate_correction.main()
    elif target in ("check-auf", "auftragssatz", "pruefe_auftragssatz") or "auftragssatz" in target:
        from py_esol.cli import check_auf

        check_auf.main()
    elif target in ("anonymize", "anonymisiere_esol") or "anonym" in target:
        from py_esol.cli import anonymize

        anonymize.main()
    else:
        print(
            tr("Unknown CLI script: {target_script}").format(target_script=target),
            file=sys.stderr,
        )
        sys.exit(1)
