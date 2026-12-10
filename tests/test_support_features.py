import tkinter as tk
from pathlib import Path
from unittest.mock import patch

import pytest

from py_esol.core.support import (
    generate_html_report,
    generate_ticket_summary,
    parse_esol_tree_nodes,
    translate_error,
)
from py_esol.gui import main_window as main
from py_esol.gui.muster13_preview import Muster13PreviewFrame
from py_esol.gui.recipe_tree import RecipeTreeFrame
from py_esol.gui.record_dashboard import RecordDashboardFrame


def test_support_helper_error_translation():
    t1 = translate_error("R_IK_01: Prüfziffer Institutionskennzeichen ungültig")
    assert "Institution code (IK)" in t1["title"]
    assert "typo" in t1["action"]

    t2 = translate_error("R_GES_01: Abweichung im GES-Segment")
    assert "Total mismatch" in t2["title"]

    t3 = translate_error("Unbekannter Fehler 99")
    assert "Validation error" in t3["title"]


def test_support_helper_ticket_summary():
    records = [
        {
            "belegnr": "00001",
            "nachname": "Muster",
            "vorname": "Max",
            "brutto": 100.0,
            "total_zuzahlung": 20.0,
        }
    ]
    summary = generate_ticket_summary("test.esol", ["R_IK_01: IK ungültig"], records)

    assert "ESOL SUPPORT TICKET REPORT" in summary
    assert "test.esol" in summary
    assert "Muster, Max" in summary
    assert "100,00 €" in summary
    assert "R_IK_01" in summary


def test_support_helper_html_report():
    records = [
        {
            "belegnr": "00001",
            "nachname": "Muster",
            "vorname": "Max",
            "brutto": 100.0,
            "total_zuzahlung": 20.0,
        }
    ]
    html_doc = generate_html_report("test.esol", ["R_IK_01: IK ungültig"], records)

    assert "<!DOCTYPE html>" in html_doc
    assert "test.esol" in html_doc
    assert "Muster, Max" in html_doc
    assert "INVALID" in html_doc


def test_support_helper_tree_nodes():
    raw_esol = "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+100,00+100,00+0,00'",
            "INV+A123456789+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "BES+100,00+20,00+10,00+10,00'",
            "UNT+000009+00001'",
            "UNZ+000001+00118'",
        ]
    )

    nodes = parse_esol_tree_nodes(raw_esol)
    assert len(nodes) > 0

    # INV blocks sit underneath their message node (UNH) -> search recursively
    inv_node = _find_node(nodes, "INV")
    assert inv_node is not None
    assert "00001" in inv_node["details"]

    # NAD, services (grouped EHE), BES
    child_tags = [c["tag"] for c in inv_node["children"]]
    assert child_tags == ["NAD", "LEISTUNGEN", "BES"]

    # All node IDs must be unique (Treeview iids)
    ids = []
    _collect_ids(nodes, ids)
    assert len(ids) == len(set(ids))


def _find_node(nodes, tag):
    """Recursively find the first node with the given tag."""
    for n in nodes:
        if n.get("tag") == tag:
            return n
        found = _find_node(n.get("children") or [], tag)
        if found:
            return found
    return None


def _collect_ids(nodes, out):
    for n in nodes:
        out.append(n["id"])
        _collect_ids(n.get("children") or [], out)


def test_tree_nodes_prescription_plain_text():
    """ZHE must appear as an expandable plain-text node with prescription data."""
    raw_esol = "\n".join(
        [
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+54103+1,00+75,91+20260115+0,00'",
            "EHE+26:00501+54103+1,00+75,91+20260122+0,00'",
            "ZHE+242325300+963752734+20260110+3+EN1+03+++++1++1100++0+1+3'",
            "DIA+F91.9+Störung des Sozialverhaltens'",
            "BES+151,82+10,00+0,00+10,00'",
            "UNT+000010+00002'",
        ]
    )

    nodes = parse_esol_tree_nodes(raw_esol)
    inv = _find_node(nodes, "INV")
    assert inv is not None

    zhe = _find_node([inv], "ZHE")
    assert zhe is not None
    assert "10.01.2026" in zhe["details"]
    assert "242325300" in zhe["details"]

    fields = {c["label"]: c["details"] for c in zhe["children"]}
    assert fields["Prescription date"] == "10.01.2026"
    assert fields["Practice site number (BSNR)"] == "242325300"
    assert fields["Lifetime physician number (LANR)"] == "963752734"
    assert fields["Leading symptoms"].startswith("1100 — a, b")
    assert "Therapiebericht verordnet" in fields["Therapy report"]

    # Diagnoses with description
    dia = _find_node([inv], "DIA")
    assert dia is not None
    assert "F91.9" in dia["details"]

    # Same service on two dates -> one group with two dates
    services = _find_node([inv], "LEISTUNGEN")
    assert services is not None
    assert len(services["children"]) == 1
    assert services["children"][0]["details"].startswith("2×")
    assert len(services["children"][0]["children"]) == 2


def test_gui_support_components():
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")

    try:
        records = [
            {
                "belegnr": "00001",
                "nachname": "Muster",
                "vorname": "Max",
                "versichertennummer": "A123456789",
                "tarifkennzeichen": "00501",
                "zuzahlungskennzeichen": "3",
                "brutto": 100.0,
                "zuzahlung_proz": 10.0,
                "zuzahlung_pausch": 10.0,
                "total_zuzahlung": 20.0,
                "positions": [
                    {
                        "tag": "EHE",
                        "code": "59702",
                        "datum": "20260115",
                        "anzahl": 1.0,
                        "einzelbetrag": 100.0,
                        "gesamtbetrag": 100.0,
                        "zuzahlung": 10.0,
                    }
                ],
            }
        ]
        errors = ["R_IK_01 in Beleg 00001"]

        # 1. RecordDashboardFrame
        dash = RecordDashboardFrame(root)
        dash.load_data(records, errors)
        assert dash.lbl_kpi_count.cget("text") == "1"
        assert "100,00" in dash.lbl_kpi_gross.cget("text")
        dash.destroy()

        # 2. RecipeTreeFrame
        raw_esol = "UNB+UNOC:3+'\nINV+A123456789+31000+1+00001'\nBES+100,00+20,00+10,00+10,00'"
        tree_frame = RecipeTreeFrame(root)
        tree_frame.load_tree(raw_esol)
        tree_frame.focus_record("00001")
        tree_frame.destroy()

        # 3. Muster13PreviewFrame
        m13 = Muster13PreviewFrame(root)
        m13.load_record(records[0], errors)
        assert m13.lbl_name.cget("text") == "Muster, Max"
        assert "100,00" in m13.lbl_gross.cget("text")
        m13.destroy()

    finally:
        root.destroy()


def test_main_gui_support_notebook_integration(tmp_path: Path, dialog_log):
    try:
        app = main.EsolValidatorGUI()
        app.withdraw()
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")

    try:
        assert hasattr(app, "main_notebook")
        assert hasattr(app, "dashboard_view")
        assert hasattr(app, "recipe_tree_view")
        assert hasattr(app, "muster13_view")

        orig_esol = "\n".join(
            [
                "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
                "UNH+00001+SLGA:21:0:0'",
                "FKT+01++123456789+101777502+101777502+123456789'",
                "REC+51:0+20260122+1'",
                "GES+00+100,00+100,00+0,00'",
                "INV+A123456789+31000+1+00001'",
                "NAD+Muster+Max+19900101'",
                "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
                "BES+100,00+20,00+10,00+10,00'",
                "UNT+000009+00001'",
                "UNZ+000001+00118'",
            ]
        )
        test_file = tmp_path / "test_main_support.esol"
        test_file.write_text(orig_esol, encoding="iso-8859-1")

        app._populate_support_tabs(str(test_file), ["R_IK_01 in Beleg 00001"])

        assert len(app.last_records_summary) == 1
        assert app.last_records_summary[0]["belegnr"] == "00001"
        assert app.muster13_view.lbl_name.cget("text") == "Muster, Max"

        # Test ticket summary copy — explicitly without anonymization so plain
        # text can be verified. Otherwise export prompts for scope via dialog;
        # the anonymized path has its own tests in tests/test_anonymizer.py.
        with patch.object(app, "clipboard_append") as mock_clip:
            app._copy_ticket_summary(groups=set())
            mock_clip.assert_called_once()
            args = mock_clip.call_args[0][0]
            assert "SUPPORT TICKET REPORT" in args
            assert "Muster, Max" in args

        # The success notification is expected behavior, but must not block
        # the test run — the conftest fixture intercepts it.
        assert dialog_log.was_called("showinfo")

    finally:
        app.destroy()
