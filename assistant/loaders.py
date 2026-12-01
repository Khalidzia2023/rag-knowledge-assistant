"""One loader per file type. Each returns a list of Segments with provenance."""
import csv
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from pypdf import PdfReader

MAX_TEXT_CHARS = 2_000_000            # extracted text per file
MAX_DOCX_BYTES = 100 * 1024 * 1024    # uncompressed size of a .docx


class LoadError(ValueError):
    """A file problem, described in words that are safe to show to the user."""


@dataclass(frozen=True)
class Segment:
    text: str
    source: str
    location_type: str  # "page" or "row"
    number: int         # 1-based


def load_pdf(path):
    path = Path(path)
    with open(path, "rb") as handle:
        if b"%PDF-" not in handle.read(1024):
            raise LoadError("This isn't a valid PDF file, although its name ends in .pdf.")
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise LoadError("This PDF is password-protected. Remove the protection first.")
        segments = []
        for number, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                segments.append(Segment(text, path.name, "page", number))
    except LoadError:
        raise
    except Exception as error:
        raise LoadError("The PDF could not be read. It may be damaged or use "
                        f"unsupported encryption ({type(error).__name__}).") from error
    if not segments:
        raise LoadError("No text found in this PDF. Scanned pages need OCR first.")
    return segments


# Wrappers such as content controls (w:sdt) are walked like any other element.
# These hold deleted, moved-away or duplicate fallback text.
_SKIP = {qn("w:del"), qn("w:moveFrom"), qn("w:sdtPr"), qn("w:pPr"), qn("w:rPr"),
         "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"}


def _find_inside(element, tag):
    """Rows or cells, including ones wrapped in content controls."""
    for child in element.iterchildren():
        if child.tag == tag:
            yield child
        elif child.tag not in _SKIP and child.tag not in (qn("w:tbl"), qn("w:p")):
            yield from _find_inside(child, tag)


class _DocxText:
    """Collects text in reading order, split into pages."""

    def __init__(self, use_rendered, count_breaks, on_section_end=None):
        self.use_rendered = use_rendered
        self.count_breaks = count_breaks
        self.on_section_end = on_section_end
        self.pages, self.page, self.buffer = {}, 1, []

    def flush(self):
        text = "".join(self.buffer).strip()
        if text:
            self.pages[self.page] = (self.pages.get(self.page, "") + "\n" + text).strip()
        self.buffer.clear()

    def new_page(self):
        self.flush()
        self.page += 1

    def walk(self, element):
        tag = element.tag
        if tag in _SKIP:
            return
        if tag == qn("w:p"):
            self.paragraph(element)
        elif tag == qn("w:tbl"):
            self.table(element)
        elif tag == qn("w:t"):
            self.buffer.append(element.text or "")
        elif tag == qn("w:tab"):
            self.buffer.append("\t")
        elif tag == qn("w:lastRenderedPageBreak"):
            if self.use_rendered:
                self.new_page()
        elif tag == qn("w:br") and element.get(qn("w:type")) == "page":
            if self.count_breaks:
                self.new_page()
        elif tag in (qn("w:br"), qn("w:cr")):
            self.buffer.append("\n")
        else:
            for child in element.iterchildren():
                self.walk(child)

    def paragraph(self, element):
        properties = element.find(qn("w:pPr"))
        if self.count_breaks and properties is not None:
            before = properties.find(qn("w:pageBreakBefore"))
            if before is not None and before.get(qn("w:val")) not in ("0", "false", "off"):
                self.new_page()
        if self.buffer and not self.buffer[-1].endswith(("\n", " | ")):
            self.buffer.append("\n")  # for example a text box inside a paragraph
        for child in element.iterchildren():
            self.walk(child)
        self.buffer.append("\n")
        if (self.on_section_end and properties is not None
                and properties.find(qn("w:sectPr")) is not None):
            self.on_section_end()

    def table(self, element):
        for row in _find_inside(element, qn("w:tr")):
            for index, cell in enumerate(_find_inside(row, qn("w:tc"))):
                if index:
                    self.buffer.append(" | ")
                mark, page = len(self.buffer), self.page
                for child in cell.iterchildren():
                    self.walk(child)  # paragraphs and nested tables
                if self.page == page:  # keep one cell on one line
                    cell_text = " ".join("".join(self.buffer[mark:]).split("\n")).strip()
                    self.buffer[mark:] = [cell_text]
            self.buffer.append("\n")


def _header_footer_text(document, section):
    """Text of the headers and footers this section actually shows."""
    parts = [("Header", section.header), ("Footer", section.footer)]
    if section.different_first_page_header_footer:
        parts += [("Header", section.first_page_header), ("Footer", section.first_page_footer)]
    if document.settings.odd_and_even_pages_header_footer:
        parts += [("Header", section.even_page_header), ("Footer", section.even_page_footer)]
    found = []
    for kind, part in parts:
        if part.is_linked_to_previous:  # nothing of its own
            continue
        reader = _DocxText(use_rendered=False, count_breaks=False)
        for child in part._element.iterchildren():
            reader.walk(child)
        reader.flush()
        if reader.pages:
            found.append((kind, f"{kind}: {reader.pages[1]}"))
    return found


def _read_docx(path):
    document = Document(path)
    body = document.element.body
    use_rendered = next(body.iter(qn("w:lastRenderedPageBreak")), None) is not None
    sections = list(document.sections)
    starts = {0: 1}  # section index -> first page
    current = [0]
    reader = _DocxText(use_rendered, count_breaks=not use_rendered)

    def section_end():
        current[0] += 1
        if current[0] < len(sections):
            if not use_rendered and sections[current[0]].start_type != WD_SECTION.CONTINUOUS:
                reader.new_page()
            starts[current[0]] = reader.page

    reader.on_section_end = section_end
    for child in body.iterchildren():
        reader.walk(child)
    reader.flush()

    # Headers and footers repeat on many pages. Each distinct one is stored once,
    # with the first page of the section that defines it.
    headers, footers, seen = {}, {}, set()
    for index, section in enumerate(sections):
        for kind, text in _header_footer_text(document, section):
            if text not in seen:
                seen.add(text)
                target = headers if kind == "Header" else footers
                target.setdefault(starts.get(index, reader.page), []).append(text)
    result = {}
    for page in sorted(set(reader.pages) | set(headers) | set(footers)):
        pieces = headers.get(page, []) + [reader.pages.get(page, "")] + footers.get(page, [])
        result[page] = "\n".join(p for p in pieces if p)
    return result


def load_docx(path):
    """Word files do not store a reliable page layout. Pages are counted from the
    markers Word saves when it renders a file, or else from manual page breaks
    and section breaks."""
    path = Path(path)
    not_docx = ("This isn't a valid .docx file. It may be damaged, password-protected "
                "or an old .doc file that was renamed.")
    try:
        with zipfile.ZipFile(path) as archive:
            if "word/document.xml" not in archive.namelist():
                raise LoadError(not_docx)
            if sum(i.file_size for i in archive.infolist()) > MAX_DOCX_BYTES:
                raise LoadError("This Word file is too large once uncompressed.")
        pages = _read_docx(path)
    except LoadError:
        raise
    except zipfile.BadZipFile as error:
        raise LoadError(not_docx) from error
    except Exception as error:
        raise LoadError(f"The Word file could not be read ({type(error).__name__}). "
                        "Try opening and saving it again.") from error
    return [Segment(text, path.name, "page", n) for n, text in pages.items()]


def _read_text(path):
    data = Path(path).read_bytes()
    resave = "Save it as UTF-8 text and upload it again."
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            text = data.decode("utf-16")
        except UnicodeDecodeError as error:
            raise LoadError(f"The UTF-16 text is damaged. {resave}") from error
    elif b"\x00" in data:
        raise LoadError("This looks like a binary file, or UTF-16 text without a "
                        f"byte-order mark. {resave}")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text = data.decode("cp1252")  # common for files saved on Windows
            except UnicodeDecodeError as error:
                raise LoadError(f"The text encoding isn't supported. {resave}") from error
    controls = sum(1 for c in text if ord(c) < 32 and c not in "\t\n\r\f")
    if "\x00" in text or controls > max(2, len(text) // 100):
        raise LoadError(f"This doesn't look like a text file. {resave}")
    return text


def load_text(path):
    """TXT and Markdown. A form feed starts a new page; otherwise it is page 1."""
    path = Path(path)
    text = _read_text(path).replace("\r\n", "\n").replace("\r", "\n")
    return [
        Segment(part.strip(), path.name, "page", number)
        for number, part in enumerate(text.split("\f"), start=1)
        if part.strip()
    ]


def load_csv(path):
    """One segment per data row. Row 1 is the first row after the header.
    The separator may be a comma, semicolon or tab."""
    path = Path(path)
    text = _read_text(path)
    if not text.strip():
        raise LoadError("The file is empty.")
    first_line = text.lstrip().splitlines()[0]
    delimiter = max(",;\t", key=lambda d: len(next(csv.reader([first_line], delimiter=d))))
    csv.field_size_limit(MAX_TEXT_CHARS)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        rows = [row for row in reader]
    except csv.Error as error:
        raise LoadError(f"The CSV couldn't be read near line {reader.line_num}: {error}. "
                        "Check for unmatched quotation marks.") from error
    while rows and not any(v.strip() for v in rows[0]):
        rows.pop(0)
    headers = [h.strip() for h in rows[0]]
    named = [h.casefold() for h in headers if h]
    if len(named) != len(set(named)):
        raise LoadError("Two CSV columns have the same header name. Give each column "
                        "a different name (the first row must be a header row).")
    segments = []
    for number, row in enumerate(rows[1:], start=1):
        fields, extra = [], []
        for index, value in enumerate(row):
            value = value.strip()
            if not value:
                continue
            if index >= len(headers):  # more values than headers
                extra.append(value)
            elif not headers[index]:
                raise LoadError(f"CSV column {index + 1} has data but no header name.")
            else:
                fields.append(f"{headers[index]}: {value}")
        if extra:
            fields.append(f"extra: {', '.join(extra)}")
        if fields:
            segments.append(Segment("; ".join(fields), path.name, "row", number))
    if not segments:
        raise LoadError("The CSV has a header row but no data rows. The first row is "
                        "always treated as the header.")
    return segments


LOADERS = {
    ".pdf": load_pdf,
    ".docx": load_docx,
    ".txt": load_text,
    ".md": load_text,
    ".csv": load_csv,
}


def load_file(path):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in LOADERS:
        raise LoadError(f"Unsupported file type '{suffix}'. Use {', '.join(LOADERS)}.")
    if path.stat().st_size == 0:
        raise LoadError("The file is empty.")
    segments = LOADERS[suffix](path)
    if not segments:
        raise LoadError("No readable text found in this file.")
    if sum(len(s.text) for s in segments) > MAX_TEXT_CHARS:
        raise LoadError(f"The file contains more than {MAX_TEXT_CHARS:,} characters of "
                        "text. Split it into smaller files.")
    return segments
