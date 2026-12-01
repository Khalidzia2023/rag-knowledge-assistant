"""Persistent ChromaDB storage with duplicate detection by file content."""
import hashlib
import threading
import time
import unicodedata
from pathlib import Path

import chromadb
from chromadb.config import Settings

from .config import COLLECTION_NAME


def file_hash(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def name_key(source):
    """File names that macOS or Windows would treat as the same file."""
    return unicodedata.normalize("NFC", source).casefold()


class KnowledgeStore:
    """For use by one app process at a time."""

    def __init__(self, directory):
        Path(directory).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(directory), settings=Settings(anonymized_telemetry=False))
        # "collection" holds the chunks. "units" holds sentence and row embeddings
        # that point back to a chunk, so one fact isn't diluted by its neighbours.
        self.collection, self.units = (
            self.client.get_or_create_collection(
                name, configuration={"hnsw": {"space": "cosine"}}, embedding_function=None)
            for name in (COLLECTION_NAME, COLLECTION_NAME + "_units"))
        self.lock = threading.Lock()
        self.recover()  # tidy up after a process that stopped part-way through

    def find_complete(self, digest):
        """Source name if this exact content is fully stored, otherwise None."""
        found = self.collection.get(where={"file_hash": digest}, include=["metadatas"])
        metadatas = found["metadatas"]
        if (metadatas and len(metadatas) == metadatas[0]["chunk_count"]
                and len(self.units.get(where={"file_hash": digest}, include=[])["ids"])
                == metadatas[0]["unit_count"]):
            return metadatas[0]["source"]
        return None

    def versions(self, source):
        """{content hash: stored source name} for files with this name."""
        key = name_key(source)
        return {m["file_hash"]: m["source"]
                for m in self.collection.get(include=["metadatas"])["metadatas"]
                if name_key(m["source"]) == key}

    def recover(self):
        """Repair interrupted writes: remove half-written files and, where two
        complete versions share a name, keep only the newest."""
        files = {}
        for m in self.collection.get(include=["metadatas"])["metadatas"]:
            files.setdefault(m["file_hash"], []).append(m)
        unit_counts = {}
        for m in self.units.get(include=["metadatas"])["metadatas"]:
            unit_counts[m["file_hash"]] = unit_counts.get(m["file_hash"], 0) + 1
        newest, stale = {}, set(unit_counts) - set(files)  # units without chunks
        for digest, metadatas in files.items():
            first = metadatas[0]
            if (len(metadatas) != first["chunk_count"]
                    or unit_counts.get(digest, 0) != first["unit_count"]):
                stale.add(digest)
                continue
            key = name_key(first["source"])
            candidate = (first.get("stored_at", 0), digest)
            if key in newest:
                stale.add(min(newest[key], candidate)[1])
                candidate = max(newest[key], candidate)
            newest[key] = candidate
        for digest in stale:
            self.delete(digest)

    def add_file(self, digest, chunks, embeddings, units=()):
        """Store one file; units is a list of (chunk_index, text, embedding).
        It never removes other files: the caller deletes a replaced version
        afterwards, and recover() finishes that if the process stops first."""
        ids = [f"{digest}:{index}" for index in range(len(chunks))]
        stored_at = time.time_ns()
        metadatas = [{
            "source": c.source, "location_type": c.location_type,
            "start": c.start, "end": c.end, "file_hash": digest, "chunk_index": index,
            "chunk_count": len(chunks), "unit_count": len(units), "stored_at": stored_at,
        } for index, c in enumerate(chunks)]
        try:
            self.delete(digest)  # clear any partial earlier write
            self._add(self.collection, ids, embeddings, [c.text for c in chunks], metadatas)
            self._add(self.units, [f"{digest}:u{n}" for n in range(len(units))],
                      [u[2] for u in units], [u[1] for u in units],
                      [{"file_hash": digest, "chunk_id": ids[u[0]]} for u in units])
        except Exception:
            self.delete(digest)
            raise

    def delete(self, digest):
        for collection in (self.collection, self.units):
            collection.delete(where={"file_hash": digest})

    def _add(self, collection, ids, embeddings, documents, metadatas):
        step = self.client.get_max_batch_size()
        for a in range(0, len(ids), step):
            b = a + step
            collection.add(ids=ids[a:b], embeddings=embeddings[a:b],
                           documents=documents[a:b], metadatas=metadatas[a:b])

    def query(self, embedding, top_k):
        """Top-k chunks. A chunk's similarity is the best of its own embedding
        and the embeddings of the sentences or rows inside it."""
        best = {}

        def search(collection, limit, chunk_id):
            count = collection.count()
            if count:
                result = collection.query(query_embeddings=[embedding],
                                          n_results=min(limit, count),
                                          include=["metadatas", "distances"])
                for item_id, metadata, distance in zip(
                        result["ids"][0], result["metadatas"][0], result["distances"][0]):
                    key = chunk_id(item_id, metadata)
                    best[key] = max(best.get(key, -1.0), 1.0 - distance)

        search(self.collection, top_k, lambda item_id, _: item_id)
        # A chunk has fewer than 40 units, so this always covers top_k chunks.
        search(self.units, top_k * 40, lambda _, metadata: metadata["chunk_id"])
        top = sorted(best, key=best.get, reverse=True)[:top_k]
        if not top:
            return []
        found = self.collection.get(ids=top, include=["documents", "metadatas"])
        by_id = {i: (d, m) for i, d, m in zip(
            found["ids"], found["documents"], found["metadatas"])}
        return [{"text": by_id[i][0], "similarity": best[i], **by_id[i][1]}
                for i in top if i in by_id]

    def summary(self):
        """One entry per stored file."""
        files = {}
        for m in self.collection.get(include=["metadatas"])["metadatas"]:
            entry = files.setdefault(m["file_hash"], {
                "source": m["source"], "chunks": 0, "type": m["location_type"],
                "numbers": set()})
            entry["chunks"] += 1
            entry["numbers"].update(range(m["start"], m["end"] + 1))
        return sorted(files.values(), key=lambda e: e["source"].lower())

    def count(self):
        return self.collection.count()
