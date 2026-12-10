"""
Tests for the importers in src/py_esol/tools/.

Uses tiny hand-crafted source files: the tests pin down the conversion rules,
not the contents of the real master data (that is covered by
test_master_data.py). Most important are cases where sources contradict each
other or are malformed.
"""

import json
from pathlib import Path

import pytest

from py_esol.tools import import_hmp as hmp
from py_esol.tools import import_kbv_master_data as kbv
from py_esol.tools import import_payers as ktr
from py_esol.tools import import_remedy_catalog as kat

# =========================================================== Payers


def _payer_sources(tmp_path: Path) -> Path:
    sources = tmp_path / "sources"
    sources.mkdir()

    (sources / "ktr_parsed.json").write_text(
        json.dumps(
            {
                "101777502": {
                    "IK": "101777502",
                    "Name": "Musterkasse",
                    "eMail": "da@muster.de",
                    "VKGDFU": {"Art": "03", "IK": "661430035", "Tarifkennzeichen": "99"},
                    "VKGANS": {},
                    "VKGZIEL": {"Art": "01", "IK": "101777502"},
                    "ANS": {"PLZ": "22305", "Ort": "Hamburg", "StrassePostfach": "Musterweg 1"},
                },
                "kopfzeile": {"Name": "wird ignoriert"},
            }
        ),
        encoding="utf-8",
    )

    (sources / "ktr_heilfuersorge.json").write_text(
        json.dumps(
            {
                "999999901": {
                    "IK": "999999901",
                    "Name": "Ärztlicher Dienst",
                    "Bundesland": "BY",
                    "eMail": "",
                    "VKGDFU": {},
                    "VKGANS": {},
                    "VKGZIEL": {},
                    "ANS": {
                        "PLZ": "81669",
                        "Ort": "München",
                        "StrassePostfach": "Rosenheimer Str. 130",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    # gkvliste lists the accident insurance carrier too, but without a type
    # marker and with a different name — the exact case bgliste must fix.
    (sources / "gkvliste.txt").write_text(
        "Kassen-IK\tKassen Bezeichnung\tPLZ\tOrt\tStraße\n"
        "121192344\tBG Bau Mitte\t51065\tKöln\tEulenbergstr. 13\n"
        "108018132\tAOK Musterland\t71332\tWaiblingen\tSchorndorfer Str. 32\n",
        encoding="utf-8",
    )

    (sources / "bgliste.txt").write_text(
        "IK;Nachfolge IK;Gültig ab;Gültig bis;Name1;Name2;Strasse;Land;PLZ;Ort-BG;"
        'Vorwahl;Tel-Nr;Fax-Nr;IK-UNIDAV;"KIM UNI-DAV"\n'
        "121192344;;01.01.2016;;BG der Bauwirtschaft;Hauptverwaltung;"
        "Hildegardstr. 29;DE;10715;Berlin;030;857810;85781500;120591481;"
        "dale-uv@dguv.kim.telematik\n",
        encoding="utf-8",
    )
    return sources


def test_payers_merges_all_sources(tmp_path):
    data = ktr.build_table(_payer_sources(tmp_path))
    payers = data["traeger"]
    assert set(payers) == {"101777502", "999999901", "121192344", "108018132"}
    assert data["_quelle"]["anzahl_ik"] == 4
    assert data["_quelle"]["fehlende_dateien"] == []


def test_payers_ignores_non_nine_digit_keys(tmp_path):
    payers = ktr.build_table(_payer_sources(tmp_path))["traeger"]
    assert "kopfzeile" not in payers
    # The header row of gkvliste is not an IK and must not end up as a payer
    assert "Kassen-IK" not in payers


def test_bgliste_overrides_type_and_name(tmp_path):
    """
    gkvliste is read after bgliste and must not turn the accident insurance
    carrier into a statutory health insurer — otherwise the UI would label a
    Berufsgenossenschaft as "Health insurer".
    """
    entry = ktr.build_table(_payer_sources(tmp_path))["traeger"]["121192344"]
    assert entry["art"] == ktr.ART_UV
    assert entry["name"] == "BG der Bauwirtschaft"
    assert entry["zusatz"] == "Hauptverwaltung"
    assert entry["gueltig_ab"] == "01.01.2016"
    assert entry["quelle"] == "bgliste"


def test_payers_does_not_import_phone_numbers(tmp_path):
    entry = ktr.build_table(_payer_sources(tmp_path))["traeger"]["121192344"]
    text = json.dumps(entry, ensure_ascii=False)
    for number in ("857810", "85781500", "030"):
        assert number not in text


def test_payers_receiving_office_is_stored_flat(tmp_path):
    entry = ktr.build_table(_payer_sources(tmp_path))["traeger"]["101777502"]
    dfu = entry["annahmestelle"]["dfu"]
    assert dfu["ik"] == "661430035"
    assert dfu["art"] == "03"
    assert "Entschlüsselungsbefugnis" in dfu["art_text"]
    assert "papier" not in entry["annahmestelle"], "empty VKGANS must not create an entry"


def test_payers_federal_state_goes_into_zusatz(tmp_path):
    entry = ktr.build_table(_payer_sources(tmp_path))["traeger"]["999999901"]
    assert entry["zusatz"] == "Land BY"
    assert entry["art"] == ktr.ART_HEILFUERSORGE


def test_payers_raises_without_sources(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="None of the payer sources"):
        ktr.build_table(empty)


def test_payers_partial_sources(tmp_path):
    sources = _payer_sources(tmp_path)
    (sources / "bgliste.txt").unlink()
    data = ktr.build_table(sources)
    assert "bgliste.txt" in data["_quelle"]["fehlende_dateien"]
    # Without bgliste, the accident carrier remains tagged as gkv — the honest
    # consequence of a missing source, not an error.
    assert data["traeger"]["121192344"]["art"] == ktr.ART_GKV


# ============================================================ KBV master data

_SDHM = """<?xml version="1.0" encoding="ISO-8859-15"?>
<ehd ehd_version="1.40" xmlns="urn:ehd/001">
  <header>
    <interface.nm V="Heilmittelstammdatei"/>
    <version V="2.10"/>
    <service_tmr V="2024-10-01.."/>
  </header>
  <body><sdhm_stammdaten>
    <kapitel V="I. Maßnahmen der Physiotherapie">
      <diagnosegruppe V="WS" DN="Wirbelsäulenerkrankungen"/>
      <diagnosegruppe V="SO1" DN="Störung der Dickdarmfunktion"/>
      <diagnosegruppe V="LEER" DN=""/>
    </kapitel>
    <kapitel V="IV. Maßnahmen der Ergotherapie">
      <diagnosegruppe V="EN3" DN="Periphere Nervenläsionen"/>
    </kapitel>
  </sdhm_stammdaten></body>
</ehd>
"""

_SDHMA = """<?xml version="1.0" encoding="ISO-8859-15"?>
<ehd:ehd ehd_version="1.40" xmlns:ehd="urn:ehd/001" xmlns="urn:ehd/sdhma/001">
  <ehd:header>
    <ehd:interface.nm V="sdhma-Stammdatei"/>
    <ehd:version V="1.30"/>
    <ehd:service_tmr V="2022-01-01.."/>
  </ehd:header>
  <ehd:body><sdhma_stammdaten><verordnungsbedarf_liste>
    <verordnungsbedarf>
      <geltungsbereich_kv V="38"/>
      <heilmittel_liste><heilmittel>
        <anlage_heilmittelvereinbarung V="LHM" DN="Langfristiger Heilmittelbedarf"/>
        <hinweistext V="Nur bei schwerer Ausprägung"/>
        <untere_altersgrenze V="18" U="a"/>
        <sekundaercode V="G82.4"/>
        <kapitel_liste><kapitel V="IV" DN="Maßnahmen der Ergotherapie">
          <diagnosegruppe_liste>
            <diagnosegruppe V="EN1" DN="ZNS-Erkrankungen"/>
            <diagnosegruppe V="EN3" DN="Periphere Nervenläsionen"/>
          </diagnosegruppe_liste>
        </kapitel></kapitel_liste>
      </heilmittel></heilmittel_liste>
      <icd_code V="G81.1"/>
      <icd_code V="G81.9"/>
    </verordnungsbedarf>
    <verordnungsbedarf>
      <heilmittel_liste><heilmittel>
        <anlage_heilmittelvereinbarung V="BVB" DN="Besondere Verordnungsbedarfe"/>
        <kapitel_liste><kapitel V="I" DN="Physiotherapie"><diagnosegruppe_liste>
          <diagnosegruppe V="ZN" DN="ZNS"/>
        </diagnosegruppe_liste></kapitel></kapitel_liste>
      </heilmittel></heilmittel_liste>
    </verordnungsbedarf>
  </verordnungsbedarf_liste></sdhma_stammdaten></ehd:body>
</ehd:ehd>
"""


def _write_utf8(tmp_path: Path, name: str, content: str) -> Path:
    """
    Write the fixture as UTF-8 even though the XML prolog declares ISO-8859-15
    — that is exactly how KBV ships its files. Only then does the parser see
    the mojibake umlauts that repair_encoding() must undo. The fixtures
    themselves therefore contain real umlauts, not pre-baked mojibake.
    """
    path = tmp_path / name
    path.write_bytes(content.encode("utf-8"))
    return path


# The garbled forms below are intentionally written as exact mojibake byte
# sequences produced when UTF-8 bytes are decoded as ISO-8859-15: sharp s is
# UTF-8 C3 9F and becomes C3 + 9F. Writing mojibake by eye with U+0178 hits
# different bytes and tests something that never occurs in real files.
@pytest.mark.parametrize(
    "garbled,expected",
    [
        ("MaÃnahmen", "Maßnahmen"),
        ("WirbelsÃ¤ulenerkrankungen", "Wirbelsäulenerkrankungen"),
        ("StÃ¶rung", "Störung"),
        ("NervenlÃ¤sionen", "Nervenläsionen"),
        ("AussprÃ¤gung", "Aussprägung"),
    ],
)
def test_repair_encoding(garbled, expected):
    assert kbv.repair_encoding(garbled) == expected


def test_repair_encoding_leaves_clean_text_untouched():
    for text in ("Maßnahmen der Physiotherapie", "Wirbelsäulenerkrankungen", "", "ABC"):
        assert kbv.repair_encoding(text) == text


def test_sdhm_reads_chapters_and_diagnosis_groups(tmp_path):
    data = kbv.parse_sdhm(_write_utf8(tmp_path, "sdhm.xml", _SDHM))
    groups = data["diagnosegruppen"]
    assert set(groups) == {"WS", "SO1", "EN3"}
    assert groups["WS"]["bezeichnung"] == "Wirbelsäulenerkrankungen"
    assert groups["WS"]["bereich"] == "Maßnahmen der Physiotherapie"
    assert groups["WS"]["kapitel"] == "I"
    assert groups["EN3"]["kapitel"] == "IV"
    # Chapter number is the sequential index, not the Roman numeral
    assert groups["EN3"]["kapitel_nummer"] == "2"


def test_sdhm_skips_groups_without_description(tmp_path):
    data = kbv.parse_sdhm(_write_utf8(tmp_path, "sdhm.xml", _SDHM))
    assert "LEER" not in data["diagnosegruppen"]


def test_sdhm_raises_on_wrong_file(tmp_path):
    path = _write_utf8(tmp_path, "sdhm.xml", '<?xml version="1.0"?><etwas/>')
    with pytest.raises(ValueError, match="no <kapitel>"):
        kbv.parse_sdhm(path)


def test_sdhm_raises_on_malformed_xml(tmp_path):
    path = _write_utf8(tmp_path, "sdhm.xml", "<ehd><nicht geschlossen>")
    with pytest.raises(ValueError, match="not a valid XML"):
        kbv.parse_sdhm(path)


def test_sdhma_maps_each_icd_to_its_entries(tmp_path):
    data = kbv.parse_sdhma(_write_utf8(tmp_path, "sdhma.xml", _SDHMA))
    icd = data["icd"]
    assert set(icd) == {"G81.1", "G81.9"}
    entry = icd["G81.1"][0]
    assert entry["anlage"] == "LHM"
    assert entry["anlage_text"] == "Langfristiger Heilmittelbedarf (Anlage 2)"
    assert entry["hinweis"] == "Nur bei schwerer Ausprägung"
    assert entry["alter_ab"] == "18 Jahre"
    assert entry["sekundaercode"] == ["G82.4"]
    assert entry["geltungsbereich_kv"] == ["38"]
    assert entry["kapitel"][0]["diagnosegruppen"] == ["EN1", "EN3"]


def test_sdhma_counts_entries_without_icd_code(tmp_path):
    data = kbv.parse_sdhma(_write_utf8(tmp_path, "sdhma.xml", _SDHMA))
    assert data["_quelle"]["ohne_icd_code"] == 1
    assert data["_quelle"]["anzahl_icd"] == 2


def test_sdhma_raises_on_wrong_file(tmp_path):
    path = _write_utf8(tmp_path, "sdhma.xml", '<?xml version="1.0"?><etwas/>')
    with pytest.raises(ValueError, match="no <verordnungsbedarf>"):
        kbv.parse_sdhma(path)


def test_age_limit_units(tmp_path):
    import xml.etree.ElementTree as ET

    for value, unit, expected in (
        ("18", "a", "18 Jahre"),
        ("6", "mo", "6 Monate"),
        ("3", "wk", "3 Wochen"),
        ("", "a", ""),
    ):
        el = ET.Element("x", {"V": value, "U": unit})
        assert kbv._format_age_limit(el) == expected


# ========================================================= Remedy catalog


def _catalog_sources(tmp_path: Path) -> Path:
    sources = tmp_path / "sources"
    sources.mkdir()
    (sources / "heilmittelpreise.csv").write_text(
        "kapitel;hmcode;preis;bezeichnung\n"
        "4;X4102;43.56;Motorisch-funktionelle Behandlung: Einzelbehandlung\n"
        "2;X8010;30.7;Podologische Behandlung (klein)\n"
        "4;X4405;;Schiene ohne Kostenvoranschlag\n",
        encoding="utf-8",
    )
    (sources / "codes.csv").write_text(
        "code;hmcode;leistung\n"
        "X4102;X4102;bei motorischen Störungen\n"
        "X4201;X4201;je Teilnehmer\n"
        "X6001;X6001;Kurmassage/Ganzmassage\n"
        "X9922;X9922;UNBESETZT\n",
        encoding="utf-8",
    )
    (sources / "codesgroups.csv").write_text(
        "id;group\n42;Gruppenbehandlung\n41;Einzelbehandlung\n99;44\n",
        encoding="utf-8",
    )
    (sources / "bgleistungen.csv").write_text(
        "bezeichnung;code;einzelpreis;gruppe;hmcode\nMassage;8401;22.47;BG-Leistung Physio;1\n",
        encoding="utf-8",
    )
    (sources / "heilmittelleistungen_heilpraktiker.csv").write_text(
        "code;bezeichnung;einzelpreis;gruppe\n"
        "34.1;Chiropraktische Behandlung;18.00;HP Gelenkbehandlung\n",
        encoding="utf-8",
    )
    return sources


def test_catalog_does_not_import_prices(tmp_path):
    data = kat.build_catalog(_catalog_sources(tmp_path))
    text = json.dumps(data, ensure_ascii=False)
    for price in ("43.56", "30.7", "22.47", "18.00"):
        assert price not in text, f"Price {price} must not be imported"
    for entry in data["positionen"].values():
        assert "preis" not in entry and "einzelpreis" not in entry


def test_catalog_heilmittelpreise_wins_over_codes_csv(tmp_path):
    """
    Both sources know X4102. heilmittelpreise.csv has the full text,
    codes.csv only the suffix — the first source must win.
    """
    data = kat.build_catalog(_catalog_sources(tmp_path))
    entry = data["positionen"]["X4102"]
    assert entry["bezeichnung"] == "Motorisch-funktionelle Behandlung: Einzelbehandlung"
    assert entry["quelle"] == "heilmittelpreise"
    assert "X4102" in data["_abweichende_bezeichnungen"]


def test_catalog_derives_area_from_chapter(tmp_path):
    positions = kat.build_catalog(_catalog_sources(tmp_path))["positionen"]
    assert positions["X8010"]["bereich"] == "Maßnahmen der Podologischen Therapie"
    assert positions["X8010"]["kapitel"] == "2"


def test_catalog_skips_unassigned_codes(tmp_path):
    assert "X9922" not in kat.build_catalog(_catalog_sources(tmp_path))["positionen"]


def test_catalog_service_groups_ignore_numeric_garbage(tmp_path):
    """The source file contains the line '99;44' — a number is not a group."""
    groups = kat.build_catalog(_catalog_sources(tmp_path))["leistungsgruppen"]
    assert groups == {"41": "Einzelbehandlung", "42": "Gruppenbehandlung"}


def test_catalog_knows_bg_and_naturopath_number_ranges(tmp_path):
    positions = kat.build_catalog(_catalog_sources(tmp_path))["positionen"]
    assert positions["8401"]["quelle"] == "bg"
    assert positions["8401"]["bereich"] == "BG-Leistung Physio"
    assert positions["34.1"]["quelle"] == "heilpraktiker"


def test_catalog_raises_without_sources(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="No item directories"):
        kat.build_catalog(empty)


def test_catalog_reads_iso_8859_15(tmp_path):
    sources = tmp_path / "q"
    sources.mkdir()
    (sources / "codes.csv").write_text(
        "code;hmcode;leistung\nX0107;X0107;Bindegewebsmassage für Rücken\n",
        encoding="iso-8859-15",
    )
    positions = kat.build_catalog(sources)["positionen"]
    assert positions["X0107"]["bezeichnung"] == "Bindegewebsmassage für Rücken"


# ==================================================== HMP: multiple files

_HMP_HEADER = (
    '<?xml version="1.0" encoding="UTF-8"?><HMPRoot HMP_Version="3.0" Schema_Version="3.2">'
)


def _hmp_file(tmp_path: Path, name: str, entries: str) -> Path:
    path = tmp_path / name
    path.write_text(_HMP_HEADER + entries + "</HMPRoot>", encoding="utf-8")
    return path


def test_hmp_multiple_files_first_wins(tmp_path):
    new_file = _hmp_file(
        tmp_path,
        "neu.xml",
        "<HMP><HMP4>54142</HMP4><Heilmittelbereich>Ergotherapie</Heilmittelbereich>"
        "<Bezeichnung>Neue Fassung zum Vertrag nach § 125a SGB V</Bezeichnung>"
        "<Gueltig_ab>2026-07-01</Gueltig_ab></HMP>",
    )
    old_file = _hmp_file(
        tmp_path,
        "alt.xml",
        "<HMP><HMP4>54142</HMP4><Heilmittelbereich>Ergotherapie</Heilmittelbereich>"
        "<Bezeichnung>Alte Fassung</Bezeichnung>"
        "<Gueltig_ab>2025-08-01</Gueltig_ab></HMP>"
        "<HMP><HMP4>54999</HMP4><Heilmittelbereich>Ergotherapie</Heilmittelbereich>"
        "<Bezeichnung>Nur in der alten Datei</Bezeichnung></HMP>",
    )

    data = hmp.parse_multiple([new_file, old_file])
    positions = data["positionen"]
    assert positions["54142"]["bezeichnung"].startswith("Neue Fassung")
    assert positions["54999"]["bezeichnung"] == "Nur in der alten Datei"
    assert "54142" in data["_doppelte_codes"]
    assert [q["datei"] for q in data["_quelle"]["dateien"]] == ["neu.xml", "alt.xml"]
    assert data["_quelle"]["datei"] == "neu.xml + alt.xml"
    assert data["_quelle"]["anzahl_positionen"] == 2


def test_hmp_single_file_remains_compatible(tmp_path):
    single = _hmp_file(
        tmp_path,
        "eine.xml",
        "<HMP><HMP4>X4103</HMP4><Heilmittelbereich>Ergotherapie</Heilmittelbereich>"
        "<Bezeichnung>Sensomotorisch-perzeptive Behandlung</Bezeichnung></HMP>",
    )
    data = hmp.parse_multiple([single])
    assert data["_quelle"]["datei"] == "eine.xml"
    assert data["_quelle"]["hmp_version"] == "3.0"
    assert data["positionen"]["X4103"]["bereich"] == "Ergotherapie"
