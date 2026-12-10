"""
Tests for importing the GKV remedy price master file (py_esol.tools.import_hmp)
and resolving the masked first digit in code_lists.py.

Domain core enforced here: the master file lists items under § 125 (standard
care) with 'X' as the first digit (X4103), while billing transmits them with
the remedy-area digit (54103). Without this resolution, the most common items
would remain without plain-text descriptions.
"""

import json
from pathlib import Path

import pytest

from py_esol.core import code_lists
from py_esol.tools.import_hmp import normalize_text, parse_hmp

# Excerpt of a real HMP file: one item under § 125a (real code) and one under
# § 125 (masked code), plus an entry without description.
HMP_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<HMPRoot HMP_Version="3.0" HMP_Gueltig_ab="2024-01-01" Schema_Version="3.2">\n'
    "    <HMP>\n"
    "        <HMP4>54145</HMP4>\n"
    "        <Heilmittelbereich>Ergotherapie</Heilmittelbereich>\n"
    "        <Bezeichnung>Psychisch-funktionelle Behandlung: Einzelbehandlung zum Vertrag "
    "nach § 125a SGB V</Bezeichnung>\n"
    "        <Gueltig_ab>2026-07-01</Gueltig_ab>\n"
    "        <Hoechstpreis>19.76</Hoechstpreis>\n"
    "        <Bemerkungen>Preis gemäß Vertrag nach § 125a SGB V Blankoversorgung "
    "ab 01.07.2026</Bemerkungen>\n"
    "    </HMP>\n"
    "    <HMP>\n"
    "        <HMP4>X4103</HMP4>\n"
    "        <Heilmittelbereich>Ergotherapie</Heilmittelbereich>\n"
    "        <Bezeichnung>Sensomotorisch-perzeptive Behandlung: Einzelbehandlung </Bezeichnung>\n"
    "        <Gueltig_ab>2026-01-01</Gueltig_ab>\n"
    "        <Hoechstpreis>79.03</Hoechstpreis>\n"
    "        <Bemerkungen>Preis gemäß Vertrag nach § 125 SGB V ab 01.01.2026</Bemerkungen>\n"
    "    </HMP>\n"
    "    <HMP>\n"
    "        <HMP4>X9999</HMP4>\n"
    "        <Heilmittelbereich>Physiotherapie</Heilmittelbereich>\n"
    "        <Bezeichnung></Bezeichnung>\n"
    "        <Gueltig_ab>2026-01-01</Gueltig_ab>\n"
    "        <Hoechstpreis>0</Hoechstpreis>\n"
    "        <Bemerkungen></Bemerkungen>\n"
    "    </HMP>\n"
    "</HMPRoot>\n"
)


@pytest.fixture
def hmp_json(tmp_path: Path, monkeypatch):
    """Import the sample XML and point code_lists.py at it."""
    xml = tmp_path / "HMP Stand 01.07.2026.xml"
    xml.write_text(HMP_XML, encoding="utf-8")

    data = parse_hmp(xml)
    target = tmp_path / "heilmittelpreise.json"
    target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    # Clear custom code lists so only the HMP source applies
    empty = tmp_path / "codelisten.json"
    empty.write_text(json.dumps({"positionsnummern": {"*": {}}}), encoding="utf-8")

    monkeypatch.setenv("PY_ESOL_HEILMITTELPREISE", str(target))
    monkeypatch.setenv("PY_ESOL_CODELISTEN", str(empty))
    code_lists.reload()
    try:
        yield data
    finally:
        monkeypatch.delenv("PY_ESOL_HEILMITTELPREISE", raising=False)
        monkeypatch.delenv("PY_ESOL_CODELISTEN", raising=False)
        code_lists.reload()


# ------------------------------------------------------------- Normalization


def test_normalize_replaces_non_breaking_space():
    """
    The GKV file puts a non-breaking space (U+00A0) between '§' and the
    number. Invisible — but full-text search in the prescription tree fails
    to match "§ 125a".
    """
    assert normalize_text("Vertrag nach \u00a7\u00a0125a SGB V") == "Vertrag nach \u00a7 125a SGB V"
    assert normalize_text("nach \u00a7\u00a0125a") == "nach \u00a7 125a"
    assert "\u00a0" not in normalize_text("a\u00a0b\u00a0c")


def test_normalize_replaces_dashes():
    """En/em dashes cannot be saved in ISO-8859-15."""
    assert normalize_text("Gruppe \u20133 \u2013 6 Patienten") == "Gruppe -3 - 6 Patienten"
    assert normalize_text("A \u2014 B") == "A - B"


def test_normalize_collapses_whitespace():
    assert normalize_text("  viel    Luft \n dazwischen  ") == "viel Luft dazwischen"
    assert normalize_text("") == ""
    assert normalize_text(None) == ""


def test_normalized_descriptions_are_iso_encodable():
    """
    After import, every description must be encodable in ISO-8859-15 —
    otherwise HTML/ticket export fails on a character from the source.
    The euro sign is allowed; it is part of ISO-8859-15.
    """
    from py_esol.core import code_lists

    code_lists.reload()
    if not code_lists.hmp_source_path():
        pytest.skip("data/heilmittelpreise.json not present")

    for code, entry in code_lists.load_hmp()["positionen"].items():
        try:
            entry["bezeichnung"].encode("iso-8859-15")
        except UnicodeEncodeError as e:
            pytest.fail(f"{code}: {entry['bezeichnung']!r} not encodable ({e})")


# --------------------------------------------------------------------- Import


def test_import_reads_metadata(hmp_json):
    src = hmp_json["_quelle"]
    assert src["hmp_version"] == "3.0"
    assert src["schema_version"] == "3.2"
    assert src["datei"] == "HMP Stand 01.07.2026.xml"
    assert src["anzahl_positionen"] == 2  # entry without description is dropped
    assert src["heilmittelbereiche"] == {"Ergotherapie": 2}


def test_import_skips_entries_without_description(hmp_json):
    assert "X9999" not in hmp_json["positionen"]
    assert hmp_json["_uebersprungen"] == 1


def test_import_derives_legal_basis(hmp_json):
    assert hmp_json["positionen"]["54145"]["grundlage"] == "125a"
    assert hmp_json["positionen"]["X4103"]["grundlage"] == "125"


def test_import_normalizes_descriptions(hmp_json):
    """The sample XML contains '§ 125a' with NBSP — after import no NBSP may remain."""
    for entry in hmp_json["positionen"].values():
        assert "\u00a0" not in entry["bezeichnung"]
        assert "  " not in entry["bezeichnung"]
        assert entry["bezeichnung"] == entry["bezeichnung"].strip()


def test_import_does_not_import_prices(hmp_json):
    """Per disclaimer, the source is not intended for billing purposes."""
    raw = json.dumps(hmp_json)
    assert "19.76" not in raw
    assert "79.03" not in raw
    assert "Hoechstpreis" not in raw
    for entry in hmp_json["positionen"].values():
        assert "preis" not in " ".join(entry.keys()).lower()


def test_import_aborts_on_wrong_root_element(tmp_path: Path):
    foreign = tmp_path / "foreign.xml"
    foreign.write_text("<Irgendwas><A/></Irgendwas>", encoding="utf-8")
    with pytest.raises(ValueError, match="HMPRoot"):
        parse_hmp(foreign)


def test_import_aborts_on_malformed_xml(tmp_path: Path):
    broken = tmp_path / "broken.xml"
    broken.write_text("<HMPRoot><HMP>", encoding="utf-8")
    with pytest.raises(ValueError):
        parse_hmp(broken)


def test_import_aborts_on_empty_master_file(tmp_path: Path):
    empty = tmp_path / "empty.xml"
    empty.write_text('<?xml version="1.0"?><HMPRoot/>', encoding="utf-8")
    with pytest.raises(ValueError, match="no <HMP>"):
        parse_hmp(empty)


# ------------------------------------------------------- X-mask resolution


def test_real_code_is_found_directly(hmp_json):
    info = code_lists.position_info("54145", "26")
    assert info["quelle"] == "hmp"
    assert info["hmp_code"] == "54145"
    assert info["grundlage"] == "125a"
    assert "Psychisch-funktionelle" in info["bezeichnung"]


def test_masked_code_is_found_via_x(hmp_json):
    """54103 must resolve via X4103 — that is the core of the integration."""
    info = code_lists.position_info("54103", "26")
    assert info["quelle"] == "hmp"
    assert info["hmp_code"] == "X4103"
    assert info["grundlage"] == "125"
    assert info["bezeichnung"].startswith("Sensomotorisch-perzeptive")


def test_x_resolution_applies_to_every_first_digit(hmp_json):
    """
    The first digit represents the remedy area. Resolution must not be
    hardcoded to 5 (occupational therapy).
    """
    for code in ("14103", "24103", "94103"):
        assert code_lists.position_info(code, "26")["hmp_code"] == "X4103"


def test_unknown_code_is_not_guessed(hmp_json):
    info = code_lists.position_info("77777", "26")
    assert info["bezeichnung"] == ""
    assert info["quelle"] == ""
    assert code_lists.describe_position("77777", "26") == f"77777 ({code_lists.NO_PLAIN_TEXT})"


def test_custom_entries_take_precedence(tmp_path: Path, monkeypatch, hmp_json):
    """A custom-defined text must override the master file."""
    custom = tmp_path / "custom.json"
    custom.write_text(
        json.dumps({"positionsnummern": {"26": {"54145": "Eigene Bezeichnung"}}}), encoding="utf-8"
    )

    monkeypatch.setenv("PY_ESOL_CODELISTEN", str(custom))
    code_lists.reload()

    info = code_lists.position_info("54145", "26")
    assert info["bezeichnung"] == "Eigene Bezeichnung"
    assert info["quelle"] == "codelisten"

    # A code known only to the master file still comes from there
    assert code_lists.position_info("54103", "26")["quelle"] == "hmp"


def test_nonexistent_env_path_falls_back_to_project_file(tmp_path: Path, monkeypatch):
    """
    If PY_ESOL_HEILMITTELPREISE points to a non-existent file, the next
    candidate file is used (data/ in the dev tree, next to the EXE in builds).
    Nothing may abort.
    """
    monkeypatch.setenv("PY_ESOL_HEILMITTELPREISE", str(tmp_path / "doesnotexist.json"))
    code_lists.reload()
    try:
        assert isinstance(code_lists.load_hmp(), dict)
        # No crash, and the description is always a single-line string
        assert isinstance(code_lists.hmp_description(), str)
    finally:
        monkeypatch.delenv("PY_ESOL_HEILMITTELPREISE", raising=False)
        code_lists.reload()


def test_corrupt_hmp_file_breaks_nothing(tmp_path: Path, monkeypatch):
    """An unreadable master file must not crash the GUI."""
    broken = tmp_path / "heilmittelpreise.json"
    broken.write_text("{ not valid JSON", encoding="utf-8")

    monkeypatch.setenv("PY_ESOL_HEILMITTELPREISE", str(broken))
    code_lists.reload()
    try:
        assert isinstance(code_lists.load_hmp(), dict)
        # The load error is reported rather than swallowed
        assert code_lists.last_error() is not None
        assert isinstance(code_lists.describe_position("54103", "26"), str)
    finally:
        monkeypatch.delenv("PY_ESOL_HEILMITTELPREISE", raising=False)
        code_lists.reload()


def test_short_code_does_not_break_x_resolution(hmp_json):
    """
    A single-digit code must not trigger an IndexError.

    It may still resolve: the fee schedule for naturopaths in
    data/heilmittelkatalog.json lists numbers 1 through 8. For ESOL this has
    no effect — billing item numbers under § 302 are always 5 digits, so a
    1-digit code never occurs there. This test simply ensures the X-mask
    ('X' + rest) does not trigger on length 1 and raises nothing.
    """
    single_digit = code_lists.position_info("5", "26")
    # hmp_code names the code under which the entry was found. For length 1
    # this may only be the code itself, never an X-variant.
    assert single_digit["hmp_code"] in ("", "5")
    assert not single_digit["hmp_code"].startswith("X")
    assert single_digit["quelle"] in ("", "katalog")

    empty = code_lists.position_info("", "26")
    assert empty["bezeichnung"] == ""
    assert empty["quelle"] == ""


# --------------------------------------------- Shipped project file


def test_project_file_covers_test_data():
    """
    The project's heilmittelpreise.json must cover all item numbers appearing
    in the test data. If this fails, the import is outdated.
    """
    code_lists.reload()
    if not code_lists.hmp_source_path():
        pytest.skip("data/heilmittelpreise.json not present (import not run yet)")

    # Item numbers occurring in testdata/in (occupational therapy, billing code 26)
    item_codes = [
        "54002",
        "54003",
        "54102",
        "54103",
        "54104",
        "54105",
        "54142",
        "54144",
        "54145",
        "54251",
        "54503",
        "59702",
        "59741",
        "59952",
        "59953",
        "59973",
        "59974",
    ]

    missing = [c for c in item_codes if not code_lists.lookup_position(c, "26")]
    assert missing == [], f"Missing plain text: {missing}"


# ------------------------------------------------- Paragraph hint in the GUI


def test_legal_basis_suffix_only_when_informative():
    """
    The § 125a descriptions already carry the paragraph in the text — an
    extra marker would be redundant. For § 125 it is absent from the text and
    is the only distinction from blank prescriptions.
    """
    from py_esol.core import prescription as vo

    assert (
        vo.legal_basis_suffix(
            "Psychisch-funktionelle Behandlung: Einzelbehandlung zum Vertrag nach § 125a SGB V",
            "125a",
        )
        == ""
    )
    assert (
        vo.legal_basis_suffix("Sensomotorisch-perzeptive Behandlung: Einzelbehandlung", "125")
        == "§ 125 (Regelversorgung)"
    )
    assert (
        vo.legal_basis_suffix("Versorgungsbezogene Pauschale je Blankoverordnung", "125a")
        == "§ 125a (Blankoversorgung)"
    )
    assert vo.legal_basis_suffix("Irgendwas", "") == ""


def test_legal_basis_suffix_tolerates_non_breaking_space():
    """In case an unnormalized description slips through."""
    from py_esol.core import prescription as vo

    assert vo.legal_basis_suffix("Vertrag nach \u00a7\u00a0125a SGB V", "125a") == ""
