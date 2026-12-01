"""Split segments into overlapping chunks that fit the embedding model."""
import re
from dataclasses import dataclass

from .config import CHUNK_OVERLAP, CHUNK_SIZE


@dataclass(frozen=True)
class Chunk:
    text: str
    source: str
    location_type: str
    start: int  # first page or row in the chunk
    end: int    # last page or row (same as start for pages)


def split_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    """Cut at a paragraph, line, sentence or word boundary where possible."""
    text = text.strip()
    pieces = []
    start = 0
    longest = size + size // 4  # 1000 characters with the default size of 800
    while len(text) - start > longest:
        remaining = len(text) - start
        # If two chunks can finish the text, balance them to avoid a tiny tail.
        limit = size
        if remaining <= 2 * size - overlap:
            limit = min(size, (remaining + overlap) // 2 + 30)
        window = text[start:start + limit]
        cut = limit
        for separator in ("\n\n", "\n", ". ", " "):
            position = window.rfind(separator)
            if position >= limit * 0.9 or (limit == size and position >= limit * 0.7):
                cut = position + len(separator)
                break
        pieces.append(text[start:start + cut].strip())
        next_start = start + max(cut - overlap, 1)
        space = text.find(" ", next_start, start + cut)  # begin on a whole word
        start = space + 1 if space != -1 else next_start
    tail = text[start:].strip()
    if tail:
        pieces.append(tail)
    return pieces


def search_units(text, location_type="page", min_chars=30):
    """Sentences or CSV rows inside a chunk, used to match narrow questions."""
    if location_type == "row":
        pattern = r"\n+"
    else:
        text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)  # rejoin wrapped PDF lines
        pattern = r"(?<=[.!?])\s+|\n{2,}"
    parts = (p.strip() for p in re.split(pattern, text))
    return [p for p in dict.fromkeys(parts) if len(p) >= min_chars]


def _fit_tokens(text, count_tokens, max_tokens):
    """Split further if a dense piece exceeds the embedding model's token limit."""
    if count_tokens is None or count_tokens(text) <= max_tokens or len(text) < 2:
        return [text]
    size = max(len(text) // 2 + 40, 1) if len(text) > 160 else max(len(text) // 2, 1)
    parts = split_text(text, size=size, overlap=min(40, size // 4))
    return [p for part in parts for p in _fit_tokens(part, count_tokens, max_tokens)]


def _group_rows(segments, size):
    """Join consecutive CSV rows without cutting a row; repeat one row as overlap."""
    groups, current = [], []

    def length(items):
        return sum(len(s.text) + 1 for s in items)

    for segment in segments:
        if current and length(current + [segment]) > size:
            groups.append(current)
            last = current[-1]
            current = [last] if len(last.text) + len(segment.text) < size else []
        current.append(segment)
    if current:
        groups.append(current)
    return groups


def chunk_segments(segments, count_tokens=None, max_tokens=256,
                   size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    chunks = []
    rows = [s for s in segments if s.location_type == "row"]
    for group in _group_rows(rows, size):
        text = "\n".join(s.text for s in group)
        parts = [text] if len(text) <= size else split_text(text, size, overlap)
        for part in parts:
            for piece in _fit_tokens(part, count_tokens, max_tokens):
                chunks.append(Chunk(piece, group[0].source, "row",
                                    group[0].number, group[-1].number))
    for segment in segments:
        if segment.location_type == "row":
            continue
        for part in split_text(segment.text, size, overlap):
            for piece in _fit_tokens(part, count_tokens, max_tokens):
                chunks.append(Chunk(piece, segment.source, segment.location_type,
                                    segment.number, segment.number))
    return chunks
