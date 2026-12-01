import pytest
from docx import Document
from docx.enum.text import WD_BREAK
from docx.oxml import OxmlElement
from pypdf import PdfWriter

from assistant.loaders import load_file
from conftest import ROOT

SAMPLE = ROOT / "sample_docs"


@pytest.mark.parametrize("name,kind,numbers,phrase", [
    ("ml_fundamentals.pdf", "page", [1, 2], "Overfitting"),
    ("neural_networks.docx", "page", [1, 2], "backpropagation"),
    ("rag_guide.md", "page", [1], "ChromaDB"),
    ("ml_glossary.csv", "row", list(range(1, 16)), "Fine-tuning"),
])
def test_sample_files(name, kind, numbers, phrase):
    segments = load_file(SAMPLE / name)
    assert [s.number for s in segments] == numbers
    assert all(s.source == name and s.location_type == kind for s in segments)
    assert phrase in " ".join(s.text for s in segments)


def test_pdf_page_metadata_matches_content():
    pages = load_file(SAMPLE / "ml_fundamentals.pdf")
    assert "Reinforcement" in pages[0].text and "Overfitting" in pages[1].text


def test_txt_form_feed_and_windows_line_endings(tmp_path):
    path = tmp_path / "notes.TXT"
    path.write_bytes(b"first\r\nline\fsecond page")
    assert [(s.number, s.text) for s in load_file(path)] == [(1, "first\nline"), (2, "second page")]


def test_windows_cp1252_and_utf8_bom(tmp_path):
    (tmp_path / "a.txt").write_bytes("café – ok".encode("cp1252"))
    (tmp_path / "b.csv").write_bytes(b"\xef\xbb\xbfterm,definition\r\nA,B\r\n")
    assert load_file(tmp_path / "a.txt")[0].text == "café – ok"
    assert load_file(tmp_path / "b.csv")[0].text == "term: A; definition: B"


def test_csv_multiline_cells_blank_values_and_extra_columns(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text('a,b\n"two\nlines",\n1,2,3\n,\n', encoding="utf-8")
    assert [(s.number, s.text) for s in load_file(path)] == [
        (1, "a: two\nlines"), (2, "a: 1; b: 2; extra: 3")]


def test_docx_table_is_loaded_in_order(tmp_path):
    document = Document()
    document.add_paragraph("before")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "left", "right"
    document.add_paragraph("after")
    document.save(tmp_path / "t.docx")
    assert load_file(tmp_path / "t.docx")[0].text == "before\nleft | right\nafter"


def test_docx_rendered_page_markers_are_not_double_counted(tmp_path):
    document = Document()
    document.add_paragraph("one").add_run().add_break(WD_BREAK.PAGE)
    run = document.add_paragraph().add_run()
    run._r.append(OxmlElement("w:lastRenderedPageBreak"))
    run.add_text("two")
    document.save(tmp_path / "r.docx")
    assert [(s.number, s.text) for s in load_file(tmp_path / "r.docx")] == [(1, "one"), (2, "two")]


def test_unsupported_empty_and_scanned_files(tmp_path):
    (tmp_path / "a.xlsx").write_bytes(b"x")
    (tmp_path / "empty.txt").write_text("   ")
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(tmp_path / "scan.pdf")
    for name in ("a.xlsx", "empty.txt", "scan.pdf"):
        with pytest.raises(ValueError):
            load_file(tmp_path / name)
