"""Prepare text for the browser, so nothing is shown that wasn't checked."""
import html

from .guardrails import redact


def literal(text):
    """For the chat box (with Markdown rendering off): show text exactly, so HTML,
    images and links are never created and nothing outside is loaded."""
    return html.escape(text, quote=False)


def chunk_rows(hits, words, format_location):
    return [[rank, round(h["similarity"], 3), redact(h["source"], words),
             format_location(h), redact(h["text"], words)]
            for rank, h in enumerate(hits, start=1)]
