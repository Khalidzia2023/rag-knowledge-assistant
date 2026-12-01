"""Tidy a model reply into plain text for display.

The chat shows text literally, so nothing here is needed to stop loading. This only
removes real HTML and Markdown, and is careful to leave code and maths alone
(x**2, <UNK>, List<String>, __init__). The word filter strips far more aggressively.
"""
import html
import re

_HTML_TAGS = (
    "a|abbr|audio|b|blockquote|body|br|button|center|cite|code|del|details|div|em|"
    "embed|font|form|h[1-6]|head|hr|html|i|iframe|img|input|ins|kbd|li|link|mark|"
    "meta|object|ol|p|picture|pre|q|s|small|source|span|strike|strong|sub|summary|"
    "sup|svg|table|tbody|td|th|thead|tr|track|u|ul|video"
)
_LINK_TARGET = r"\(\s*<?(?:[a-z][a-z0-9+.\-]*:|//|/|\./|#|www\.)[^)]*\)"


def decode_entities(text):
    """Decode until nothing changes, so "&amp;#112;" can't hide a letter."""
    for _ in range(5):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text


def to_plain_text(text):
    text = decode_entities(text)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<(script|style)\b.*?</\1\s*>", "", text, flags=re.S | re.I)
    text = re.sub(r"!\[[^\[\]]*\]\s*(\([^)]*\)|\[[^\[\]]*\])", "", text)    # images
    text = re.sub(rf"\[([^\[\]]*)\]{_LINK_TARGET}", r"\1", text, flags=re.I)  # links
    text = re.sub(r"(?m)^ {0,3}\[[^\[\]\n]+\]:[ \t]*(?:[a-z]+:|//)\S*.*$", "", text,
                  flags=re.I)                                                # link targets
    text = re.sub(rf"</?(?:{_HTML_TAGS})(?=[\s/>])[^<>]*>", "", text, flags=re.I)
    text = re.sub(r"(?m)^ {0,3}#{1,6}[ \t]+", "", text)                      # headings
    text = re.sub(r"```\w*\n?|`", "", text)
    # Emphasis only when the markers stand outside words, so x**2 is untouched.
    for mark in (r"\*\*", "~~"):
        text = re.sub(rf"(?<![\w*~)\]]){mark}(?=[^\s*~])(.+?)(?<=[^\s*~]){mark}(?![\w*~])",
                      r"\1", text)
    text = re.sub(r"(?<![\w*)\]])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])", r"\1", text)
    # Underscores only around several words, so names like __init__ stay.
    text = re.sub(r"(?<!\w)(__?)(?=[^\s_])([^_\n]*\s[^_\n]*?)(?<=[^\s_])\1(?!\w)", r"\2", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
