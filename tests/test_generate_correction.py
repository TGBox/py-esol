from pathlib import Path

from py_esol.core.correction import (
    generate_correction_file,
    parse_esol_records_summary,
)
from py_esol.core.validator import EsolValidator


def test_generate_vk03_copayment_claim(tmp_path: Path):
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
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00+10,00+0,00+10,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )

    orig_file = tmp_path / "orig_esol.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    res_file = generate_correction_file(
        orig_file, target_vk="03", new_rec_nr="05100", new_rec_date="20260325"
    )

    assert res_file.exists()
    content = res_file.read_text(encoding="iso-8859-1")

    # Check FKT changed to VK 03
    assert "FKT+03+" in content
    # Check new REC number is composite 05100:0 and appears twice
    assert content.count("REC+05100:0+20260325+1'") == 2
    # URI: record number remains as in original ('00001'); single invoice
    # number in the composite is derived from the record number ('1')
    assert "URI+123456789+51:1+20260122+00001'" in content
    # Check ZHE co-payment indicator changed to '2'
    assert "+2+EN1+04+" in content
    # Check GZF segment replaced BES segment
    assert "GZF+20,00+10,00+10,00'" in content

    # Check UNB and UNZ interchange reference updated to new invoice number (05100)
    assert "+05100+B+" in content
    assert "UNZ+000002+05100'" in content

    # Validate generated file with EsolValidator
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK03 file, got errors: {res.get_errors()}"


def test_generate_vk04_correction_invoice(tmp_path: Path):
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
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+0,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )

    orig_file = tmp_path / "orig_esol_vk04.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    res_file = generate_correction_file(
        orig_file, target_vk="04", new_rec_nr="05100", new_rec_date="20260325"
    )

    assert res_file.exists()
    content = res_file.read_text(encoding="iso-8859-1")

    # Check FKT changed to VK 04
    assert "FKT+04+" in content
    # Check URI segment inserted (record number unchanged from original)
    assert "URI+123456789+51:1+20260122+00001'" in content
    # Check BES segment preserved
    assert "BES+100,00'" in content

    # Validate generated file with EsolValidator
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK04 file, got errors: {res.get_errors()}"


def test_generate_vk10_readmission_blank_prescription(tmp_path: Path):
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
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+0,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )

    orig_file = tmp_path / "orig_esol_vk10.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    res_file = generate_correction_file(
        orig_file, target_vk="10", new_rec_nr="05100", new_rec_date="20260325"
    )

    assert res_file.exists()
    content = res_file.read_text(encoding="iso-8859-1")

    # Check FKT changed to VK 10
    assert "FKT+10+" in content
    # Check URI segment inserted (record number unchanged from original)
    assert "URI+123456789+51:1+20260122+00001'" in content

    # Validate generated file with EsolValidator
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK10 file, got errors: {res.get_errors()}"


def test_parse_records_summary_and_selective_filtering(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+123456789+661430035+20260323:1040+00118+B+SL030179S03+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++123456789+101777502+101777502+123456789'",
            "REC+51:0+20260122+1'",
            "GES+00+200,00+200,00+0,00'",
            "GES+31+200,00+200,00+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++123456789+101777502+101777502'",
            "REC+51:0+20260122+1'",
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Anna+19850101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00+10,00+10,00+0,00'",
            "INV+A987654321+30000+1+00002'",
            "NAD+Schmidt+Peter+19700505'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00+10,00+10,00+0,00'",
            "UNT+000016+00002'",
            "UNZ+000002+00118'",
        ]
    )

    records = parse_esol_records_summary(orig_esol)
    assert len(records) == 2
    assert records[0]["belegnr"] == "00001"
    assert records[0]["versichertennummer"] == "A123456789"
    assert records[0]["nachname"] == "Muster"
    assert records[1]["belegnr"] == "00002"
    assert records[1]["versichertennummer"] == "A987654321"
    assert records[1]["nachname"] == "Schmidt"

    # Test filtering: generate VK 03 only for record 00002
    orig_file = tmp_path / "multi_record.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    res_file = generate_correction_file(
        orig_file,
        target_vk="03",
        selected_record_nr_list=["00002"],
        new_rec_nr="05100",
    )

    content = res_file.read_text(encoding="iso-8859-1")
    assert "00002" in content
    assert "NAD+Muster" not in content
    assert "URI+123456789+51:2+20260122+00002'" in content

    validator = EsolValidator()
    validator.register_default_rules()
    res_vk03 = validator.validate_string(content)
    assert res_vk03.is_valid(), (
        f"Expected valid VK03 filtered file, got errors: {res_vk03.get_errors()}"
    )

    # Test filtering for VK 02 (subsequent claim) with only 1 record selected
    res_file_vk02 = generate_correction_file(
        orig_file,
        target_vk="02",
        selected_record_nr_list=["00002"],
        new_rec_nr="05100",
    )
    content_vk02 = res_file_vk02.read_text(encoding="iso-8859-1")
    res_vk02 = validator.validate_string(content_vk02)
    assert res_vk02.is_valid(), (
        f"Expected valid VK02 filtered file, got errors: {res_vk02.get_errors()}"
    )


def test_unb_header_month_update(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+480512931+661430035+20260623:1812+00256+B+SL051293S06+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++480512931+101777502+101777502+480512931'",
            "REC+51:0+20260122+1'",
            "GES+00+100,00+100,00+0,00'",
            "UNT+000005+00001'",
            "UNZ+000001+00256'",
        ]
    )

    orig_file = tmp_path / "orig_unb_month.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Pass August 2026 date: 20260813
    res_file = generate_correction_file(
        orig_file, target_vk="03", new_rec_nr="08130", new_rec_date="20260813"
    )

    content = res_file.read_text(encoding="iso-8859-1")
    first_line = content.splitlines()[0]

    # Verify UNB logical filename month suffix is updated from S06 to S08
    assert "SL051293S08" in first_line
    # Verify UNB creation date is updated to 20260813
    assert "+20260813:" in first_line
    # Verify UNB and UNZ interchange reference updated to 08130
    assert "+08130+B+" in first_line
    assert "UNZ+000001+08130'" in content


def test_generate_vk03_composite_rec_300_0(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+441481776+107299005+20260813:1140+00197+B+SL148177S08+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++441481776+107299005+107299005+441481776'",
            "REC+300:0+20260813+1'",
            "GES+00+100,00+100,00+0,00'",
            "GES+31+100,00+100,00+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++441481776+107299005+107299005'",
            "REC+300:0+20260813+1'",
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00+10,00+0,00+10,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00197'",
        ]
    )

    orig_file = tmp_path / "orig_rec_300.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Generate VK 03 with new_rec_nr="300"
    res_file = generate_correction_file(
        orig_file, target_vk="03", new_rec_nr="300", new_rec_date="20260813"
    )
    content = res_file.read_text(encoding="iso-8859-1")

    # Verify REC+300:0+20260813+1' appears twice in the generated file
    assert content.count("REC+300:0+20260813+1'") == 2, (
        f"Expected REC+300:0+20260813+1' to appear twice, got:\n{content}"
    )

    # Verify URI segment contains composite original invoice number 300:1 and the
    # unchanged record number 00001 (leading zeroes are preserved)
    assert "URI+441481776+300:1+20260813+00001'" in content

    # Verify UNB and UNZ use zero-padded interchange reference 00300
    assert "+00300+B+" in content.splitlines()[0]
    assert "UNZ+000002+00300'" in content

    # Validate generated file
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK03 file, got errors: {res.get_errors()}"


def test_ges_segments_omit_empty_statuses(tmp_path: Path):
    # Input has GES+00, GES+11, GES+51
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+441481776+107299005+20260813:1140+00197+B+SL148177S08+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++441481776+107299005+107299005+441481776'",
            "REC+300:0+20260813+1'",
            "GES+00+205,72+205,72+0,00'",
            "GES+11+0,00+0,00+0,00'",
            "GES+51+205,72+205,72+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000008+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++441481776+107299005+107299005'",
            "REC+300:0+20260813+1'",
            "INV+A123456789+50000+1+00001'",  # Insured status 50000 -> pensioner (status 51)
            "NAD+Muster+Anna+19500101'",
            "EHE+26:00501+59702+1,00+205,72+20260115+20,57'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+205,72+20,57+0,00+20,57'",
            "UNT+000010+00002'",
            "UNZ+000002+00197'",
        ]
    )

    orig_file = tmp_path / "orig_ges_test.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    res_file = generate_correction_file(
        orig_file, target_vk="03", new_rec_nr="300", new_rec_date="20260813"
    )
    content = res_file.read_text(encoding="iso-8859-1")

    # GES+00 and GES+51 must be present
    assert "GES+00+" in content
    assert "GES+51+" in content

    # GES+11 must NOT be present since there are no status 11 patients
    assert "GES+11+" not in content

    # Validate file structure & content
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), (
        f"Expected valid VK03 file without empty GES+11 line, got errors: {res.get_errors()}"
    )


def test_uri_user_example_99_128(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+441481776+107299005+20260614:1140+00099+B+SL148177S06+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++441481776+107299005+107299005+441481776'",
            "REC+99:0+20260614+1'",
            "GES+00+205,72+205,72+0,00'",
            "GES+51+205,72+205,72+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++441481776+107299005+107299005'",
            "REC+99:0+20260614+1'",
            "INV+A123456789+50000+1+00128'",  # Record number 00128
            "NAD+Muster+Anna+19500101'",
            "EHE+26:00501+59702+1,00+205,72+20260115+20,57'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+205,72+20,57+0,00+20,57'",
            "UNT+000010+00002'",
            "UNZ+000002+00099'",
        ]
    )

    orig_file = tmp_path / "orig_99_128.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    res_file = generate_correction_file(
        orig_file, target_vk="03", new_rec_nr="99", new_rec_date="20260813"
    )
    content = res_file.read_text(encoding="iso-8859-1")

    # Verify URI line is URI+441481776+99:128+20260614+00128'
    assert "URI+441481776+99:128+20260614+00128'" in content, (
        f"URI segment mismatch, got:\n{content}"
    )

    # Validate file
    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), f"Expected valid VK03 file, got errors: {res.get_errors()}"


def test_custom_copayment_indicator(tmp_path: Path):
    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+441481776+107299005+20260614:1140+00099+B+SL148177S06+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++441481776+107299005+107299005+441481776'",
            "REC+99:0+20260614+1'",
            "GES+00+205,72+205,72+0,00'",
            "GES+51+205,72+205,72+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++441481776+107299005+107299005'",
            "REC+99:0+20260614+1'",
            "INV+A123456789+50000+1+00128'",
            "NAD+Muster+Anna+19500101'",
            "EHE+26:00501+59702+1,00+205,72+20260115+20,57'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+3'",
            "DIA+F98.9'",
            "BES+205,72+20,57+0,00+20,57'",
            "UNT+000010+00002'",
            "UNZ+000002+00099'",
        ]
    )

    orig_file = tmp_path / "orig_zkz.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Verify that the globally set indicator lands in ZHE.
    # Use VKZ 02 here: for a co-payment claim (VKZ 03), the same combination —
    # "co-payment exempt" on a record carrying 20.57 EUR co-payment — is
    # self-contradictory and rejected. That is tested right below.
    res_file = generate_correction_file(
        orig_file,
        target_vk="02",
        new_rec_nr="99",
        new_rec_date="20260813",
        copayment_indicator="1",
    )
    content = res_file.read_text(encoding="iso-8859-1")

    # Verify ZHE field 3 is set to '1'
    assert "+1+EN1+04+" in content, f"Expected ZHE co-payment indicator '1', got:\n{content}"


def test_vk03_rejects_missing_statutory_copayment(tmp_path: Path):
    """
    Same file as above, but as a co-payment claim: the record carries 20.57 EUR
    co-payment, while the globally set indicator says "no statutory co-payment"
    (0). In that case no co-payment was ever deducted and nothing can be
    claimed — the file must not be generated.

    With indicator "1" (co-payment exempt) the claim is valid: Annex 1
    section 7.4.2.2 explicitly lists this case.
    """
    import pytest

    orig_esol = "\n".join(
        [
            "UNB+UNOC:3+441481776+107299005+20260614:1140+00099+B+SL148177S06+2'",
            "UNH+00001+SLGA:21:0:0'",
            "FKT+01++441481776+107299005+107299005+441481776'",
            "REC+99:0+20260614+1'",
            "GES+00+205,72+205,72+0,00'",
            "GES+51+205,72+205,72+0,00'",
            "NAM+Physio Praxis+++info@physio.de'",
            "UNT+000007+00001'",
            "UNH+00002+SLLA:21:0:0'",
            "FKT+01++441481776+107299005+107299005'",
            "REC+99:0+20260614+1'",
            "INV+A123456789+50000+1+00128'",
            "NAD+Muster+Anna+19500101'",
            "EHE+26:00501+59702+1,00+205,72+20260115+20,57'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+3'",
            "DIA+F98.9'",
            "BES+205,72+20,57+0,00+20,57'",
            "UNT+000010+00002'",
            "UNZ+000002+00099'",
        ]
    )
    orig_file = tmp_path / "orig_zkz_vk03.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    with pytest.raises(ValueError, match="No record is left for a co-payment claim"):
        generate_correction_file(
            orig_file, target_vk="03", new_rec_nr="99", copayment_indicator="0"
        )


def test_output_filename_formatting(tmp_path: Path):
    orig_esol = (
        "UNB+UNOC:3+123+456+20260101:1000+00001+B+SL123456S01+2'\n"
        "UNH+1+SLGA:21:0:0'\nUNT+2+1'\nUNZ+1+00001'\n"
    )
    orig_file = tmp_path / "original.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    # Pass new_rec_nr="300"
    res_file = generate_correction_file(orig_file, target_vk="03", new_rec_nr="300")
    assert res_file.name == "ESOL0300"

    # Pass new_rec_nr="191"
    res_file2 = generate_correction_file(orig_file, target_vk="03", new_rec_nr="191")
    assert res_file2.name == "ESOL0191"

    # Pass composite new_rec_nr="300:0"
    res_file3 = generate_correction_file(orig_file, target_vk="03", new_rec_nr="300:0")
    assert res_file3.name == "ESOL0300"


def test_read_esol_file_text_umlauts(tmp_path: Path):
    from py_esol.core.correction import read_esol_file_text

    text_with_umlauts = (
        "NAD+Böckmann+Joris+20211207'\nNAD+Faßbender+Finjas+20230218'\nNAD+Tömmers+Hailey+20190903'"
    )

    # 1. Test ISO-8859-1 encoding
    iso_file = tmp_path / "iso.txt"
    iso_file.write_text(text_with_umlauts, encoding="iso-8859-1")
    iso_read = read_esol_file_text(iso_file)
    assert "Böckmann" in iso_read
    assert "Faßbender" in iso_read
    assert "Tömmers" in iso_read

    # 2. Test UTF-8 encoding
    utf8_file = tmp_path / "utf8.txt"
    utf8_file.write_text(text_with_umlauts, encoding="utf-8")
    utf8_read = read_esol_file_text(utf8_file)
    assert "Böckmann" in utf8_read
    assert "Faßbender" in utf8_read
    assert "Tömmers" in utf8_read


def test_read_esol_file_text_acute_from_iso_8859_1(tmp_path: Path):
    """D´Andrea: Byte 0xB4 is acute accent in ISO-8859-1 (in ISO-8859-15 it would be Ž)."""
    from py_esol.core.correction import read_esol_file_text

    file_path = tmp_path / "ESOL0156"
    file_path.write_bytes(b"NAD+D\xb4Andrea+Heide+19500101'")
    assert "D\u00b4Andrea" in read_esol_file_text(file_path)


def test_generate_correction_file_with_out_dir(tmp_path: Path):
    orig_esol = (
        "UNB+UNOC:3+441481776+107299005+20260813:1526+00300+B+SL148177S08+2'\n"
        "UNH+00001+SLGA:21:0:0'\n"
        "FKT+01++441481776+107299005+107299005+441481776'\n"
        "REC+300:0+20260813+1'\n"
        "GES+00+205,72+0,00+205,72'\n"
        "UNT+000005+00001'\n"
        "UNZ+000001+00300'\n"
    )
    orig_file = tmp_path / "ESOL0300"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")

    custom_out_dir = tmp_path / "custom_out"
    res_file = generate_correction_file(orig_file, target_vk="03", out_dir=custom_out_dir)

    assert res_file.exists()
    assert res_file.parent == custom_out_dir
    assert res_file.name == "ESOL0300_VK03"


def test_parse_esol_records_summary_tariff_indicator_vs_diagnosis_group():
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
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "DIA+F98.9'",
            "BES+100,00+10,00+0,00+10,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )

    records = parse_esol_records_summary(orig_esol)
    assert len(records) == 1
    record = records[0]
    assert record.get("diagnosegruppe") == "EN1"
    # Tariff indicator from EHE should be "00501", NOT "EN1"
    assert record.get("tarifkennzeichen") == "00501"

    # EHE position checks: code should be billing item number ("59702"), datum should be "20260115"
    assert len(record["positions"]) == 1
    pos = record["positions"][0]
    assert pos["code"] == "59702"
    assert pos["datum"] == "20260115"
    assert pos["abr_code"] == "26"


def test_format_date_german():
    from py_esol.core.correction import format_date_german

    assert format_date_german("19690930") == "30.09.1969"
    assert format_date_german("20260115") == "15.01.2026"
    assert format_date_german("01.01.1990") == "01.01.1990"
    assert format_date_german("") == ""
    assert format_date_german(None) == ""


def test_next_free_esol_number(tmp_path: Path):
    from py_esol.core.correction import next_free_esol_number

    source_dir = tmp_path / "in"
    target_dir = tmp_path / "out"
    source_dir.mkdir()
    target_dir.mkdir()
    for name in ("ESOL0253", "ESOL0255_VK03", "ESOL0255.auf", "validation_report.txt"):
        (source_dir / name).write_text("x")
    (target_dir / "ESOL0300").write_text("x")

    assert next_free_esol_number(source_dir) == "256"
    assert next_free_esol_number(source_dir, target_dir) == "301"
    assert next_free_esol_number(source_dir, None, tmp_path / "missing") == "256"
    assert next_free_esol_number(tmp_path / "missing") == "1"

    # Filename is zero-padded when writing, REC remains without leading zeroes
    orig = tmp_path / "ESOL0255"
    orig.write_text(
        "UNB+UNOC:3+441481776+107299005+20260813:1526+00255+B+SL148177S08+2'\n"
        "UNH+00001+SLGA:21:0:0'\n"
        "FKT+01++441481776+107299005+107299005+441481776'\n"
        "REC+255:0+20260813+1'\n"
        "GES+00+205,72+0,00+205,72'\n"
        "UNT+000005+00001'\n"
        "UNZ+000001+00255'\n",
        encoding="iso-8859-1",
    )
    res = generate_correction_file(
        orig,
        target_vk="03",
        new_rec_nr=next_free_esol_number(source_dir, target_dir),
        out_dir=target_dir,
    )
    assert res.name == "ESOL0301"
    assert "REC+301:0+" in res.read_text(encoding="iso-8859-1")


def _vk03_orig(tmp_path: Path) -> Path:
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
            "INV+A123456789+30000+1+00001'",
            "NAD+Muster+Max+19900101'",
            "EHE+26:00501+59702+1,00+100,00+20260115+10,00'",
            "ZHE+110178400+906716934+20250528+0+EN1+04+++++1++1110++0+1+2'",
            "DIA+F98.9'",
            "BES+100,00+10,00+0,00+10,00'",
            "UNT+000010+00002'",
            "UNZ+000002+00118'",
        ]
    )
    orig_file = tmp_path / "orig_esol.txt"
    orig_file.write_text(orig_esol, encoding="iso-8859-1")
    return orig_file


def test_vk03_total_gross_amount_is_zero(tmp_path: Path):
    """Rule 1.3.13.5 / payer error code 30209: for VKZ 03, GES has 0,00 as
    total gross amount — in the 00 line AND in every status line.
    Rejected on 05.10.2026 (file 2209) because the gross amount remained."""
    res_file = generate_correction_file(
        _vk03_orig(tmp_path), target_vk="03", new_rec_nr="05100", new_rec_date="20260325"
    )
    content = res_file.read_text(encoding="iso-8859-1")

    ges_segs = [s for s in content.replace("\n", "").split("'") if s.startswith("GES+")]
    assert ges_segs == ["GES+00+20,00+0,00+20,00", "GES+31+20,00+0,00+20,00"]
    # Positions keep their actual prices
    assert "EHE+26:00501+59702+1,00+100,00+20260115+10,00'" in content


def test_validator_reports_nonzero_gross_amount_for_vk03(tmp_path: Path):
    """The validator must catch a remaining gross amount for VKZ 03 before
    the payer does."""
    res_file = generate_correction_file(
        _vk03_orig(tmp_path), target_vk="03", new_rec_nr="05100", new_rec_date="20260325"
    )
    content = res_file.read_text(encoding="iso-8859-1")
    broken = content.replace("GES+00+20,00+0,00+20,00'", "GES+00+20,00+100,00+20,00'")
    assert broken != content

    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(broken)
    codes = [
        getattr(e, "rule_id", None) or getattr(e, "code", None) or str(e) for e in res.get_errors()
    ]
    assert any("1.3.13.5" in str(c) for c in codes), codes


def _ges_and_gzf(content: str):
    segs = [s.strip() for s in content.replace("\n", "").split("'") if s.strip()]
    return ([s for s in segs if s.startswith("GES+")], [s for s in segs if s.startswith("GZF+")])


def _mods_zkz1(orig_file: Path, flat_rate: float):
    record = parse_esol_records_summary(orig_file.read_text(encoding="iso-8859-1"))[0]
    return {
        record["belegnr"]: {
            "tarifkennzeichen": "",
            "zuzahlungskennzeichen": "1",
            "zuzahlung_pausch": flat_rate,
            "positions": record["positions"],
        }
    }


def test_vk03_zkz1_flat_rate_matches_in_ges_and_gzf(tmp_path: Path):
    """Patient erroneously billed as liable for co-payment, changed in editor
    to ZKZ 1 (exempt, Annex 1 7.4.2.2) with flat rate checked. The 10 EUR
    then belongs in the claim — in BOTH GZF and GES. Previously the GES sum
    zeroed the flat rate for "1" while GZF did not: rule 1.3.13.6 reported a
    10.00 EUR discrepancy (inv. 149, 07.10.2026)."""
    orig = _vk03_orig(tmp_path)
    res_file = generate_correction_file(
        orig,
        target_vk="03",
        new_rec_nr="05100",
        new_rec_date="20260325",
        record_modifications=_mods_zkz1(orig, 10.0),
    )
    content = res_file.read_text(encoding="iso-8859-1")
    ges_segs, gzf_segs = _ges_and_gzf(content)
    assert gzf_segs == ["GZF+20,00+10,00+10,00"]
    assert ges_segs == ["GES+00+20,00+0,00+20,00", "GES+31+20,00+0,00+20,00"]
    assert "+1+EN1+04+" in content

    validator = EsolValidator()
    validator.register_default_rules()
    res = validator.validate_string(content)
    assert res.is_valid(), res.get_errors()


def test_vk03_zkz1_without_flat_rate(tmp_path: Path):
    """Flat rate unchecked (patient does not keep the paid 10 EUR; it is not
    claimed): only the percentage portion, GES and GZF match."""
    orig = _vk03_orig(tmp_path)
    res_file = generate_correction_file(
        orig,
        target_vk="03",
        new_rec_nr="05100",
        new_rec_date="20260325",
        record_modifications=_mods_zkz1(orig, 0.0),
    )
    content = res_file.read_text(encoding="iso-8859-1")
    ges_segs, gzf_segs = _ges_and_gzf(content)
    assert gzf_segs == ["GZF+10,00+10,00+0,00"]
    assert ges_segs == ["GES+00+10,00+0,00+10,00", "GES+31+10,00+0,00+10,00"]


def test_vk04_zkz1_no_flat_rate_in_bes_and_ges(tmp_path: Path):
    """For a correction invoice, ZKZ 1 still means exempt, no flat rate.
    BES and GES must agree on this — previously BES included the checked
    flat rate while GES did not."""
    orig = _vk03_orig(tmp_path)
    res_file = generate_correction_file(
        orig,
        target_vk="04",
        new_rec_nr="05100",
        new_rec_date="20260325",
        record_modifications=_mods_zkz1(orig, 10.0),
    )
    content = res_file.read_text(encoding="iso-8859-1")
    segs = [s.strip() for s in content.replace("\n", "").split("'") if s.strip()]
    bes_segs = [s for s in segs if s.startswith("BES+")]
    assert bes_segs == ["BES+100,00+10,00+10,00+0,00"]
    assert "GES+00+90,00+100,00+10,00" in segs
