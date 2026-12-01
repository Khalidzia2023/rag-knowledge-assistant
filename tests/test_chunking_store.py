import json
import shutil
import subprocess
import sys

import pytest

from assistant.chunking import chunk_segments, split_text
from assistant.loaders import Segment, load_file
from assistant.pipeline import Pipeline
from assistant.store import KnowledgeStore
from conftest import ROOT, SAMPLES

LONG = " ".join(f"Sentence number {i} talks about machine learning." for i in range(200))


def test_long_text_chunk_sizes_and_overlap():
    pieces = split_text(LONG)
    assert all(500 <= len(p) <= 1000 for p in pieces), [len(p) for p in pieces]
    for left, right in zip(pieces, pieces[1:]):
        assert right[:50] in left


@pytest.mark.parametrize("length", range(1001, 3200, 97))
def test_every_length_gives_chunks_in_range(length):
    pieces = split_text(LONG[:length])
    assert all(500 <= len(p) <= 1000 for p in pieces), [len(p) for p in pieces]


def test_no_text_is_lost():
    words = " ".join(f"w{i}" for i in range(2000))
    assert set(" ".join(split_text(words)).split()) == set(words.split())


def test_text_without_spaces_terminates():
    assert all(len(p) <= 1000 for p in split_text("x" * 5000))


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: p.name)
def test_sample_chunks_in_range_and_within_token_limit(path, embedder):
    chunks = chunk_segments(load_file(path), embedder.count_tokens)
    assert all(500 <= len(c.text) <= 1000 for c in chunks), [len(c.text) for c in chunks]
    assert all(embedder.count_tokens(c.text) <= 256 for c in chunks)


def test_dense_text_is_split_to_fit_tokens(embedder):
    dense = "; ".join(f"{i}.{i * 7}" for i in range(600))
    chunks = chunk_segments([Segment(dense, "n.txt", "page", 1)], embedder.count_tokens)
    assert all(embedder.count_tokens(c.text) <= 256 for c in chunks)
    assert "599.4193" in chunks[-1].text


def test_csv_row_ranges_cover_all_rows():
    chunks = chunk_segments(load_file(ROOT / "sample_docs" / "ml_glossary.csv"))
    covered = {n for c in chunks for n in range(c.start, c.end + 1)}
    assert covered == set(range(1, 16))


def test_same_file_twice_and_renamed_copy_are_skipped(tmp_path, embedder):
    pipeline = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))
    pipeline.ingest(SAMPLES)
    count = pipeline.store.count()
    assert all("skipped" in m for m in pipeline.ingest(SAMPLES))
    copy = tmp_path / "renamed.pdf"
    shutil.copy(ROOT / "sample_docs" / "ml_fundamentals.pdf", copy)
    assert "skipped" in pipeline.ingest([copy])[0]
    assert pipeline.store.count() == count


def test_changed_file_replaces_old_version(tmp_path, embedder):
    pipeline = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))
    path = tmp_path / "policy.txt"
    path.write_text("The old rule is blue.")
    pipeline.ingest([path])
    path.write_text("The new rule is green.")
    assert "replaced" in pipeline.ingest([path], replace=True)[0]
    stored = pipeline.store.collection.get()["documents"]
    assert stored == ["The new rule is green."]


def test_partial_write_is_repaired(tmp_path, embedder):
    pipeline = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))
    path = ROOT / "sample_docs" / "rag_guide.md"
    pipeline.ingest([path])
    ids = pipeline.store.collection.get()["ids"]
    pipeline.store.collection.delete(ids=ids[:1])
    assert "added" in pipeline.ingest([path])[0]
    assert pipeline.store.count() == len(ids)


def test_bad_file_does_not_stop_the_others(tmp_path, embedder):
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf")
    pipeline = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))
    messages = pipeline.ingest([tmp_path / "broken.pdf", SAMPLES[0]])
    assert "failed" in messages[0] and "added" in messages[1]


def test_data_and_metadata_persist_in_a_new_process(loaded_dir):
    code = ("import json,sys; from assistant.store import KnowledgeStore;"
            "s=KnowledgeStore(sys.argv[1]);"
            "g=s.collection.get(include=['documents','embeddings','metadatas']);"
            "print(json.dumps([s.count(), len(g['documents']), len(g['embeddings'][0]),"
            "sorted({m['source'] for m in g['metadatas']})]))")
    out = subprocess.run([sys.executable, "-c", code, str(loaded_dir)], cwd=ROOT,
                         capture_output=True, text=True, check=True).stdout
    count, documents, dimensions, sources = json.loads(out.strip().splitlines()[-1])
    assert count == documents > 0 and dimensions == 384
    assert sources == [p.name for p in SAMPLES]
