"""Tests for order_record.py — AUF order record validation and routing."""

import os
from pathlib import Path

import pytest

from py_esol.core import code_lists, order_record
from py_esol.core.auf_generator import generate_auf
from py_esol.core.order_record import ERROR, NOTE, OK

PROVIDER_IK = "480512931"
RECEIVING_OFFICE = "661430035"
PAYER = "109938503"  # has its own DFÜ data receiving office
PAYER_REF = "104080005"  # points to another payer IK
PAYER_TARGET = "104940005"
OTHER_OFFICE = "660510336"

# Minimal payer lookup table so tests do not depend on imported master data
_PAYERS = {
    PAYER: {
        "name": "TEST-BKK",
        "annahmestelle": {
            "dfu": {
                "ik": RECEIVING_OFFICE,
                "art_text": "Datenannahmestelle ohne Entschlüsselungsbefugnis",
            }
        },
    },
    PAYER_REF: {"name": "TEST-KASSE", "annahmestelle": {"zahlung": {"ik": PAYER_TARGET}}},
    PAYER_TARGET: {"name": "TEST-KASSE", "annahmestelle": {"dfu": {"ik": OTHER_OFFICE}}},
    RECEIVING_OFFICE: {
        "name": "Annahmestelle A",
        "email": "annahme@example.org",
        "plz": "04310",
        "ort": "Leipzig",
    },
    OTHER_OFFICE: {"name": "Annahmestelle B", "email": "b@example.org"},
}


@pytest.fixture(autouse=True)
def payer_directory(monkeypatch):
    monkeypatch.setattr(
        code_lists, "payer_info", lambda ik: dict(_PAYERS.get(str(ik or "").strip(), {}))
    )


def _esol(
    tmp_path: Path,
    name="ESOL0179",
    recipient=RECEIVING_OFFICE,
    payer_info=(PAYER,),
    line_ending="\n",
) -> Path:
    segments = [f"UNB+UNOC:3+{PROVIDER_IK}+{recipient}+20260323:1040+00118+B+SL030179S03+2'"]
    for idx, payer_ik in enumerate(payer_info, start=1):
        segments += [
            f"UNH+0000{idx}+SLGA:21:0:0'",
            f"FKT+01++{PROVIDER_IK}+{payer_ik}+{payer_ik}+{PROVIDER_IK}'",
            "REC+51:0+20260122+1'",
            f"UNT+000004+0000{idx}'",
        ]
    segments.append("UNZ+000001+00118'")
    path = tmp_path / name
    path.write_bytes(line_ending.join(segments).encode("iso-8859-1") + line_ending.encode())
    return path


def _levels(report, level):
    return [b.text for b in report.findings if b.level == level]


def test_consistent_order_record_has_no_errors(tmp_path):
    esol = _esol(tmp_path)
    generate_auf(esol)
    report = order_record.check_order_record(esol)
    assert _levels(report, ERROR) == []
    assert any(
        "data receiving office according to the payer file" in t for t in _levels(report, OK)
    )
    text = order_record.format_report(report)
    assert "annahme@example.org" in text
    assert "Annahmestelle A" in text


def test_auf_file_as_input_finds_payload_file(tmp_path):
    esol = _esol(tmp_path)
    auf = generate_auf(esol)
    report = order_record.check_order_record(auf)
    assert report.payload_path == esol
    assert not report.has_errors


def test_uppercase_extension_is_found(tmp_path):
    esol = _esol(tmp_path)
    auf = generate_auf(esol)
    auf.rename(tmp_path / "ESOL0179.AUF")
    assert order_record.find_order_file(esol).name == "ESOL0179.AUF"


def test_missing_order_record_is_warning(tmp_path):
    report = order_record.check_order_record(_esol(tmp_path))
    assert not report.has_errors
    assert "No order record" in report.findings[0].text


def test_size_mismatch(tmp_path):
    esol = _esol(tmp_path)
    generate_auf(esol)
    with esol.open("ab") as fh:
        fh.write(b"X" * 10)
    report = order_record.check_order_record(esol)
    assert any("File size does not match" in t and "+10" in t for t in _levels(report, ERROR))


def test_crlf_after_creation_is_detected(tmp_path):
    esol = _esol(tmp_path)
    generate_auf(esol)
    esol.write_bytes(esol.read_bytes().replace(b"\n", b"\r\n"))
    report = order_record.check_order_record(esol)
    assert report.has_errors
    assert any("line breaks" in t for t in _levels(report, NOTE))


def test_encrypted_with_unencrypted_file_is_not_an_error(tmp_path):
    esol = _esol(tmp_path)
    auf = generate_auf(esol)
    record = auf.read_text(encoding="iso-8859-1")
    size = esol.stat().st_size
    # Positions 191-202 transmitted size, 207-208 encryption
    record = record[:190] + f"{size + 5000:012d}" + record[202:206] + "03" + record[208:]
    auf.write_text(record, encoding="iso-8859-1")
    report = order_record.check_order_record(esol)
    assert _levels(report, ERROR) == []
    assert any("unencrypted size" in t for t in _levels(report, NOTE))


def test_sender_and_recipient_swapped(tmp_path):
    esol = _esol(tmp_path)
    auf = generate_auf(esol)
    record = auf.read_text(encoding="iso-8859-1")
    sender, recipient = PROVIDER_IK.ljust(15), RECEIVING_OFFICE.ljust(15)
    record = record[:32] + recipient * 2 + sender * 2 + record[92:]
    auf.write_text(record, encoding="iso-8859-1")
    report = order_record.check_order_record(esol)
    assert any("swapped" in t for t in _levels(report, ERROR))


def test_wrong_receiving_office_according_to_payer_file(tmp_path):
    esol = _esol(tmp_path, recipient=OTHER_OFFICE)
    generate_auf(esol)
    report = order_record.check_order_record(esol)
    errors = _levels(report, ERROR)
    assert len(errors) == 1
    assert "not the data receiving office" in errors[0]
    assert RECEIVING_OFFICE in errors[0]


def test_reference_to_other_payer_ik_is_followed(tmp_path):
    esol = _esol(tmp_path, recipient=OTHER_OFFICE, payer_info=(PAYER_REF,))
    generate_auf(esol)
    report = order_record.check_order_record(esol)
    assert not report.has_errors
    assert any(PAYER_TARGET in line for line in report.routing_lines)


def test_different_receiving_offices_in_one_file(tmp_path):
    esol = _esol(tmp_path, payer_info=(PAYER, PAYER_REF))
    generate_auf(esol)
    report = order_record.check_order_record(esol)
    assert any("different data receiving offices" in t for t in _levels(report, ERROR))


def test_wrong_record_length_reports_only_one_error(tmp_path):
    esol = _esol(tmp_path)
    auf = generate_auf(esol)
    record = auf.read_text(encoding="iso-8859-1")
    auf.write_text(record[:30] + "XXXXX" + record[30:], encoding="iso-8859-1")
    report = order_record.check_order_record(esol)
    errors = _levels(report, ERROR)
    assert len(errors) == 1 and "353 instead of 348" in errors[0]
    assert report.routing_lines  # Routing still comes from the payload file


def test_payload_file_newer_than_order_record(tmp_path):
    esol = _esol(tmp_path)
    auf = generate_auf(esol)
    with esol.open("ab") as fh:
        fh.write(b"X")
    older = os.path.getmtime(esol) - 100
    os.utime(auf, (older, older))
    report = order_record.check_order_record(esol)
    assert any("modification date" in t for t in _levels(report, NOTE))
