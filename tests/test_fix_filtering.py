"""Regression tests: banned-word bypasses, unchecked output and unsafe display."""
import time

import pytest

from assistant.display import chunk_rows, literal
from assistant.guardrails import HIDDEN, contains_banned_word, load_banned_words
from assistant.pipeline import REFUSAL, Pipeline, format_location
from assistant.store import KnowledgeStore
from assistant.textclean import to_plain_text

BYPASSES = [
    "stu**pid**", "st&#117;pid", "st&#x75;pid", "st&amp;#117;pid", "s.t.u.p.i.d",
    "s t u p i d", "s - t - u - p - i - d", "stu-pid", "st_up_id", "stуpid",
    "stúpid", "stu­pid", "[stu](http://x)pid", "stu<b></b>pid",
    "stu<!-- x -->pid", "`stu`pid", "*s*tupid", "__stu__pid", "stuuupid", "5tup1d",
    "$tup!d", "STUPID!", "you are stupid!", "<span>stu</span>pid", "i d i o t",
    "shut-up", "shutup", "![stupid](http://x/i.png)", "[x](http://host/stupid)",
]
CLEAN = [
    "What is a dropout layer?", "dumbbell exercises", "Stupendous results",
    "The model uses a hidden state.", "2*3 and 4*5", "x < 5 and y > 3",
    "Use a learning rate of 0.001.", "ml_fundamentals.pdf, page 2",
    "I do not think so", "A B C D are options",
]


@pytest.mark.parametrize("text", BYPASSES)
def test_disguised_banned_words_are_caught(text):
    assert contains_banned_word(text, load_banned_words())


@pytest.mark.parametrize("text", CLEAN)
def test_ordinary_text_is_not_blocked(text):
    assert not contains_banned_word(text, load_banned_words())


def test_sample_documents_have_no_false_positives(embedder, loaded_dir):
    store = KnowledgeStore(loaded_dir)
    words = load_banned_words()
    flagged = [d for d in store.collection.get()["documents"] if contains_banned_word(d, words)]
    assert flagged == []


@pytest.mark.parametrize("raw,plain", [
    ("![a](http://x/i.png)Answer", "Answer"),
    ("![a][ref]\n[ref]: http://x/i.png", ""),
    ('<img src="http://x/i.png">Answer', "Answer"),
    ('&lt;img src="http://x/i.png"&gt;Answer', "Answer"),
    ("See [the guide](http://x).", "See the guide."),
    ("**Bold** and `code`", "Bold and code"),
    ("x < 5 and y > 3, 2*3, snake_case_name", "x < 5 and y > 3, 2*3, snake_case_name"),
])
def test_plain_text_removes_resources_and_markup(raw, plain):
    assert to_plain_text(raw) == plain


def test_literal_leaves_no_html_for_the_browser():
    shown = literal('<img src="http://x/i.png"><b>x</b> &#115;')
    assert "<" not in shown and "&amp;#115;" in shown


def test_chunk_panel_hides_blocked_text_and_names():
    hit = {"similarity": 0.9, "source": "idiot.txt", "text": "stu**pid** text",
           "location_type": "page", "start": 1, "end": 1}
    row = chunk_rows([hit], load_banned_words(), format_location)[0]
    assert row[2] == HIDDEN and row[4] == HIDDEN and row[3] == "page 1"


def test_final_answer_including_filename_is_checked(tmp_path, embedder):
    """A banned word that only appears in an appended source name must not be shown."""
    words = tmp_path / "banned.txt"
    words.write_text("zebra\n")
    pipeline = Pipeline(embedder, KnowledgeStore(tmp_path / "db"),
                        generate=lambda q, h: "Gradient descent adjusts weights. [S1]",
                        banned_words_file=words)
    path = tmp_path / "notes.txt"
    path.write_text("Gradient descent adjusts the weights to reduce the loss.")
    pipeline.ingest([path])
    pipeline.store.collection.update(
        ids=pipeline.store.collection.get()["ids"],
        metadatas=[{**pipeline.store.collection.get()["metadatas"][0], "source": "zebra.txt"}])
    assert pipeline.answer("What does gradient descent adjust?") == (REFUSAL, [])


@pytest.mark.parametrize("text", [
    "The loss is x**2 + y**2.", "2**10 equals 1024 and 3**2 is 9",
    "Python calls __init__ first.", "Map unknown words to <UNK> and end with <eos>.",
    "Java uses List<String> here.", "Call weights[i](x) then.", "Match *.txt and *.md files.",
    "Compute a * b * c.", "ml_fundamentals.pdf has snake_case_names.",
])
def test_code_and_maths_are_not_damaged(text):
    assert to_plain_text(text) == text


@pytest.mark.parametrize("unit", ["**a ", "[", "<a", "<!--", "pas" + "s" * 40, "_a ", "![a]("])
def test_adversarial_input_is_checked_quickly(unit):
    # 4000 characters is the longest reply that reaches the filter.
    text = (unit * 4000)[:4000]
    started = time.perf_counter()
    contains_banned_word(text, load_banned_words())
    to_plain_text(text)
    assert time.perf_counter() - started < 2.0


def test_overlong_input_and_output_are_not_processed(embedder, loaded_dir):
    from assistant.pipeline import TOO_LONG
    pipeline = Pipeline(embedder, KnowledgeStore(loaded_dir), generate=lambda q, h: "a " * 5000)
    assert "under 1000" in pipeline.answer("idiot " * 5000)[0]
    assert pipeline.answer("What is overfitting?")[0] == TOO_LONG
