"""Regression tests: updates, replacement, interrupted writes and name clashes."""
import pytest

from assistant.pipeline import Pipeline
from assistant.store import KnowledgeStore

V1, V2 = "Version one: holidays are ten days.", "Version two: holidays are twenty days."


@pytest.fixture
def pipeline(tmp_path, embedder):
    return Pipeline(embedder, KnowledgeStore(tmp_path / "db"))


@pytest.fixture
def write(tmp_path):
    def make(folder, name, text):
        path = tmp_path / folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path
    return make


def stored(pipeline):
    got = pipeline.store.collection.get()
    return sorted((m["source"], d) for m, d in zip(got["metadatas"], got["documents"]))


def unit_hashes(pipeline):
    return {m["file_hash"] for m in pipeline.store.units.get()["metadatas"]}


@pytest.mark.parametrize("name", ["notes.txt", "NOTES.TXT"])
def test_same_name_is_not_overwritten_without_replace(pipeline, write, name):
    pipeline.ingest([write("1", "notes.txt", V1)])
    assert "not stored" in pipeline.ingest([write("2", name, V2)])[0]
    assert stored(pipeline) == [("notes.txt", V1)]


def test_replace_swaps_the_version_and_its_units(pipeline, write):
    pipeline.ingest([write("1", "notes.txt", V1)])
    assert "replaced" in pipeline.ingest([write("2", "notes.txt", V2)], replace=True)[0]
    assert stored(pipeline) == [("notes.txt", V2)] and len(unit_hashes(pipeline)) == 1


def test_update_to_content_stored_elsewhere_reports_then_removes_stale(pipeline, write):
    pipeline.ingest([write("1", "a.txt", V1), write("1", "b.txt", V2)])
    updated = write("2", "a.txt", V2)
    assert "still has different content" in pipeline.ingest([updated])[0]
    assert len(stored(pipeline)) == 2
    assert "removed the old version" in pipeline.ingest([updated], replace=True)[0]
    assert stored(pipeline) == [("b.txt", V2)] and len(unit_hashes(pipeline)) == 1


class Crash(BaseException):
    """Stands in for the process stopping: normal error handling doesn't run."""


def test_crash_before_old_version_is_deleted(pipeline, write, tmp_path, embedder, monkeypatch):
    pipeline.ingest([write("1", "v.txt", V1)])
    new = write("2", "v.txt", V2)

    def crash(digest, real=pipeline.store.delete, calls=[]):
        calls.append(digest)
        if len(calls) == 2:  # first call clears partial data; second removes old
            raise Crash
        real(digest)

    monkeypatch.setattr(pipeline.store, "delete", crash)
    with pytest.raises(Crash):
        pipeline.ingest_file(new, replace=True)
    assert len(stored(pipeline)) == 2
    restarted = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))
    assert stored(restarted) == [("v.txt", V2)] and len(unit_hashes(restarted)) == 1


def test_crash_during_new_write_keeps_old_version(pipeline, write, tmp_path, embedder, monkeypatch):
    pipeline.ingest([write("1", "v.txt", V1)])

    def crash(collection, *args, real=pipeline.store._add):
        if collection is pipeline.store.units:
            raise Crash
        real(collection, *args)

    monkeypatch.setattr(pipeline.store, "_add", crash)
    with pytest.raises(Crash):
        pipeline.ingest_file(write("2", "v.txt", V2), replace=True)
    restarted = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))
    assert stored(restarted) == [("v.txt", V1)] and len(unit_hashes(restarted)) == 1


def test_orphan_units_are_removed(pipeline, write):
    pipeline.ingest([write("1", "v.txt", V1)])
    pipeline.store.collection.delete(ids=pipeline.store.collection.get()["ids"])
    pipeline.store.recover()
    assert unit_hashes(pipeline) == set()


def test_two_different_files_with_one_name_in_one_upload(pipeline, write):
    messages = pipeline.ingest([write("1", "n.txt", V1), write("2", "n.txt", V2)], replace=True)
    assert "same name" in messages[1] and stored(pipeline) == [("n.txt", V1)]


def test_banned_file_name_is_rejected_without_echoing_it(pipeline, write):
    message = pipeline.ingest([write("1", "my_stupid_notes.txt", V1)])[0]
    assert message.startswith("File 1:") and "stupid" not in message
    assert pipeline.store.count() == 0


def test_status_message_hides_a_blocked_stored_name(tmp_path, embedder, write):
    words = tmp_path / "banned.txt"
    words.write_text("")
    pipeline = Pipeline(embedder, KnowledgeStore(tmp_path / "db2"), banned_words_file=words)
    pipeline.ingest([write("1", "zebra.txt", V1)])
    words.write_text("zebra\n")  # the list changes after the file was stored
    message = pipeline.ingest([write("2", "copy.txt", V1)])[0]
    assert "zebra" not in message and "hidden" in message
