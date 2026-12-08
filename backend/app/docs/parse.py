"""PDF / DOCX / XLSX / CSV / TXT -> one common shape: addressable text segments + structured tables.
Every segment has a `ref` ('p2', 'AI Register!R3', a heading) so extracted facts can cite their evidence."""
import csv
import io
from dataclasses import dataclass, field
from pathlib import PurePath

from app.observability import metrics
from app.observability.trace import span_here, traced
SUPPORTED = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md"}


class ParseError(Exception):
    pass


@dataclass
class Segment:
    ref: str
    text: str


@dataclass
class Table:
    sheet: str
    header: list[str]
    rows: list[tuple[int, dict[str, str]]]   # (row number in source, {header: value})


@dataclass
class ParsedDoc:
    kind: str
    segments: list[Segment] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)

    def text_by_ref(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for s in self.segments:
            out[s.ref] = (out.get(s.ref, "") + " " + s.text).strip()
        return out

    def full_text(self) -> str:
        return "\n".join(s.text for s in self.segments)


def _cell(v) -> str:
    return "" if v is None else str(v).strip()


def _table_from_rows(sheet: str, raw_rows: list[list[str]], first_row_no: int = 1):
    """Header = first row with >= 2 non-empty cells. Returns (Table|None, segments)."""
    header_idx = next((i for i, r in enumerate(raw_rows) if sum(1 for c in r if c) >= 2), None)
    if header_idx is None:
        return None, []
    header = [h or f"col{j + 1}" for j, h in enumerate(raw_rows[header_idx])]
    rows, segs = [], []
    for i in range(header_idx + 1, len(raw_rows)):
        r = raw_rows[i]
        if not any(r):
            continue
        n = first_row_no + i
        rec = {header[j]: (r[j] if j < len(r) else "") for j in range(len(header))}
        rows.append((n, rec))
        segs.append(Segment(f"{sheet}!R{n}", "; ".join(f"{h}: {v}" for h, v in rec.items() if v)))
    return Table(sheet, header, rows), segs


def _parse_pdf(data: bytes) -> ParsedDoc:
    from pypdf import PdfReader
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(p.extract_text() or "").strip() for p in reader.pages]
    except Exception as e:
        raise ParseError(f"Unreadable PDF: {e}") from e
    if not any(pages):
        raise ParseError("PDF has no extractable text (scanned image?). OCR is not part of this MVP.")
    doc = ParsedDoc("pdf")
    for n, text in enumerate(pages, 1):
        for block in _blocks(text, 1500):
            doc.segments.append(Segment(f"p{n}", block))
    return doc


def _blocks(text: str, limit: int) -> list[str]:
    out, cur = [], ""
    for line in text.splitlines():
        if cur and len(cur) + len(line) + 1 > limit:
            out.append(cur)
            cur = ""
        cur = (cur + "\n" + line).strip() if cur else line
    if cur.strip():
        out.append(cur)
    return [b for b in out if b.strip()]


def _parse_docx(data: bytes) -> ParsedDoc:
    from docx import Document
    try:
        d = Document(io.BytesIO(data))
    except Exception as e:
        raise ParseError(f"Unreadable DOCX: {e}") from e
    doc = ParsedDoc("docx")
    heading = "body"
    for p in d.paragraphs:
        t = p.text.strip()
        if not t:
            continue
        if (p.style.name or "").lower().startswith(("heading", "title")):
            heading = t[:60]
        doc.segments.append(Segment(heading, t))
    for ti, tbl in enumerate(d.tables, 1):
        raw = [[_cell(c.text) for c in row.cells] for row in tbl.rows]
        table, segs = _table_from_rows(f"table{ti}", raw)
        if table:
            doc.tables.append(table)
            doc.segments.extend(segs)
    if not doc.segments:
        raise ParseError("DOCX contains no text.")
    return doc


def _parse_xlsx(data: bytes) -> ParsedDoc:
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise ParseError(f"Unreadable XLSX: {e}") from e
    doc = ParsedDoc("xlsx")
    for ws in wb.worksheets:
        raw = [[_cell(c) for c in row] for row in ws.iter_rows(values_only=True)]
        table, segs = _table_from_rows(ws.title, raw)
        if table:
            doc.tables.append(table)
            doc.segments.extend(segs)
    if not doc.segments:
        raise ParseError("Workbook has no usable rows.")
    return doc


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _parse_csv(data: bytes) -> ParsedDoc:
    raw = [[c.strip() for c in r] for r in csv.reader(io.StringIO(_decode(data)))]
    table, segs = _table_from_rows("csv", raw)
    if not table:
        raise ParseError("CSV has no header row with at least two columns.")
    return ParsedDoc("csv", segs, [table])


def _parse_text(data: bytes) -> ParsedDoc:
    text = _decode(data).strip()
    if not text:
        raise ParseError("File is empty.")
    doc = ParsedDoc("txt")
    for i, block in enumerate(_blocks(text, 1500), 1):
        doc.segments.append(Segment(f"part{i}", block))
    return doc


@traced("docs.parse", "tool", capture=False, otel=False)
def parse_document(data: bytes, filename: str) -> ParsedDoc:
    ext = PurePath(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise ParseError(f"Unsupported file type '{ext}'. Supported: {', '.join(sorted(SUPPORTED))}")
    with span_here("docs.parse") as span:
        span.set_attribute("doc.ext", ext)
        span.set_attribute("doc.bytes", len(data))
        try:
            doc = {".pdf": _parse_pdf, ".docx": _parse_docx, ".xlsx": _parse_xlsx, ".csv": _parse_csv,
                   ".txt": _parse_text, ".md": _parse_text}[ext](data)
        except ParseError:
            metrics.doc_parse_failures.add(1, {"ext": ext})
            raise
        span.set_attribute("doc.segments", len(doc.segments))
        return doc
