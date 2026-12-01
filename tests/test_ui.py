"""Tests for the redesigned interface: rendering safety, citations, real values,
ingestion feedback, suggestions, removal and event wiring."""
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from assistant.llm import LLMError
from assistant.pipeline import NOT_FOUND, REFUSAL, UNVERIFIED, Pipeline
from assistant.store import KnowledgeStore
from conftest import ROOT, SAMPLES
from ui import components as html
from ui import services

EVIL = '"><img src=http://x/e.png onerror=alert(1)><script>a()</script> ${x} {{y}}'
ALLOWED_TAGS = {
    "div", "span", "p", "h1", "h2", "h3", "h4", "button", "svg", "path", "rect", "circle",
    "ellipse", "table", "thead", "tbody", "tr", "th", "td", "ul", "li", "strong", "small",
    "article", "section", "details", "summary", "sup", "i", "nav", "dl", "dt", "dd", "code",
}


class Tags(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.tags, self.attributes = [], []
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes += attrs


def assert_safe(markup):
    parsed = Tags(markup)
    assert set(parsed.tags) <= ALLOWED_TAGS, set(parsed.tags) - ALLOWED_TAGS
    assert not [a for a, _ in parsed.attributes if a.startswith("on") or a in ("src", "href")]


def hit(source="a.pdf", page=1, text="text"):
    return {"source": source, "location_type": "page", "start": page, "end": page, "text": text}


def assistant_message(text, hits=(), kind="answer"):
    return {"role": "assistant", "text": text, "kind": kind, "hits": list(hits)}


def test_every_renderer_escapes_hostile_values():
    document = {"id": EVIL, "name": EVIL + ".pdf", "source": EVIL, "chunks": EVIL, "location": EVIL}
    for markup in [
        html.knowledge_table([document]),
        html.selection([(EVIL + ".csv", 10)]),
        html.ingest_results([("failed", EVIL, EVIL)]),
        html.notice(EVIL),
        html.conversation([{"role": "user", "text": EVIL},
                           assistant_message(f"{EVIL} [{EVIL}, page 1]", [hit(EVIL)])], [], 1),
        html.conversation([], [EVIL], 1),
        html.sources(EVIL, [[1, 0.5, EVIL, EVIL, EVIL]], [1]),
        html.settings([(EVIL, [(EVIL, EVIL)])], ("ok", EVIL)),
        html.hero(("ok", EVIL)),
        html.chat_header(("ok", EVIL)),
        html.sidebar_status(("ok", EVIL), ("ok", EVIL)),
        html.stats(1, 2, 3, [EVIL]),
        html.getting_started(1, 0, True),
        html.navigation(), html.mobile_bar(),
    ]:
        assert_safe(markup)
        assert "<img" not in markup and "<script" not in markup


def test_citations_become_numbered_chips_with_exact_metadata():
    hits = [hit("Meshy_API_Credits_Pricing.pdf", 1), hit("b.pdf", 3)]
    reply = ("Costs $5.99 [Meshy_API_Credits_Pricing.pdf, page 1]. More "
             "[b.pdf, page 3] [Meshy_API_Credits_Pricing.pdf, page 1].")
    markup = html.conversation([assistant_message(reply, hits)], [], 1)
    assert re.findall(r'<sup class="cite-mark">(\d)</sup>', markup) == ["1", "2", "1"]
    assert markup.count('<button type="button" class="cite"') == 2  # one chip per source
    assert 'data-source="1"' in markup and 'data-source="2"' in markup
    assert ">Page 1</span>" in markup and ">Page 3</span>" in markup
    # Copy keeps the complete original reply.
    assert f'data-text="{html.esc(reply)}"' in markup


def test_only_retrieved_labels_become_chips_and_only_for_answers():
    fake = "Claim [made_up.pdf, page 1] [a.pdf, page 9]."
    assert 'class="cite' not in html.conversation([assistant_message(fake, [hit()])], [], 1)
    refusal = assistant_message("[a.pdf, page 1]", [hit()], kind="blocked")
    assert 'class="cite' not in html.conversation([refusal], [], 1)


def test_only_the_latest_answer_links_to_the_sources_panel():
    message = assistant_message("Fact [a.pdf, page 1].", [hit()])
    markup = html.conversation([message, message], [], 1)
    assert markup.count('<span class="cite">') == 1
    assert markup.count('<button type="button" class="cite"') == 1


def test_source_cards_show_all_metadata_and_full_text():
    long_text = "word " * 200 + "THE-END"
    markup = html.sources("q?", [[1, 0.7391, "a.pdf", "page 2", long_text],
                                 [2, 0.41, "g.csv", "rows 5-10", "short"]], [1])
    assert "0.739" in markup and "Page 2" in markup and "Rows 5-10" in markup
    assert "THE-END" in markup and markup.count("Cited in answer") == 1
    assert markup.count("<details") == 2 and markup.count(" open>") == 1


def test_empty_states():
    assert "knowledge base is empty" in html.knowledge_table([])
    assert "Ask your knowledge anything." in html.conversation([], [], 0)
    assert "Add documents first" in html.conversation([], [], 0)
    assert "No retrieved sources" in html.sources("", [], [])


@pytest.fixture(scope="module")
def pipeline(tmp_path_factory, embedder):
    p = Pipeline(embedder, KnowledgeStore(tmp_path_factory.mktemp("ui")),
                 generate=lambda q, h: "Fact [S1].")
    p.ingest(SAMPLES)
    return p


def test_snapshot_matches_the_database(pipeline):
    documents = services.snapshot(pipeline)
    assert [d["name"] for d in documents] == [p.name for p in SAMPLES]
    assert sum(d["chunks"] for d in documents) == pipeline.store.count()
    assert all(len(d["id"]) == 64 for d in documents)
    assert {d["name"]: d["location"] for d in documents}["ml_glossary.csv"] == "Rows 1-15"


def test_suggestions_come_from_the_documents_without_calling_the_model(pipeline, monkeypatch):
    monkeypatch.setattr(pipeline, "generate", lambda *a: pytest.fail("model was called"))
    suggestions = services.Suggestions(pipeline)
    documents = services.snapshot(pipeline)
    questions = suggestions.get(documents)
    assert 3 <= len(questions) <= 4
    assert {pipeline.retrieve(q)[0]["source"] for q in questions} >= {"ml_glossary.csv", "rag_guide.md"}
    monkeypatch.setattr(pipeline, "retrieve", lambda q: pytest.fail("cache was not used"))
    assert suggestions.get(documents) == questions


def test_no_suggestions_for_an_empty_knowledge_base(tmp_path, embedder):
    empty = Pipeline(embedder, KnowledgeStore(tmp_path))
    assert services.Suggestions(empty).get([]) == []


def test_ingestion_results_are_classified_from_real_messages(tmp_path, embedder):
    p = Pipeline(embedder, KnowledgeStore(tmp_path / "db"))

    def write(folder, name, text):
        path = tmp_path / folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        return path

    kinds = lambda results: [r[0] for r in results]
    assert kinds(services.ingest(p, [write("1", "a.txt", "alpha"), write("1", "b.txt", "beta")], False)) == ["success", "success"]
    assert kinds(services.ingest(p, [write("1", "a.txt", "alpha")], False)) == ["skipped"]
    assert kinds(services.ingest(p, [write("2", "a.txt", "gamma")], False)) == ["attention"]
    assert kinds(services.ingest(p, [write("2", "a.txt", "gamma")], True)) == ["success"]
    assert kinds(services.ingest(p, [write("3", "a.txt", "beta")], False)) == ["attention"]
    assert kinds(services.ingest(p, [write("3", "a.txt", "beta")], True)) == ["success"]
    bad = services.ingest(p, [write("4", "x.pdf", "no"), write("4", "stupid.txt", "x")], False)
    assert kinds(bad) == ["failed", "failed"]
    assert bad[0][2].startswith("This isn't a valid PDF") and bad[1][1] == "File 2"


def test_stage_callback_reports_real_steps_in_order(tmp_path, embedder):
    p = Pipeline(embedder, KnowledgeStore(tmp_path))
    seen = []

    def on_stage(number, name, stage):
        seen.append((number, name, stage, p.store.count()))

    p.ingest(SAMPLES[:2], on_stage=on_stage)
    assert [s[:3] for s in seen] == [
        (n, SAMPLES[n - 1].name, stage) for n in (1, 2)
        for stage in ("reading", "embedding", "saving")]
    assert seen[2][3] == 0 and seen[3][3] > 0  # "saving" is reported before the write
    seen.clear()
    p.ingest(SAMPLES[:2], on_stage=on_stage)  # duplicates do no work
    assert seen == []


def test_remove_document(tmp_path, embedder):
    p = Pipeline(embedder, KnowledgeStore(tmp_path))
    p.ingest(SAMPLES[:2])
    first, second = services.snapshot(p)
    assert services.remove_document(p, "not-a-real-id") is None
    assert services.remove_document(p, "") is None
    assert services.remove_document(p, first["id"]) == first["name"]
    assert [d["name"] for d in services.snapshot(p)] == [second["name"]]
    assert {m["file_hash"] for m in p.store.units.get()["metadatas"]} == {second["id"]}
    assert "added" in p.ingest(SAMPLES[:1])[0]  # it can be added again


def test_gemini_status_comes_only_from_real_requests(monkeypatch):
    calls = []

    def generate(question, hits):
        calls.append(question)
        if question == "bad":
            raise LLMError("Gemini request failed (x).")
        return "ok"

    monitor = services.GeminiMonitor(generate)
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert monitor.status() == ("error", "API key missing")
    monkeypatch.setenv("GEMINI_API_KEY", "test-value")
    assert monitor.status() == ("idle", "Key set, not tested yet") and calls == []
    monitor("good", [])
    assert monitor.status() == ("ok", "Connected")
    with pytest.raises(LLMError):
        monitor("bad", [])
    assert monitor.status() == ("error", "Last request failed") and calls == ["good", "bad"]


@pytest.mark.parametrize("reply,kind", [
    (REFUSAL, "blocked"), (NOT_FOUND, "unknown"), ("I don't know", "unknown"),
    (UNVERIFIED, "warning"), ("Gemini request failed (x). Check...", "problem"),
    ("The Gemini API key is not set. Add it.", "problem"),
    ("Gemini is a model family [a.pdf, page 1].", "answer"),
])
def test_reply_kinds(reply, kind):
    assert services.reply_kind(reply) == kind


def test_ask_returns_cards_and_cited_ranks(pipeline):
    message, cards, cited = services.ask(pipeline, "What is overfitting?")
    assert message["kind"] == "answer" and cited == [1]
    assert cards[0][2] == "ml_fundamentals.pdf" and cards[0][3] == "page 2"
    assert services.ask(pipeline, "What is the capital of France?")[1:] == ([], [])


def test_ask_survives_an_unexpected_error(pipeline, monkeypatch):
    monkeypatch.setattr(pipeline, "answer", lambda q: 1 / 0)
    message, cards, cited = services.ask(pipeline, "q")
    assert message["kind"] == "problem" and cards == [] and cited == []


def test_interface_builds_with_private_events_and_same_upload_types(pipeline):
    from ui.layout import build_app
    demo = build_app(pipeline)
    config = demo.get_config_file()
    assert all(d["api_visibility"] == "private" for d in config["dependencies"])
    upload = next(c for c in config["components"] if c["props"].get("elem_id") == "uploader")
    assert upload["props"]["file_types"] == [".pdf", ".docx", ".txt", ".md", ".csv"]
    assert upload["props"]["file_count"] == "multiple"


def test_stylesheet_has_no_gradients_emoji_or_remote_assets():
    css = (ROOT / "ui" / "assets" / "styles.css").read_text(encoding="utf-8")
    assert "gradient(" not in css
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css) and "@import" not in css
    for path in (ROOT / "ui").rglob("*"):
        if path.suffix in (".py", ".css", ".js"):
            assert not re.search("[\U0001F300-\U0001FAFF☀-➿]", path.read_text(encoding="utf-8")), path


def test_selection_is_not_called_unindexed_after_processing():
    files = [("a.pdf", 10)]
    assert "not indexed yet" in html.selection(files)
    after = html.selection(files, processed=True)
    assert "not indexed yet" not in after and "Processed" in after
    assert html.selection([], processed=True) == ""


@pytest.mark.parametrize("name,content,leaks", [
    (".env.example", "GEMINI_API_KEY=anything-filled-in\n", True),
    (".env.example", "# Add your key\nGEMINI_API_KEY=\n# MIN_SIMILARITY=0.35\n", False),
    ("notes.py", "k = '" + "AIza" + "a" * 35 + "'\n", True),
    ("notes.py", "k = 'local-private-value-123'\n", True),  # same as the .env value
    ("notes.py", "GEMINI_API_KEY = read_from_environment()\n", False),
])
def test_zip_build_refuses_secrets(tmp_path, name, content, leaks):
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    from build_zip import find_secrets
    env = tmp_path / "local.env"
    env.write_text("GEMINI_API_KEY=local-private-value-123\nGEMINI_MODEL=gemini-model-name\n")
    path = tmp_path / name
    path.write_text(content)
    assert bool(find_secrets([path], env_file=env)) is leaks
