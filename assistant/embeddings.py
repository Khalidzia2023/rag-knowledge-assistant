"""Sentence Transformers embeddings, loaded on first use."""
from functools import lru_cache

from sentence_transformers import SentenceTransformer

from .config import EMBEDDING_MODEL


class Embedder:
    def __init__(self, model_name=EMBEDDING_MODEL):
        self.model = SentenceTransformer(model_name, device="cpu")

    def encode(self, texts):
        return self.model.encode(list(texts), normalize_embeddings=True,
                                 show_progress_bar=False).tolist()

    def count_tokens(self, text):
        return len(self.model.tokenizer(text, truncation=False, verbose=False)["input_ids"])


@lru_cache(maxsize=1)
def get_embedder():
    return Embedder()
