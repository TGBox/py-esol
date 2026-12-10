"""ESOL prescription tree viewer — hierarchical plain-text view of the EDIFACT structure.

Displays (UNB -> message -> prescription/record -> prescription data / diagnoses / services)
with practical descriptions, formatted values, and schema field names.
"""

import tkinter as tk
from tkinter import ttk
from typing import Any

from py_esol.core.support import parse_esol_tree_nodes
from py_esol.i18n import tr

# Automatically expand nodes up to this depth on load
_AUTO_OPEN_DEPTH = 1


class RecipeTreeFrame(ttk.Frame):
    """Plain-text prescription tree for structured inspection of all EDIFACT segments."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, padding=10)

        self.tree_nodes: list[dict[str, Any]] = []
        # Flat index: iid -> {node, parent, depth}
        self._index: dict[str, dict[str, Any]] = {}

        self._setup_ui()

    # ------------------------------------------------------------------ UI

    def _setup_ui(self) -> None:
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 10))

        ttk.Button(bar, text=tr("➕ Expand all"), command=self._expand_all).pack(
            side="left", padx=2
        )
        ttk.Button(bar, text=tr("➖ Collapse all"), command=self._collapse_all).pack(
            side="left", padx=2
        )
        ttk.Button(bar, text=tr("📋 Prescriptions"), command=self._show_prescriptions).pack(
            side="left", padx=(10, 2)
        )

        ttk.Label(bar, text=tr(" Filter:")).pack(side="left", padx=(15, 5))
        self.search_entry = ttk.Entry(bar, width=28)
        self.search_entry.pack(side="left", padx=5)
        self.search_entry.bind("<KeyRelease>", lambda e: self._filter_tree())

        ttk.Button(bar, text="✖", width=3, command=self._clear_filter).pack(side="left")

        self.lbl_status = ttk.Label(bar, text="", font=("Segoe UI", 8))
        self.lbl_status.pack(side="right", padx=5)

        cols = ("details", "raw")
        self.tree = ttk.Treeview(self, columns=cols, selectmode="browse")

        self.tree.heading("#0", text=tr("Structure / segment (plain text)"))
        self.tree.heading("details", text=tr("Contents in plain text"))
        self.tree.heading("raw", text=tr("Raw segment (EDIFACT)"))

        self.tree.column("#0", width=340, anchor="w", stretch=False)
        self.tree.column("details", width=520, anchor="w", stretch=True)
        self.tree.column("raw", width=280, anchor="w", stretch=False)

        sb_y = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        sb_x = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=sb_y.set, xscrollcommand=sb_x.set)

        sb_y.pack(side="right", fill="y")
        sb_x.pack(side="bottom", fill="x")
        self.tree.pack(side="left", fill="both", expand=True)

    # ------------------------------------------------------------------ Load

    def load_tree(self, raw_content: str) -> None:
        """Parse raw ESOL content and populate the tree view."""
        self._clear_filter_entry()
        self.tree_nodes = parse_esol_tree_nodes(raw_content)
        self._rebuild()

    def _rebuild(self, hits_only: set[str] | None = None) -> None:
        """Rebuild the Treeview. hits_only=None shows the complete tree."""
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._index.clear()

        for node in self.tree_nodes:
            self._insert_node("", node, 0, hits_only)

        count = len(self._index)
        if hits_only is None:
            self.lbl_status.config(text=tr("{anzahl} nodes").format(anzahl=count))
        else:
            self.lbl_status.config(text=tr("{anzahl} hits").format(anzahl=count))

    def _insert_node(
        self, parent_iid: str, node: dict[str, Any], depth: int, hits_only: set[str] | None
    ) -> str | None:
        """Recursively insert a node and its children.

        When hits_only is set, only nodes that matched or have matching
        descendants are inserted.
        """
        iid = node["id"]
        if hits_only is not None and iid not in hits_only:
            return None

        self.tree.insert(
            parent_iid,
            "end",
            iid=iid,
            text=node.get("label", ""),
            values=(node.get("details", ""), node.get("raw", "")),
            open=(hits_only is not None) or depth < _AUTO_OPEN_DEPTH,
        )
        self._index[iid] = {"node": node, "parent": parent_iid, "depth": depth}

        for child in node.get("children", []) or []:
            self._insert_node(iid, child, depth + 1, hits_only)

        return iid

    # ----------------------------------------------------------------- Focus

    def focus_record(self, record_nr: str) -> None:
        """Locate the record node matching belegnr, expand it, and select it."""
        if not record_nr:
            return

        hit = self._find_record_iid(self.tree_nodes, str(record_nr))
        if not hit:
            return

        # If currently filtered, restore the full tree first
        if not self.tree.exists(hit):
            self._clear_filter_entry()
            self._rebuild()
            if not self.tree.exists(hit):
                return

        parent = self.tree.parent(hit)
        while parent:
            self.tree.item(parent, open=True)
            parent = self.tree.parent(parent)

        self.tree.item(hit, open=True)
        self.tree.selection_set(hit)
        self.tree.see(hit)

    def _find_record_iid(self, nodes: list[dict[str, Any]], record_nr: str) -> str | None:
        for node in nodes:
            if node.get("tag") == "INV":
                details = str(node.get("details", ""))
                label = str(node.get("label", ""))
                if record_nr in details or record_nr in label:
                    return node["id"]
            found = self._find_record_iid(node.get("children", []) or [], record_nr)
            if found:
                return found
        return None

    # --------------------------------------------------------------- Actions

    def _expand_all(self) -> None:
        for iid in self._index:
            if self.tree.exists(iid):
                self.tree.item(iid, open=True)

    def _collapse_all(self) -> None:
        for iid in self._index:
            if self.tree.exists(iid):
                self.tree.item(iid, open=False)

    def _show_prescriptions(self) -> None:
        """Expand all records down to their prescription data segments."""
        for iid, meta in self._index.items():
            if not self.tree.exists(iid):
                continue
            node = meta["node"]
            tag = node.get("tag", "")
            is_open = meta["depth"] < 1 or tag in (
                "INV",
                "ZHE",
                "ZHI",
                "ZHK",
                "ZHH",
                "ZKT",
                "ZHB",
                "ZSP",
            )
            self.tree.item(iid, open=is_open)

    def _clear_filter_entry(self) -> None:
        self.search_entry.delete(0, tk.END)

    def _clear_filter(self) -> None:
        self._clear_filter_entry()
        self._rebuild()

    # ---------------------------------------------------------------- Filter

    def _filter_tree(self) -> None:
        term = self.search_entry.get().strip().lower()
        if not term:
            self._rebuild()
            return

        hits: set[str] = set()
        for node in self.tree_nodes:
            self._collect_matches(node, term, hits)

        self._rebuild(hits_only=hits)

    def _collect_matches(self, node: dict[str, Any], term: str, hits: set[str]) -> bool:
        """Collect nodes matching term along with ancestor paths and matched subtrees."""
        self_match = (
            term
            in " ".join(
                [
                    str(node.get("label", "")),
                    str(node.get("details", "")),
                    str(node.get("raw", "")),
                ]
            ).lower()
        )

        child_matched = False
        for child in node.get("children", []) or []:
            if self._collect_matches(child, term, hits):
                child_matched = True

        if self_match:
            self._mark_subtree(node, hits)
        if self_match or child_matched:
            hits.add(node["id"])
            return True
        return False

    def _mark_subtree(self, node: dict[str, Any], hits: set[str]) -> None:
        hits.add(node["id"])
        for child in node.get("children", []) or []:
            self._mark_subtree(child, hits)
