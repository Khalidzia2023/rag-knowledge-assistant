import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLES = sorted((ROOT / "sample_docs").iterdir())


@pytest.fixture(scope="session")
def embedder():
    from assistant.embeddings import get_embedder
    return get_embedder()


@pytest.fixture(scope="session")
def loaded_dir(tmp_path_factory, embedder):
    """A real ChromaDB directory holding the four sample documents."""
    from assistant.pipeline import Pipeline
    from assistant.store import KnowledgeStore
    directory = tmp_path_factory.mktemp("chroma")
    Pipeline(embedder, KnowledgeStore(directory)).ingest(SAMPLES)
    return directory
