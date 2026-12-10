import sys
from pathlib import Path

from py_esol.cli.convert_encoding import main
from py_esol.core.encoding_converter import collect_files, convert_file


def test_convert_file_utf8_to_iso8859_1(tmp_path: Path):
    utf8_file = tmp_path / "sample_utf8.txt"
    # Write German umlauts encoded in UTF-8
    original_text = "UNB+UNOC:3'NAD+Müster+Märta'\n"
    utf8_file.write_text(original_text, encoding="utf-8")

    iso_file = tmp_path / "sample_iso.txt"

    success, msg = convert_file(utf8_file, iso_file, target_encoding="iso-8859-1")
    assert success is True

    # Verify content read in ISO-8859-1
    read_text = iso_file.read_text(encoding="iso-8859-1")
    assert read_text == original_text

    # Verify raw bytes: UTF-8 'ü' is 0xc3 0xbc (2 bytes), ISO-8859-1 'ü' is 0xfc (1 byte)
    raw_bytes = iso_file.read_bytes()
    assert b"\xfc" in raw_bytes


def test_collect_files(tmp_path: Path):
    f1 = tmp_path / "f1"
    f2 = tmp_path / "sub" / "f2"
    f1.write_text("test1")
    f2.parent.mkdir()
    f2.write_text("test2")

    files = collect_files(tmp_path)
    assert len(files) == 2
    assert f1 in files
    assert f2 in files


def test_convert_file_already_iso8859_1(tmp_path: Path):
    iso_file = tmp_path / "sample_already_iso.txt"
    original_text = "UNB+UNOC:3'\r\nNAD+Müster+Märta+Groß'\r\n"
    # Write directly as ISO-8859-1
    iso_file.write_bytes(original_text.encode("iso-8859-1"))

    out_file = tmp_path / "output_iso.txt"
    success, msg = convert_file(iso_file, out_file, target_encoding="iso-8859-1")
    assert success is True

    # Raw bytes must match original exactly (no corruption into '?' or altered line endings)
    assert out_file.read_bytes() == iso_file.read_bytes()
    with open(out_file, encoding="iso-8859-1", newline="") as f:
        assert f.read() == original_text


def test_convert_file_line_endings_preserved(tmp_path: Path):
    # CRLF test
    crlf_file = tmp_path / "crlf.txt"
    crlf_bytes = b"UNB+UNOC:3'\r\nNAD+M\xc3\xbcster'\r\n"
    crlf_file.write_bytes(crlf_bytes)

    out_crlf = tmp_path / "out_crlf.txt"
    convert_file(crlf_file, out_crlf, target_encoding="iso-8859-1")
    assert out_crlf.read_bytes() == b"UNB+UNOC:3'\r\nNAD+M\xfcster'\r\n"

    # LF test
    lf_file = tmp_path / "lf.txt"
    lf_bytes = b"UNB+UNOC:3'\nNAD+M\xc3\xbcster'\n"
    lf_file.write_bytes(lf_bytes)

    out_lf = tmp_path / "out_lf.txt"
    convert_file(lf_file, out_lf, target_encoding="iso-8859-1")
    assert out_lf.read_bytes() == b"UNB+UNOC:3'\nNAD+M\xfcster'\n"


# ---------------------------------------------------------------------------
# Target filenames: ESOL files have no extension, and converting must not add
# one (real-world feedback: ESOL0253 became ESOL0253.iso).
# ---------------------------------------------------------------------------


def _run_cli(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["convert_utf8_to_iso.py"] + [str(a) for a in argv])
    main()


def _write_utf8_esol(path: Path) -> bytes:
    """Create a UTF-8 encoded ESOL file without a file extension."""
    raw = (
        "UNB+UNOC:3+123456789+661430035+20260408:1200+00151+B+SL051293S04+2'\r\n"
        "NAD+Müster+Märta+19900101'\r\n"
    )
    path.write_bytes(raw.encode("utf-8"))
    return raw.encode("iso-8859-1")


def test_cli_without_out_dir_replaces_original_without_extension(tmp_path: Path, monkeypatch):
    src = tmp_path / "ESOL0253"
    expected = _write_utf8_esol(src)

    _run_cli(monkeypatch, [src])

    assert src.read_bytes() == expected, "File must be replaced in place"
    assert not (tmp_path / "ESOL0253.iso").exists(), "No .iso file may be created"
    assert [p.name for p in tmp_path.iterdir()] == ["ESOL0253"]


def test_cli_out_dir_same_as_source_replaces_original(tmp_path: Path, monkeypatch):
    src = tmp_path / "ESOL0253"
    expected = _write_utf8_esol(src)

    # Exact case from the GUI: the output directory is the source directory
    _run_cli(monkeypatch, [src, "--out-dir", tmp_path])

    assert src.read_bytes() == expected
    assert not (tmp_path / "ESOL0253.iso").exists()
    assert [p.name for p in tmp_path.iterdir()] == ["ESOL0253"]


def test_cli_out_dir_keeps_filename(tmp_path: Path, monkeypatch):
    src = tmp_path / "ESOL0253"
    expected = _write_utf8_esol(src)
    out_dir = tmp_path / "converted"

    _run_cli(monkeypatch, [src, "--out-dir", out_dir])

    target = out_dir / "ESOL0253"
    assert target.read_bytes() == expected
    # Original untouched (still UTF-8)
    assert src.read_bytes() != expected
    assert not (out_dir / "ESOL0253.iso").exists()


def test_cli_directory_replaces_all_files_without_extension(tmp_path: Path, monkeypatch):
    source_dir = tmp_path / "in"
    source_dir.mkdir()
    expected = {}
    for name in ("ESOL0001", "ESOL0002"):
        expected[name] = _write_utf8_esol(source_dir / name)

    _run_cli(monkeypatch, [source_dir])

    assert sorted(p.name for p in source_dir.iterdir()) == ["ESOL0001", "ESOL0002"]
    for name, content in expected.items():
        assert (source_dir / name).read_bytes() == content


def test_no_temporary_file_left_behind(tmp_path: Path, monkeypatch):
    src = tmp_path / "ESOL0253"
    _write_utf8_esol(src)

    _run_cli(monkeypatch, [src])

    remaining = [p.name for p in tmp_path.iterdir()]
    assert remaining == ["ESOL0253"], f"Cleanup failed: {remaining}"


def test_original_intact_on_write_error(tmp_path: Path, monkeypatch):
    """
    When replacing in place, an aborted write must not corrupt the source file
    — which is why writes are performed atomically.
    """
    src = tmp_path / "ESOL0253"
    _write_utf8_esol(src)
    original = src.read_bytes()

    from py_esol.core import encoding_converter

    real_open = encoding_converter.open if hasattr(encoding_converter, "open") else open

    def failing_open(path, *args, **kwargs):
        if encoding_converter._TMP_MARKER in str(path):
            raise OSError("Disk full (simulated)")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(encoding_converter, "open", failing_open, raising=False)

    ok, msg = convert_file(src, src)

    assert ok is False
    assert "Error" in msg
    assert src.read_bytes() == original, "Original was corrupted"
    assert [p.name for p in tmp_path.iterdir()] == ["ESOL0253"]


def test_collect_files_ignores_temporary_files(tmp_path: Path):
    (tmp_path / "ESOL0253").write_text("a", encoding="iso-8859-1")
    (tmp_path / "ESOL0253.convert-tmp-4711").write_text("b", encoding="iso-8859-1")

    found = [p.name for p in collect_files(tmp_path)]
    assert found == ["ESOL0253"]
