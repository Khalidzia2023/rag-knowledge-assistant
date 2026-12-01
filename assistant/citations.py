"""Validate the model's citations and write them from the retrieved metadata.

This proves that every citation shown points to a chunk that was really retrieved.
It cannot prove that the chunk supports the sentence it is attached to.
"""
import re

from .locations import citation_label

UNKNOWN = "I don't know"

_ID_GROUP = re.compile(r"\s*S\d+(\s*[,;]\s*S\d+)*\s*")
_FILE_NAME = re.compile(r"[\w\-]+\.(?:pdf|docx?|txt|md|csv|xlsx?|pptx?|html?)\b", re.I)
# Bracketed text that is trying to be a citation.
_LOOKS_CITED = re.compile(
    r"\.(?:pdf|docx?|txt|md|csv|xlsx?|pptx?|html?)\b|\b(?:pages?|rows?|source)\b|\bS\d+\b", re.I)
_MARK = "\x00"


def is_unknown(answer):
    text = answer.casefold().replace("’", "'").lstrip(" \"'*")
    return re.match(r"(i don't know|i do not know)\b", text) is not None


def resolve_citations(answer, hits):
    """The answer with verified citations, or None if it can't be trusted.

    Any reply that starts "I don't know" becomes exactly that. Otherwise there must
    be at least one valid citation and no invalid one.
    """
    if is_unknown(answer):
        return UNKNOWN
    text = answer.replace(_MARK, "")
    cited = []  # one list of hit indexes per citation, in order

    def mark(indexes):
        cited.append(indexes)
        return f"{_MARK}{len(cited) - 1}{_MARK}"

    # 1. Exact labels, such as [report.pdf, page 2]. Done first because file names
    #    may themselves contain brackets.
    labels = {}
    for index, hit in enumerate(hits):
        labels.setdefault(citation_label(hit), index)
    for label, index in sorted(labels.items(), key=lambda item: -len(item[0])):
        while f"[{label}]" in text:
            text = text.replace(f"[{label}]", mark([index]), 1)
    # 2. A bare exact file name, only if it has a single retrieved location.
    for source in {h["source"] for h in hits}:
        places = {label: i for label, i in labels.items() if hits[i]["source"] == source}
        while len(places) == 1 and f"[{source}]" in text:
            text = text.replace(f"[{source}]", mark(list(places.values())), 1)

    # 3. Source IDs. Anything else that looks like a citation is invalid.
    invalid = False

    def check(match):
        nonlocal invalid
        inner = match.group(1)
        if _ID_GROUP.fullmatch(inner):
            indexes = [int(n) - 1 for n in re.findall(r"\d+", inner)]
            if all(0 <= i < len(hits) for i in indexes):
                return mark(indexes)
            invalid = True
        elif _LOOKS_CITED.search(inner):
            invalid = True
        return match.group(0)

    text = re.sub(r"\[([^\[\]]*)\]", check, text)

    # 4. File names written in the prose must be retrieved, or appear in the context.
    prose = text
    for source in sorted({h["source"] for h in hits}, key=len, reverse=True):
        prose = prose.replace(source, " ")
    context = "\n".join(h["text"] for h in hits).casefold()
    if any(name.casefold() not in context for name in _FILE_NAME.findall(prose)):
        invalid = True

    if invalid or not cited:
        return None

    def render(match):
        names = dict.fromkeys(citation_label(hits[i]) for i in cited[int(match.group(1))])
        return " ".join(f"[{name}]" for name in names)

    return re.sub(f"{_MARK}(\\d+){_MARK}", render, text)
