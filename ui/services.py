"""What the interface needs from the pipeline. No RAG logic lives here."""
import logging
import re
import threading
from pathlib import Path

from assistant import config
from assistant.citations import UNKNOWN
from assistant.display import chunk_rows
from assistant.guardrails import contains_banned_word, load_banned_words, redact
from assistant.llm import LLMError
from assistant.loaders import LOADERS
from assistant.locations import format_location
from assistant.pipeline import MAX_QUESTION_CHARS, NOT_FOUND, REFUSAL, TOO_LONG, UNVERIFIED

from .components import split_citations

log = logging.getLogger(__name__)

STAGES = {"reading": "Reading and chunking", "embedding": "Generating embeddings",
          "saving": "Saving to ChromaDB"}


class GeminiMonitor:
    """Reports Gemini's state from real requests only; it never sends its own."""

    def __init__(self, generate):
        self._generate = generate
        self.last = None  # None, "ok" or "error"

    def __call__(self, question, hits):
        try:
            reply = self._generate(question, hits)
        except LLMError:
            self.last = "error"
            raise
        self.last = "ok"
        return reply

    def status(self):
        if not config.gemini_api_key():
            return ("error", "API key missing")
        if self.last == "ok":
            return ("ok", "Connected")
        if self.last == "error":
            return ("error", "Last request failed")
        return ("idle", "Key set, not tested yet")


def snapshot(pipeline):
    """The knowledge base, read once per screen refresh."""
    words = load_banned_words(pipeline.banned_words_file)
    documents = []
    with pipeline.store.lock:
        for entry in pipeline.store.summary():
            numbers = sorted(entry["numbers"])
            location = format_location({"location_type": entry["type"],
                                        "start": numbers[0], "end": numbers[-1]})
            digests = [d for d, name in pipeline.store.versions(entry["source"]).items()
                       if name == entry["source"]]
            documents.append({
                "id": digests[0] if digests else "", "source": entry["source"],
                "name": redact(entry["source"], words), "chunks": entry["chunks"],
                "location": location[:1].upper() + location[1:]})
    return documents


def remove_document(pipeline, digest):
    """Delete one stored file. Returns its displayable name, or None if it is gone."""
    for document in snapshot(pipeline):
        if digest and document["id"] == digest:
            with pipeline.store.lock:
                pipeline.store.delete(digest)
            return document["name"]
    return None


def classify(detail):
    """The kind of an ingestion message, from the text after the file name."""
    if re.match(r"(added \d+|replaced the older version)|removed the old version", detail):
        return "success"
    if detail.startswith("skipped"):
        return "skipped"
    if detail.startswith("failed"):
        return "failed"
    return "attention"


def ingest(pipeline, paths, replace, on_stage=None):
    """[(kind, shown name, detail)] in upload order."""
    messages = pipeline.ingest(paths, replace=replace, on_stage=on_stage)
    words = load_banned_words(pipeline.banned_words_file)
    results = []
    for number, (path, message) in enumerate(zip(paths, messages), start=1):
        name = Path(path).name
        shown = f"File {number}" if contains_banned_word(name, words) else name
        detail = message[len(shown) + 2:] if message.startswith(shown + ": ") else message
        kind = classify(detail)
        detail = re.sub(r"^failed\. ", "", detail)
        results.append((kind, shown, detail[:1].upper() + detail[1:]))
    return results


def reply_kind(reply):
    if reply == REFUSAL:
        return "blocked"
    if reply in (NOT_FOUND, UNKNOWN):
        return "unknown"
    if reply in (UNVERIFIED, TOO_LONG) or reply.startswith("Please "):
        return "warning"
    if reply.startswith(("The Gemini API key is not set", "Gemini request failed (",
                         "Gemini returned an empty answer", "Something went wrong.")):
        return "problem"
    return "answer"


def ask(pipeline, question):
    """One assistant message, plus the source cards for it."""
    try:
        reply, hits = pipeline.answer(question)
    except Exception:
        log.exception("Could not answer a question")
        reply, hits = "Something went wrong. Check the server log.", []
    message = {"role": "assistant", "text": reply, "kind": reply_kind(reply),
               "hits": [{k: h[k] for k in ("source", "location_type", "start", "end")} for h in hits]}
    cards = chunk_rows(hits, load_banned_words(pipeline.banned_words_file),
                       format_location) if hits else []
    cited = []
    if message["kind"] == "answer":
        cited = sorted({r for _, ranks in split_citations(reply, hits)[1] for r in ranks})
    return message, cards, cited


def shorten(question):
    """Don't send huge input back to the browser."""
    return question if len(question) <= MAX_QUESTION_CHARS else question[:200] + "..."


def _candidates(source, texts):
    """Possible questions, taken from a document's own terms and headings."""
    if source.lower().endswith(".csv"):
        for text in texts:
            for line in text.splitlines():
                match = re.match(r"[^:;]{1,30}: ([^;]{3,40});", line)
                if match:
                    yield f"What is {match.group(1).strip()}?"
        return
    joined = "\n".join(texts)
    titles = re.findall(r"(?m)^#{2,3}[ \t]+(.{3,50})$", joined)
    first = texts[0].lstrip("# ").split("\n", 1)[0].strip()
    for title in titles + [first]:
        title = re.sub(r"\s*\([^)]*\)", "", title).strip()
        if 3 <= len(title) <= 50 and not title.endswith((".", ":", "?")):
            yield f'What can you tell me about "{title}"?'


class Suggestions:
    """Up to four questions that local retrieval can match to their document.
    Cached until the knowledge base changes. Gemini is never called."""

    def __init__(self, pipeline, limit=4):
        self.pipeline, self.limit = pipeline, limit
        self._key, self._value = None, []
        self._lock = threading.Lock()

    def get(self, documents):
        key = (tuple(sorted(d["id"] for d in documents)),
               tuple(load_banned_words(self.pipeline.banned_words_file)))
        with self._lock:
            if key != self._key:
                self._key, self._value = key, self._build(documents, key[1])
            return list(self._value)

    def _verified(self, source, texts, words):
        for tries, question in enumerate(_candidates(source, texts)):
            if tries >= 6:
                return
            if contains_banned_word(question, words):
                continue
            hits = self.pipeline.retrieve(question)
            if hits and hits[0]["source"] == source:
                yield question

    def _build(self, documents, words):
        pools = []
        for document in documents[:8]:
            got = self.pipeline.store.collection.get(
                where={"file_hash": document["id"]}, include=["documents", "metadatas"])
            ordered = sorted(zip(got["metadatas"], got["documents"]),
                             key=lambda pair: pair[0]["chunk_index"])
            if ordered:
                pools.append(self._verified(document["source"], [t for _, t in ordered], words))
        found = []
        while pools and len(found) < self.limit:  # take turns between documents
            for pool in list(pools):
                question = next(pool, None)
                if question is None:
                    pools.remove(pool)
                elif question not in found and len(found) < self.limit:
                    found.append(question)
        return found


def settings_rows(pipeline):
    words = load_banned_words(pipeline.banned_words_file)
    return [
        ("Language model", [("Gemini model", config.GEMINI_MODEL),
                            ("API key", "Configured" if config.gemini_api_key() else "Not set")]),
        ("Retrieval", [("Passages per question", pipeline.top_k),
                       ("Minimum similarity", f"{pipeline.min_similarity:.2f}"),
                       ("Vector store", "ChromaDB, persistent on this server")]),
        ("Indexing", [("Embedding model", config.EMBEDDING_MODEL.split("/")[-1]),
                      ("Chunk size", f"About {config.CHUNK_SIZE} characters, {config.CHUNK_OVERLAP} overlap")]),
        ("Uploads and safety", [("Formats", ", ".join(s[1:].upper() for s in LOADERS)),
                                ("Maximum file size", f"{config.MAX_FILE_MB} MB"),
                                ("Blocked words and phrases", len(words))]),
    ]
