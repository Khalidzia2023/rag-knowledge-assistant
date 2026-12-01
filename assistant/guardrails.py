"""Banned-word check for questions, answers, file names and displayed text.

This is a word filter: it undoes common disguises, but it cannot recognise every
possible one (new misspellings, other languages, coded wording).
"""
import re
import unicodedata

from .config import BANNED_WORDS_FILE
from .textclean import decode_entities

HIDDEN = "[hidden: contains a blocked word]"

# Cyrillic and Greek letters that look like Latin ones.
_LOOKALIKES = str.maketrans({
    "а": "a", "в": "b", "е": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p",
    "с": "c", "т": "t", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d",
    "һ": "h", "ӏ": "l", "ո": "n", "ս": "u",
    "α": "a", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t",
    "υ": "u",
})
# Digits and symbols used in place of letters. Some characters pass for two letters:
# "1" and "|" for "i" or "l", and Cyrillic U+0443 for "y" or "u". Check both readings.
_SUBSTITUTES = [
    str.maketrans("0134579@$!|\u0443", "oieastgasiiy"),
    str.maketrans("0134579@$!|\u0443", "oleastgasilu"),
]
# Punctuation that can be slipped inside a word, such as s-t-u.pid.
_INSIDE = r"[.\-_*~`'\"^+=|/\\·•]*"


def _normalise(text):
    text = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text))
    # Drop accents and invisible characters (for example zero-width spaces).
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cf", "Mn", "Me"))
    return text.casefold().translate(_LOOKALIKES)


def load_banned_words(path=BANNED_WORDS_FILE):
    """Raises if the file is missing, so the filter never switches off silently."""
    with open(path, encoding="utf-8-sig") as handle:
        lines = (line.strip() for line in handle)
        return [_normalise(w) for w in lines if w and not w.startswith("#")]


def _patterns(word):
    parts = word.split()
    # Repeated letters are allowed (stuuupid), but none may be left out.
    joined = r"[\W_]*".join(
        _INSIDE.join(re.escape(c) + "+" for c in part) for part in parts)
    # Every letter separated, spaces included (s t u p i d).
    spelled = r"[\W_]+".join(re.escape(c) for c in "".join(parts))
    return [rf"(?<![^\W_]){p}(?![^\W_])" for p in (joined, spelled)]


def _without_markup(text):
    """For matching only: drop anything that could be HTML or Markdown syntax.
    The character limits inside each pattern keep long input fast to check."""
    text = decode_entities(text)
    text = re.sub(r"<!--(?:(?!<!--).){0,500}?-->", "", text, flags=re.S)
    text = re.sub(r"<[^<>]{0,500}>", "", text)
    return re.sub(r"!?\[([^\[\]]{0,500})\]\([^()]{0,500}\)", r"\1", text)


def contains_banned_word(text, words):
    # Check the raw text and what is left after removing HTML and Markdown.
    views = {_normalise(text), _normalise(_without_markup(text))}
    views |= {view.translate(table) for view in list(views) for table in _SUBSTITUTES}
    return any(re.search(pattern, view)
               for word in words if word
               for pattern in _patterns(word)
               for view in views)


def redact(text, words):
    return HIDDEN if contains_banned_word(text, words) else text
