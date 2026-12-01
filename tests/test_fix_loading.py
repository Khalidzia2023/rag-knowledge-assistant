"""Regression tests: DOCX content that was dropped, and invalid input handling."""
import subprocess
import sys
import zipfile

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls
from pypdf import PdfWriter

from assistant import loaders
from assistant.loaders import LoadError, load_file
from assistant.pipeline import Pipeline
from assistant.store import KnowledgeStore
from conftest import ROOT


def text_of(path):
    return "\n".join(s.text for s in load_file(path))


def wrap_in_content_control(element):
    control, content = OxmlElement("w:sdt"), OxmlElement("w:sdtContent")
    element.addprevious(control)
    content.append(element)
    control.append(content)


def test_nested_tables(tmp_path):
    document = Document()
    cell = document.add_table(rows=1, cols=2).rows[0].cells[0]
    cell.text = "outer"
    inner = cell.add_table(rows=1, cols=1).rows[0].cells[0]
    inner.text = "NESTED"
    inner.add_table(rows=1, cols=1).rows[0].cells[0].text = "DEEPER"
    document.save(tmp_path / "n.docx")
    got = text_of(tmp_path / "n.docx")
    assert all(got.count(w) == 1 for w in ("outer", "NESTED", "DEEPER"))


def test_content_controls_at_every_level(tmp_path):
    document = Document()
    document.add_paragraph("before")
    wrap_in_content_control(document.add_paragraph("BLOCK_CONTROL")._p)
    paragraph = document.add_paragraph("inline ")
    wrap_in_content_control(paragraph.add_run("INLINE_CONTROL")._r)
    table = document.add_table(rows=2, cols=2)
    for r in range(2):
        for c in range(2):
            table.rows[r].cells[c].text = f"cell{r}{c}"
    cell, row = table.rows[0].cells[1]._tc, table.rows[1]._tr
    wrap_in_content_control(cell)
    wrap_in_content_control(row)
    wrap_in_content_control(table._tbl)
    document.save(tmp_path / "c.docx")
    assert text_of(tmp_path / "c.docx") == (
        "before\nBLOCK_CONTROL\ninline INLINE_CONTROL\ncell00 | cell01\ncell10 | cell11")


def test_headers_and_footers_including_tables_and_first_page(tmp_path):
    document = Document()
    document.add_paragraph("body")
    section = document.sections[0]
    section.header.paragraphs[0].text = "MAIN_HEADER"
    section.footer.add_table(1, 1, 1000000).rows[0].cells[0].text = "FOOTER_TABLE"
    section.different_first_page_header_footer = True
    section.first_page_header.paragraphs[0].text = "FIRST_HEADER"
    document.add_section(WD_SECTION.NEW_PAGE)  # linked: must not repeat the headers
    document.add_paragraph("second")
    document.save(tmp_path / "h.docx")
    segments = load_file(tmp_path / "h.docx")
    got = "\n".join(s.text for s in segments)
    for word in ("MAIN_HEADER", "FOOTER_TABLE", "FIRST_HEADER"):
        assert got.count(word) == 1
    assert "Header: MAIN_HEADER" in segments[0].text and segments[1].text == "second"


def test_section_breaks_set_page_numbers(tmp_path):
    document = Document()
    document.add_paragraph("one")
    document.add_section(WD_SECTION.NEW_PAGE)
    document.add_paragraph("two")
    document.add_section(WD_SECTION.CONTINUOUS)
    document.add_paragraph("still two")
    document.sections[1].header.is_linked_to_previous = False
    document.sections[1].header.paragraphs[0].text = "PART_TWO"
    document.save(tmp_path / "s.docx")
    pages = {s.number: s.text for s in load_file(tmp_path / "s.docx")}
    assert list(pages) == [1, 2] and "still two" in pages[2]
    assert pages[2].startswith("Header: PART_TWO")


def test_tracked_deletions_are_not_loaded(tmp_path):
    document = Document()
    paragraph = document.add_paragraph("kept ")
    paragraph._p.append(parse_xml(
        f'<w:del {nsdecls("w")} w:id="1"><w:r><w:delText>REMOVED</w:delText></w:r></w:del>'))
    document.save(tmp_path / "d.docx")
    assert text_of(tmp_path / "d.docx") == "kept"


@pytest.mark.parametrize("name,data,message", [
    ("empty.txt", b"", "empty"),
    ("binary.txt", bytes([0, 1, 2, 200]) * 50, "binary"),
    ("controls.md", b"\x01\x02\x03\x04text" * 20, "text file"),
    ("utf16.txt", "hello world".encode("utf-16-le"), "UTF-16"),
    ("odd.txt", b"abc \x81 def", "encoding"),
    ("fake.pdf", b"just text", "valid PDF"),
    ("broken.pdf", b"%PDF-1.7\ngarbage", "could not be read|No text"),
    ("fake.docx", b"just text", "valid .docx"),
    ("headeronly.csv", b"term,definition\n", "no data rows"),
    ("quote.csv", b'a,b\n"unterminated,1\n', "quotation"),
    ("dupes.csv", b"a,a\n1,2\n", "same header"),
    ("noname.csv", b"a,\n1,2\n", "no header name"),
])
def test_invalid_files_give_specific_errors(tmp_path, name, data, message):
    (tmp_path / name).write_bytes(data)
    with pytest.raises(LoadError, match=message):
        load_file(tmp_path / name)


def test_other_zip_renamed_to_docx(tmp_path):
    with zipfile.ZipFile(tmp_path / "z.docx", "w") as archive:
        archive.writestr("a.txt", "x")
    with pytest.raises(LoadError, match="valid .docx"):
        load_file(tmp_path / "z.docx")


def test_protected_and_scanned_pdf(tmp_path):
    for name, secret in (("locked.pdf", "test-only"), ("scan.pdf", None)):
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        if secret:
            writer.encrypt(secret, algorithm="RC4-128")
        writer.write(tmp_path / name)
    with pytest.raises(LoadError, match="password-protected"):
        load_file(tmp_path / "locked.pdf")
    with pytest.raises(LoadError, match="OCR"):
        load_file(tmp_path / "scan.pdf")


def test_size_limits(tmp_path, monkeypatch):
    (tmp_path / "big.txt").write_text("word " * 100)
    monkeypatch.setattr(loaders, "MAX_TEXT_CHARS", 100)
    with pytest.raises(LoadError, match="Split it"):
        load_file(tmp_path / "big.txt")
    Document().save(tmp_path / "w.docx")
    monkeypatch.setattr(loaders, "MAX_DOCX_BYTES", 100)
    with pytest.raises(LoadError, match="uncompressed"):
        load_file(tmp_path / "w.docx")


@pytest.mark.parametrize("data", [b"term;definition\nA;first, with comma\n",
                                  b"term\tdefinition\nA\tfirst, with comma\n"])
def test_semicolon_and_tab_csv(tmp_path, data):
    (tmp_path / "s.csv").write_bytes(data)
    assert text_of(tmp_path / "s.csv") == "term: A; definition: first, with comma"


def test_large_csv_cell_and_trailing_empty_column(tmp_path):
    (tmp_path / "c.csv").write_text("a,b,\n" + "x" * 140000 + ",1,\n")
    assert text_of(tmp_path / "c.csv").endswith("; b: 1")


def test_error_message_reaches_the_user(tmp_path, embedder):
    (tmp_path / "fake.pdf").write_bytes(b"text")
    message = Pipeline(embedder, KnowledgeStore(tmp_path / "db")).ingest([tmp_path / "fake.pdf"])[0]
    assert message == "fake.pdf: failed. This isn't a valid PDF file, although its name ends in .pdf."


def test_bad_similarity_setting_gives_clear_error():
    result = subprocess.run(
        [sys.executable, "-B", "-c", "import assistant.config"], cwd=ROOT,
        env={**__import__("os").environ, "MIN_SIMILARITY": "high"},
        capture_output=True, text=True)
    assert result.returncode != 0 and "MIN_SIMILARITY must be a number" in result.stderr
