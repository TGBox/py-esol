"""Export dialog for anonymization.

Shown before every report and every export: the user decides each time whether
to anonymize and which field groups to include. Defaults come from
anonymizer.FIELD_GROUPS (insured person and physician enabled, all others off).

Intentionally a dialog rather than a persistent setting: what data may leave
depends on the recipient (an internal ticket differs from a file sent to a
vendor).
"""

from __future__ import annotations

import contextlib
import tkinter as tk
from tkinter import ttk
from typing import Any, cast

from py_esol import theme as theme_manager
from py_esol.core import anonymizer
from py_esol.i18n import tr


class AnonymizationDialog(tk.Toplevel):
    """Prompts for the anonymization scope.

    Result after closing is stored in `.ergebnis`:
      None       — cancelled, nothing should be exported
      set()      — export without anonymization (plain text)
      {"..."}    — selected field groups
    """

    def __init__(
        self, parent: tk.Misc, titel: str, zweck: str, vorbelegung: set[str] | None = None
    ) -> None:
        super().__init__(parent)
        self.title(titel)
        self.resizable(False, False)
        top = parent if isinstance(parent, tk.Wm) else parent.winfo_toplevel()
        if isinstance(top, tk.Wm):
            self.transient(top)

        theme_manager.apply_theme(self)

        self.ergebnis: set[str] | None = None
        self._vars: dict[str, tk.BooleanVar] = {}

        defaults = anonymizer.default_groups() if vorbelegung is None else set(vorbelegung)

        frame = ttk.Frame(self, padding=15)
        frame.pack(fill="both", expand=True)

        ttk.Label(
            frame, text=zweck, font=("Segoe UI", 10, "bold"), wraplength=560, justify="left"
        ).pack(anchor="w", pady=(0, 10))

        self.var_aktiv = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            frame,
            text=tr("Anonymise data"),
            variable=self.var_aktiv,
            command=self._toggle_groups,
        ).pack(anchor="w", pady=(0, 8))

        self.gruppen_rahmen = ttk.LabelFrame(frame, text=tr(" What will be replaced "), padding=10)
        self.gruppen_rahmen.pack(fill="x")

        for name, group in anonymizer.FIELD_GROUPS.items():
            var = tk.BooleanVar(value=name in defaults)
            self._vars[name] = var

            row = ttk.Frame(self.gruppen_rahmen)
            row.pack(fill="x", pady=(0, 6))

            ttk.Checkbutton(
                row,
                text=group["label"],
                variable=var,
                width=34,
            ).pack(anchor="w")
            ttk.Label(
                row,
                text=group["felder"],
                font=("Consolas", 8),
                wraplength=520,
                justify="left",
            ).pack(anchor="w", padx=(24, 0))
            if group.get("hinweis"):
                ttk.Label(
                    row,
                    text=group["hinweis"],
                    font=("Segoe UI", 8),
                    wraplength=520,
                    justify="left",
                ).pack(anchor="w", padx=(24, 0))

        ttk.Label(
            frame,
            text=tr(
                "Pseudonyms are stable within this export — several records of the same person "
                "remain assignable. They are not valid across exports."
            ),
            font=("Segoe UI", 8),
            wraplength=560,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        button_bar = ttk.Frame(frame)
        button_bar.pack(fill="x", pady=(12, 0))
        ttk.Button(button_bar, text=tr("Cancel"), command=self._cancel).pack(side="right")
        ttk.Button(button_bar, text=tr("Export"), command=self._confirm).pack(
            side="right", padx=(0, 6)
        )

        self._toggle_groups()

        # Set modal grab only after building widgets — calling grab_set before
        # the window is mapped fails on some windowing systems.
        with contextlib.suppress(tk.TclError):
            self.grab_set()

    def _toggle_groups(self) -> None:
        """Field groups are only selectable when anonymization is active."""
        state = "normal" if self.var_aktiv.get() else "disabled"
        for child in self.gruppen_rahmen.winfo_children():
            for grandchild in child.winfo_children():
                with contextlib.suppress(tk.TclError):
                    cast(Any, grandchild).configure(state=state)

    def _confirm(self) -> None:
        if not self.var_aktiv.get():
            self.ergebnis = set()
        else:
            self.ergebnis = {name for name, var in self._vars.items() if var.get()}
        self.destroy()

    def _cancel(self) -> None:
        self.ergebnis = None
        self.destroy()


def ask_anonymization(
    parent: tk.Misc, titel: str, zweck: str, vorbelegung: set[str] | None = None
) -> set[str] | None:
    """Display the dialog and wait for the user's decision.

    Returns the same value as AnonymizationDialog.ergebnis: None if cancelled,
    otherwise the selected field groups (empty set = plain text).
    """
    dialog = AnonymizationDialog(parent, titel, zweck, vorbelegung)
    parent.wait_window(dialog)
    return dialog.ergebnis
