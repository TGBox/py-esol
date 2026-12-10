from pathlib import Path

import pytest

from py_esol.core.correction import (
    generate_correction_esol,
    generate_correction_file,
)
from py_esol.core.validator import EsolValidator


def test_vk02_granular_position_and_price_edit(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+100,00+100,00+0,00'",
            "GES+31+100,00+100,00+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "ZHE+110178400+906716934+20250528+3+EN1+04+++++1++1110++0+1+2'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "DIA+F98.9'",
            "BES+100,00+20,00+10,00+10,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )

    orig_file = tmp_path / "orig_esol_vk02.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Modify position: change price from 100,00 to 120,00 and quantity to 2
    record_mods = {
        "00001": {
            "tarifkennzeichen": "00501",
            "zuzahlungskennzeichen": "3",
            "positions": [
                {
                    "tag": "EHE",
                    "code": "59702",
                    "tarif_kz": "00501",
                    "datum": "20260115",
                    "anzahl": 2.0,
                    "einzelbetrag": 120.00,
                    "zuzahlung": 12.00,
                }
            ],
        }
    }

    res_file = generate_correction_file(
        orig_file,
        target_vk="02",
        selected_record_nr_list=["00001"],
        new_rec_nr="05200",
        new_rec_date="20260325",
        record_modifications=record_mods,
    )

    assert res_file.exists()
    content = res_file.read_text(encoding="iso-8859-1")

    # Check FKT changed to VK 02
    assert "FKT+02+" in content

    # Check URI segment inserted (record number unchanged from original)
    assert "URI+123456789+51:1+20260122+00001'" in content

    # Check modified EHE segment: 2 * 120.00 = 240.00 total gross,
    # 2 * 12.00 = 24.00 total co-payment
    assert "EHE+26:00501+59702+2,00+120,00+20260115+12,00'" in content

    # Check recalculated BES segment: Gross 240.00, Total co-pay 34.00,
    # Pct co-pay 24.00, Flat co-pay 10.00
    assert "BES+240,00+34,00+24,00+10,00'" in content

    # Check recalculated GES segment: Status 31 invoice amount 206.00,
    # Gross 240.00, Co-payment 34.00
    assert "GES+31+206,00+240,00+34,00'" in content

    # Validate generated file syntax and rules
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK02 file, got errors: {res.get_errors()}"


def test_vk02_add_and_delete_positions(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+100,00+100,00+0,00'",
            "GES+31+100,00+100,00+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "ZHE+110178400+906716934+20250528+3+EN1+04+++++1++1110++0+1+2'",
            "EHE+26:00501+59702+1,00+50,00+20260115+5,00'",
            "DIA+F98.9'",
            "BES+50,00+15,00+5,00+10,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )

    orig_file = tmp_path / "orig_esol_add_del.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Add second position. It must be an EHE: the file is in service area B
    # (remedies, UNB field "Leistungsbereich"), where Annex 1 segment structure
    # only permits EHE as the item segment. Previously an ENF (service area G-N)
    # stood here; that was invalid but went unnoticed because level 2 findings
    # were lost (see validation_context).
    record_mods = {
        "00001": {
            "positions": [
                {
                    "tag": "EHE",
                    "code": "59702",
                    "tarif_kz": "00501",
                    "datum": "20260115",
                    "anzahl": 1.0,
                    "einzelbetrag": 50.00,
                    "zuzahlung": 5.00,
                },
                {
                    "tag": "EHE",
                    "code": "29901",
                    "tarif_kz": "00501",
                    "datum": "20260115",
                    "anzahl": 1.0,
                    "einzelbetrag": 30.00,
                    "zuzahlung": 3.00,
                },
            ]
        }
    }

    res_file = generate_correction_file(
        orig_file,
        target_vk="02",
        selected_record_nr_list=["00001"],
        record_modifications=record_mods,
    )

    content = res_file.read_text(encoding="iso-8859-1")

    # Verify both positions exist
    assert "EHE+26:00501+59702+" in content
    assert "EHE+26:00501+29901+" in content

    # Total gross: 50 + 30 = 80.00. Total co-payment: 5 + 3 + 10 = 18.00.
    # Pct co-pay: 8.00. Flat co-pay: 10.00
    assert "BES+80,00+18,00+8,00+10,00'" in content

    # Validate whole file
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK02 file, got errors: {res.get_errors()}"


def test_vk02_segment_order_and_deleted_positions(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+480512931+107436557+20260819:1330+00400+B+SL05+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+02++480512931+103724272+103724272+480512931'",
            "REC+400:0+20260819+1'",
            "GES+00+696,35+773,82+77,47'",
            "GES+11+696,35+773,82+77,47'",
            "NAM+Praxis fuer Ergotherapie und N+++info@ergotherapie-rom.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+02++480512931+103724272+103724272'",
            "REC+400:0+20260819+1'",
            "INV+D952924656+10000+1+00122'",
            "URI+480512931+105:122+20260505+122'",
            "NAD+Schneider+Britta+19690930'",
            "EHE+26:00502+54145+6,00+18,98+20251204+1,90'",
            "EHE+26:00502+54145+6,00+18,98+20251218+1,90'",
            "EHE+26:00502+59741+1,00+1,20+20251113+0,00'",
            "EHE+26:00502+54503+1,00+47,69+20251204+4,77'",
            "ZHE+243203100+512378658+20251113+2+PS3+05+++++1++1000++0+1+3'",
            "DIA+F33.1'",
            "BES+276,64+28,57+18,57+10,00'",
            "UNT+000014+00002'",
            "UNZ+000002+00400'",
        ]
    )

    orig_file = tmp_path / "orig_esol_order.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Keep only 2 positions (59741 and 54503 modified to 98.59)
    record_mods = {
        "00122": {
            "tarifkennzeichen": "00502",
            "zuzahlungskennzeichen": "2",
            "positions": [
                {
                    "tag": "EHE",
                    "code": "59741",
                    "tarif_kz": "00502",
                    "datum": "20251204",
                    "anzahl": 1.0,
                    "einzelbetrag": 1.20,
                    "zuzahlung": 0.00,
                },
                {
                    "tag": "EHE",
                    "code": "54503",
                    "tarif_kz": "00502",
                    "datum": "20251204",
                    "anzahl": 1.0,
                    "einzelbetrag": 98.59,
                    "zuzahlung": 0.00,
                },
            ],
        }
    }

    res_file = generate_correction_file(
        orig_file,
        target_vk="02",
        selected_record_nr_list=["00122"],
        record_modifications=record_mods,
    )

    content = res_file.read_text(encoding="iso-8859-1")
    lines = [line.strip() for line in content.splitlines() if line.strip()]

    # Verify original deleted 54145 position is NOT in output
    assert "54145" not in content

    # Verify EHE segments are in exact EDIFACT position order (after NAD, before ZHE and DIA)
    nad_idx = next(i for i, line in enumerate(lines) if line.startswith("NAD+"))
    ehe1_idx = next(i for i, line in enumerate(lines) if "59741" in line)
    ehe2_idx = next(i for i, line in enumerate(lines) if "54503" in line)
    zhe_idx = next(i for i, line in enumerate(lines) if line.startswith("ZHE+"))
    dia_idx = next(i for i, line in enumerate(lines) if line.startswith("DIA+"))
    bes_idx = next(i for i, line in enumerate(lines) if line.startswith("BES+"))

    assert nad_idx < ehe1_idx < ehe2_idx < zhe_idx < dia_idx < bes_idx

    # Check recalculated sums: 1.20 + 98.59 = 99.79 gross. Co-payment = 10.00 flat. Net = 89.79
    assert "BES+99,79+10,00+0,00+10,00'" in content
    assert "GES+00+89,79+99,79+10,00'" in content

    # Validate file
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK02 file, got errors: {res.get_errors()}"


def test_vk02_copayment_flat_rate_toggle(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+480512931+107436557+20260819:1330+00400+B+SL05+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+02++480512931+103724272+103724272+480512931'",
            "REC+400:0+20260819+1'",
            "GES+00+100,00+100,00+0,00'",
            "GES+11+100,00+100,00+0,00'",
            "NAM+Praxis fuer Ergotherapie und N+++info@ergotherapie-rom.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+02++480512931+103724272+103724272'",
            "REC+400:0+20260819+1'",
            "INV+D952924656+10000+1+00122'",
            "URI+480512931+105:122+20260505+122'",
            "NAD+Schneider+Britta+19690930'",
            "EHE+26:00502+59741+1,00+100,00+20251204+0,00'",
            "ZHE+243203100+512378658+20251113+2+PS3+05+++++1++1000++0+1+3'",
            "DIA+F33.1'",
            "BES+100,00+10,00+0,00+10,00'",
            "UNT+000011+00002'",
            "UNZ+000002+00400'",
        ]
    )

    orig_file = tmp_path / "orig_esol_pausch.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Set zuzahlung_pausch to 0.0 (patient already paid 10 EUR flat rate)
    record_mods = {
        "00122": {
            "tarifkennzeichen": "00502",
            "zuzahlungskennzeichen": "2",
            "zuzahlung_pausch": 0.0,
            "positions": [
                {
                    "tag": "EHE",
                    "code": "59741",
                    "tarif_kz": "00502",
                    "datum": "20251204",
                    "anzahl": 1.0,
                    "einzelbetrag": 100.00,
                    "zuzahlung": 0.00,
                }
            ],
        }
    }

    res_file = generate_correction_file(
        orig_file,
        target_vk="02",
        selected_record_nr_list=["00122"],
        record_modifications=record_mods,
    )

    content = res_file.read_text(encoding="iso-8859-1")

    # When 10 EUR flat rate is 0.0, total co-payment is 0.00, net is 100.00
    assert "BES+100,00+0,00+0,00+0,00'" in content
    assert "GES+00+100,00+100,00+0,00'" in content

    # Validate file
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK02 file, got errors: {res.get_errors()}"


def test_dialog_rec_nr_and_german_date_moved_to_second_dialog(tmp_path: Path):
    import tkinter as tk

    from py_esol.gui.correction_dialog import CorrectionSelectionDialog
    from py_esol.gui.vkz_correction_editor import VKZCorrectionEditorDialog

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception as e:
        pytest.skip(f"Tkinter environment not available: {e}")

    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+100,00+100,00+0,00'",
            "NAM+Praxis+++info@praxis.de'",
            "UNT+000006+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+31000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "ZHE+110178400+906716934+20250528+3+EN1+04+++++1++1110++0+1+2'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "BES+100,00+20,00+10,00+10,00'",
            "UNT+000009+00002'",
            "UNZ+000002+00118'",
        ]
    )

    orig_file = tmp_path / "test_dialog_move.esol"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    try:
        # 1. Verify First Dialog no longer has rec_nr_entry and rec_date_entry
        dlg1 = CorrectionSelectionDialog(root, str(orig_file))
        assert not hasattr(dlg1, "rec_nr_entry")
        assert not hasattr(dlg1, "rec_date_entry")
        dlg1.destroy()

        # 2. Verify Second Dialog has entry_rec_nr and entry_rec_date in German format (DD.MM.YYYY)
        dlg2 = VKZCorrectionEditorDialog(
            parent=root,
            file_path=str(orig_file),
            selected_record_nr_list=["00001"],
            target_vk="03",
        )
        assert hasattr(dlg2, "entry_rec_nr")
        assert hasattr(dlg2, "entry_rec_date")

        # German date format display
        raw_date_displayed = dlg2.entry_rec_date.get()
        assert "." in raw_date_displayed
        parts = raw_date_displayed.split(".")
        assert len(parts) == 3
        assert len(parts[0]) == 2 and len(parts[1]) == 2 and len(parts[2]) == 4

        # Edit date in German format: 15.09.2026
        dlg2.entry_rec_date.delete(0, "end")
        dlg2.entry_rec_date.insert(0, "15.09.2026")
        assert dlg2.get_current_rec_date_iso() == "20260915"

        # Edit invoice number
        dlg2.entry_rec_nr.delete(0, "end")
        dlg2.entry_rec_nr.insert(0, "RE9999Z")
        assert dlg2.get_current_rec_nr() == "RE9999Z"

        dlg2.destroy()
    finally:
        root.destroy()


# ------------------------------------------- VKZ 03: Total gross amount 0,00


def _vk03_source() -> str:
    """A record with actual co-payment — otherwise gross zeroing is invisible."""
    return "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+845,20+950,10+104,90'",
            "GES+11+845,20+950,10+104,90'",
            "NAM+Ergo Praxis+++info@ergo.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+11000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "ZHE+243203100+565059558+20260116+3+PS3+03+++++1++1000++0+1+3'",
            "EHE+26:00501+54105+10,00+94,89+20260122+9,49'",
            "EHE+26:00501+59702+1,00+1,20+20260116+0,00'",
            "DIA+F98.9'",
            "BES+950,10+104,90+94,90+10,00'",
            "UNT+000012+00002'",
            "UNZ+000002+00118'",
        ]
    )


def _segments(text: str, tag: str) -> list:
    return [s for s in text.replace("\r\n", "\n").split("\n") if s.startswith(tag + "+")]


def test_vk03_zeroes_total_gross_amount(tmp_path: Path):
    """
    Total gross amount is 0,00 for a co-payment claim (rule 1.3.13.5). On
    22.09.2026 this was experimentally omitted — the payer rejected the file
    with error code 30209. Invoice amount and GZF are unaffected.
    """
    updated = generate_correction_esol(_vk03_source(), target_vk="03")

    for ges in _segments(updated, "GES"):
        fields = ges.rstrip("'").split("+")
        assert fields[3] == "0,00", f"Total gross amount not zeroed: {ges}"
        # Invoice amount remains the co-payment
        assert fields[2] == "104,90"

    # BES is replaced by GZF
    assert _segments(updated, "BES") == []
    assert _segments(updated, "GZF") == ["GZF+104,90+94,90+10,00'"]


def test_vk03_bes_is_always_replaced_by_gzf(tmp_path: Path):
    """
    BES is not kept. Both obvious alternatives corrupt the figures and are
    therefore ruled out:

      BES alongside GZF -> co-payment counted twice (rule 1.3.13.6)
      BES instead of GZF -> GZF missing, required for VK 03 (rule 1.3.12.1)
    """
    updated = generate_correction_esol(_vk03_source(), target_vk="03")
    assert _segments(updated, "BES") == []
    assert len(_segments(updated, "GZF")) == 1


def test_vk03_violates_no_rule(tmp_path: Path):
    """
    The file must pass full validation (including 1.3.13.5) — in particular,
    the co-payment totals must reconcile (1.3.13.6).
    """
    updated = generate_correction_esol(_vk03_source(), target_vk="03")

    validator = EsolValidator()
    validator.register_default_rules()
    result = validator.validate_string(updated)

    assert result.is_valid(), [str(e) for e in result.get_errors()]


def test_vk03_positions_remain_unchanged(tmp_path: Path):
    """
    The EHE lines keep their unit amounts — only the 'Zero prices' button
    zeroes those.
    """
    expected = [
        "EHE+26:00501+54105+10,00+94,89+20260122+9,49'",
        "EHE+26:00501+59702+1,00+1,20+20260116+0,00'",
    ]
    updated = generate_correction_esol(_vk03_source(), target_vk="03")
    assert _segments(updated, "EHE") == expected


def test_vk03_segment_count_matches(tmp_path: Path):
    """
    The message's UNT counter must match the segments actually written,
    otherwise the billing center rejects the file.
    """
    updated = generate_correction_esol(_vk03_source(), target_vk="03")
    lines = [line for line in updated.replace("\r\n", "\n").split("\n") if line.strip()]

    # Segments of the second message: from its UNH through its UNT
    start = next(i for i, line in enumerate(lines) if line.startswith("UNH+00002"))
    end = next(i for i, line in enumerate(lines) if i > start and line.startswith("UNT+"))
    actual = end - start + 1

    counted = int(lines[end].rstrip("'").split("+")[1])
    assert counted == actual, f"UNT says {counted}, counted {actual}"


def test_vk03_via_generate_correction_file(tmp_path: Path):
    source = tmp_path / "ESOL_VK03"
    source.write_text(_vk03_source(), encoding="iso-8859-1")

    generated = generate_correction_file(
        input_path=source, output_path=tmp_path / "out", target_vk="03"
    ).read_text(encoding="iso-8859-1")

    assert {s.rstrip("'").split("+")[3] for s in _segments(generated, "GES")} == {"0,00"}


def test_other_vkz_without_gzf_conversion(tmp_path: Path):
    """
    Conversion to GZF applies explicitly only to VKZ 03. For 02, 04, and 10
    the BES segment stays in place.
    """
    for vk in ("02", "04", "10"):
        updated = generate_correction_esol(_vk03_source(), target_vk=vk)
        assert _segments(updated, "GZF") == [], f"VKZ {vk} has a GZF segment"
        assert _segments(updated, "BES"), f"VKZ {vk} has no BES segment"
