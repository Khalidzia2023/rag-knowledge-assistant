"""Ingestion, retrieval and question answering."""
import logging
from pathlib import Path

from . import config
from .chunking import chunk_segments, search_units
from .citations import resolve_citations
from .guardrails import contains_banned_word, load_banned_words
from .llm import LLMError, generate_answer
from .loaders import load_file
from .locations import format_location  # noqa: F401 (used by app.py and scripts)
from .store import KnowledgeStore, file_hash, name_key
from .textclean import to_plain_text

log = logging.getLogger(__name__)

NOT_FOUND = "I couldn't find the answer in the documents."
REFUSAL = ("Sorry, I can't help with that because it involves a blocked word. "
           "Please rephrase your question.")
UNVERIFIED = ("I couldn't verify the sources cited in the model's answer, so it isn't "
              "shown. The retrieved chunks are listed below.")
TOO_LONG = "The model's answer was far longer than allowed, so it isn't shown. Please try again."
MAX_QUESTION_CHARS = 1000
MAX_ANSWER_CHARS = 4000


class Pipeline:
    def __init__(self, embedder, store=None, top_k=config.TOP_K,
                 min_similarity=config.MIN_SIMILARITY, generate=generate_answer,
                 banned_words_file=config.BANNED_WORDS_FILE):
        self.embedder = embedder
        self.generate = generate
        self.banned_words_file = banned_words_file
        self.store = store or KnowledgeStore(config.CHROMA_DIR)
        self.top_k = top_k
        self.min_similarity = min_similarity

    def ingest_file(self, path, replace=False, on_stage=None):
        """Store one file. A stored file with the same name but different content
        is only removed when replace is True. on_stage, if given, is called with
        "reading", "embedding" or "saving" as each step starts."""
        report = on_stage or (lambda stage: None)
        path = Path(path)
        name = path.name
        if contains_banned_word(name, load_banned_words(self.banned_words_file)):
            raise ValueError("Rejected: the file name contains a blocked word. Rename it.")
        if path.stat().st_size > config.MAX_FILE_MB * 1024 * 1024:
            raise ValueError(f"File is larger than {config.MAX_FILE_MB} MB.")
        digest = file_hash(path)
        with self.store.lock:
            self.store.recover()
            existing = self.store.find_complete(digest)
            older = [h for h in self.store.versions(name) if h != digest]
            if existing:
                if not older:
                    note = "" if existing == name else f" as '{existing}'"
                    return f"{name}: skipped, this content is already stored{note}."
                if not replace:
                    return (f"{name}: not updated. This content is already stored as "
                            f"'{existing}', but the stored '{name}' still has different "
                            f"content. To remove that old version, tick Replace and ingest again.")
                for old in older:
                    self.store.delete(old)
                return (f"{name}: removed the old version. The new content is already "
                        f"stored as '{existing}', so it wasn't stored twice.")
            if older and not replace:
                return (f"{name}: not stored. A different file with this name is already in "
                        f"the knowledge base. To replace it, tick Replace and ingest again, "
                        f"or rename your file.")
            report("reading")
            chunks = chunk_segments(load_file(path), self.embedder.count_tokens,
                                    config.MAX_TOKENS)
            report("embedding")
            embeddings = self.embedder.encode(c.text for c in chunks)
            texts = [(i, text) for i, c in enumerate(chunks)
                     for text in search_units(c.text, c.location_type)]
            vectors = self.embedder.encode(text for _, text in texts) if texts else []
            units = [(i, text, vector) for (i, text), vector in zip(texts, vectors)]
            report("saving")
            self.store.add_file(digest, chunks, embeddings, units)
            for old in older:  # only after the new version is safely stored
                self.store.delete(old)
        action = "replaced the older version with" if older else "added"
        return f"{name}: {action} {len(chunks)} chunks."

    def ingest(self, paths, replace=False, on_stage=None):
        """Ingest several files; one bad file does not stop the others.
        on_stage, if given, is called with (file_number, shown_name, stage)."""
        words = load_banned_words(self.banned_words_file)
        messages, batch = [], {}
        for number, path in enumerate(paths, start=1):
            name = Path(path).name
            shown = f"File {number}" if contains_banned_word(name, words) else name
            try:
                key, digest = name_key(name), file_hash(path)
                if batch.setdefault(key, digest) != digest:
                    messages.append(f"{shown}: not stored. Another file in this upload has "
                                    f"the same name. Rename one of them.")
                    continue
                report = None
                if on_stage:
                    def report(stage, number=number, shown=shown):
                        on_stage(number, shown, stage)
                message = self.ingest_file(path, replace, report)
            except ValueError as error:
                message = f"{shown}: failed. {error}"
            except Exception as error:
                log.exception("Could not ingest a file")
                message = (f"{shown}: failed because of an unexpected error "
                           f"({type(error).__name__}). See the server log.")
            # A message may name another stored file, so check it too.
            messages.append(f"{shown}: details hidden because they contain a blocked word."
                            if contains_banned_word(message, words) else message)
        return messages

    def retrieve(self, question):
        """Top-k chunks that pass the similarity threshold."""
        embedding = self.embedder.encode([question])[0]
        with self.store.lock:  # never search a half-finished replacement
            hits = self.store.query(embedding, self.top_k)
        return [h for h in hits if h["similarity"] >= self.min_similarity]

    def answer(self, question):
        """Returns (reply, retrieved_chunks)."""
        question = question.strip()
        if not question:
            return "Please type a question.", []
        # Length first: very long input is rejected without being processed.
        if len(question) > MAX_QUESTION_CHARS:
            return f"Please keep questions under {MAX_QUESTION_CHARS} characters.", []
        banned = load_banned_words(self.banned_words_file)  # re-read so edits apply
        if contains_banned_word(question, banned):
            return REFUSAL, []
        hits = self.retrieve(question)
        if not hits:
            return NOT_FOUND, []
        try:
            reply = self.generate(question, hits)
        except LLMError as error:
            return str(error), hits
        if len(reply) > MAX_ANSWER_CHARS:  # the prompt asks for 4 sentences
            return TOO_LONG, hits
        if contains_banned_word(reply, banned):
            return REFUSAL, []
        final = resolve_citations(to_plain_text(reply), hits)
        if final is None:
            return UNVERIFIED, hits
        # Check exactly what will be displayed, including the source file names.
        if contains_banned_word(final, banned):
            return REFUSAL, []
        return final, hits
