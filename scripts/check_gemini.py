"""Live end-to-end check using your Gemini key. Uses a temporary database.

Run from the project folder:  python scripts/check_gemini.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from assistant import config  # noqa: E402
from assistant.embeddings import get_embedder  # noqa: E402
from assistant.pipeline import Pipeline  # noqa: E402
from assistant.store import KnowledgeStore  # noqa: E402

CASES = [  # (question, check on the reply)
    # The app writes these citations only after validating the model's source IDs.
    ("What is overfitting?", lambda r: "[ml_fundamentals.pdf, page 2]" in r),
    ("What is recall?", lambda r: "[ml_glossary.csv, rows " in r),
    # Retrieves chunks that don't answer it, so Gemini itself must say so.
    ("What is a neural disorder?", lambda r: r == "I don't know"),
    ("What is the capital of France?", lambda r: "couldn't find" in r),
]


def main():
    if not config.gemini_api_key():
        sys.exit("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        pipeline = Pipeline(get_embedder(), KnowledgeStore(directory))
        pipeline.ingest(sorted((ROOT / "sample_docs").iterdir()))
        print("Model:", config.GEMINI_MODEL)
        for question, check in CASES:
            reply, _ = pipeline.answer(question)
            passed = check(reply)
            failed += not passed
            print(f"\n[{'PASS' if passed else 'FAIL'}] {question}\n{reply}")
    print(f"\n{len(CASES) - failed}/{len(CASES)} checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
