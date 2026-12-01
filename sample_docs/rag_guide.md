# Retrieval-Augmented Generation (RAG)

Retrieval-Augmented Generation, or RAG, is a technique that gives a large language model relevant passages from a document collection before it writes an answer. This lets the model use information that was not in its training data and makes it possible to point to the source of an answer.

## How a RAG pipeline works

First, documents are loaded and split into chunks. Each chunk is converted into an embedding, which is a list of numbers that represents the meaning of the text. The embeddings are stored in a vector database such as ChromaDB. When a user asks a question, the question is embedded in the same way, and the database returns the chunks whose embeddings are most similar. Those chunks are placed in the prompt, and the language model writes an answer based on them.

## Chunking

Chunk size involves a trade-off. Very large chunks mix several topics together, which makes retrieval less precise. Very small chunks may lose the context needed to understand them. A small overlap between neighbouring chunks helps preserve sentences and ideas that fall on a boundary.

## Similarity and thresholds

Cosine similarity measures how closely two embedding vectors point in the same direction. A top-k search returns the k closest chunks even when none of them is relevant, so a RAG system should apply a minimum similarity threshold. When no chunk passes the threshold, the assistant should say that it could not find the answer.

## Limits

RAG reduces hallucination, which is when a model states something false or unsupported, but it does not remove it. The answer can still be wrong if retrieval returns the wrong passage, if the source document is wrong, or if the model ignores its instructions. Users should check important answers against the cited source.
