"""Pure functions that turn data into HTML.

Safety rule: every value that comes from a user, a document, a file name or the
model goes through esc(). Nothing else may be placed in the markup.
"""
import html
import re
from pathlib import PurePath

from assistant.locations import citation_label

from . import APP_NAME, APP_SUBTITLE, APP_VERSION
from .icons import icon


def esc(value):
    return html.escape(str(value), quote=True)


def plural(count, word, many=None):
    return f"{count} {word if count == 1 else many or word + 's'}"


def file_kind(name):
    """(label, css class, icon) for a file name."""
    suffix = PurePath(name).suffix.lower().lstrip(".")
    icons = {"pdf": "file", "docx": "text", "txt": "text", "md": "text", "csv": "table"}
    if suffix in icons:
        return suffix.upper(), suffix, icons[suffix]
    return "FILE", "other", "file"


def file_badge(name):
    _, css, symbol = file_kind(name)
    return f'<span class="file-ic kind-{css}">{icon(symbol)}</span>'


def pill(tone, text):
    return f'<span class="pill pill-{tone}"><span class="dot"></span>{esc(text)}</span>'


def heading(title, subtitle):
    return f'<div class="page-head"><h2>{esc(title)}</h2><p>{esc(subtitle)}</p></div>'


NAV = [("overview", "Overview", "overview"), ("knowledge", "Knowledge Base", "database"),
       ("chat", "AI Chat", "chat"), ("sources", "Retrieved Sources", "sources"),
       ("settings", "Settings", "settings")]


def brand():
    return (f'<div class="brand"><span class="brand-mark">{icon("logo", 22)}</span>'
            f'<span class="brand-text"><strong>{APP_NAME}</strong>'
            f'<small>Knowledge Assistant</small></span></div>')


def navigation():
    items = "".join(
        f'<button type="button" class="nav-item" data-nav="{key}" title="{label}" '
        f'aria-label="{label}">{icon(symbol)}<span>{label}</span></button>'
        for key, label, symbol in NAV)
    return brand() + f'<nav aria-label="Main">{items}</nav>'


def mobile_bar():
    return (f'<div class="mobile-bar"><button type="button" class="icon-btn" '
            f'data-menu aria-label="Open navigation">{icon("menu", 22)}</button>{brand()}</div>'
            f'<div class="scrim" data-menu-close></div>')


def sidebar_status(system, gemini):
    """system and gemini are (tone, text) pairs."""
    def row(label, state):
        return (f'<div class="side-row" title="{esc(label)}: {esc(state[1])}">'
                f'<span class="dot dot-{state[0]}"></span>'
                f'<span><small>{esc(label)}</small>{esc(state[1])}</span></div>')

    return (f'<div class="side-status">{row("System", system)}{row("Gemini API", gemini)}'
            f'<div class="side-version">Version {APP_VERSION}</div></div>')


def hero(system):
    return f'''<section class="hero">
<div class="hero-copy">
  <span class="eyebrow">{icon("sparkles", 14)} Welcome to {APP_NAME}</span>
  <h1>Your Knowledge, Intelligently Connected.</h1>
  <p>Upload your documents and turn them into an intelligent, searchable knowledge base.</p>
  <div class="hero-actions">
    <button type="button" class="btn btn-primary" data-nav="knowledge">{icon("upload")} Upload documents</button>
    <button type="button" class="btn btn-ghost" data-nav="chat">Ask a question {icon("arrow")}</button>
  </div>
</div>
<div class="hero-side">{pill(*system)}<small>{APP_SUBTITLE}</small></div>
</section>'''


def stats(documents, chunks, questions, formats):
    ready = documents > 0
    cards = [
        ("files", "Total Documents", documents, "in the knowledge base",
         ", ".join(formats) if formats else "No files yet"),
        ("layers", "Indexed Chunks", chunks, "searchable passages", "Stored in ChromaDB"),
        ("message", "Questions Asked", questions, "in this browser session", "Resets on reload"),
        ("shield", "Knowledge Base", "Ready" if ready else "Empty",
         "available to search" if ready else "ingest a file to begin",
         "Persistent storage"),
    ]
    out = []
    for index, (symbol, label, value, caption, foot) in enumerate(cards):
        tone = ("ok" if ready else "idle") if index == 3 else "brand"
        out.append(
            f'<article class="stat"><div class="stat-top"><span class="stat-label">{label}</span>'
            f'<span class="stat-ic">{icon(symbol)}</span></div>'
            f'<div class="stat-value">{esc(value)}</div><div class="stat-caption">{caption}</div>'
            f'<div class="stat-foot"><span class="dot dot-{tone}"></span>{esc(foot)}</div></article>')
    return f'<div class="stats">{"".join(out)}</div>'


def getting_started(documents, questions, key_set):
    steps = [
        (documents > 0, "Add your documents",
         f"{plural(documents, 'document')} indexed." if documents
         else "PDF, DOCX, TXT, Markdown or CSV.", "knowledge", "Open Knowledge Base"),
        (key_set, "Connect Gemini",
         "An API key is configured." if key_set
         else "Add GEMINI_API_KEY to .env, then restart.", "settings", "View settings"),
        (questions > 0, "Ask your first question",
         "Answers cite the file and page or row.", "chat", "Open AI Chat"),
    ]
    cards = "".join(
        f'<article class="step{" done" if done else ""}"><span class="step-mark">'
        f'{icon("check", 16) if done else number}</span><h4>{title}</h4><p>{esc(text)}</p>'
        f'<button type="button" class="link-btn" data-nav="{view}">{action} {icon("arrow", 15)}</button>'
        f'</article>'
        for number, (done, title, text, view, action) in enumerate(steps, start=1))
    return f'<h3 class="section-title">Get started</h3><div class="steps">{cards}</div>'


def format_size(size):
    for unit in ("B", "KB", "MB"):
        if size < 1024 or unit == "MB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024


def selection(files, processed=False):
    """files is a list of (name, size). Until processed, they are not indexed."""
    if not files:
        return ""
    kinds = {}
    for name, _ in files:
        label = file_kind(name)[0]
        kinds[label] = kinds.get(label, 0) + 1
    chips = "".join(f'<span class="chip">{label} &times; {n}</span>' for label, n in kinds.items())
    total = format_size(sum(size for _, size in files))
    tone, label = (("idle", "Processed, see the result for each file below") if processed
                   else ("warn", "Selected, not indexed yet"))
    return (f'<div class="selection"><span class="pill pill-{tone}"><span class="dot"></span>'
            f'{label}</span><span>{plural(len(files), "file")} &middot; {total}</span>'
            f'<span class="chips">{chips}</span></div>')


RESULT_STYLES = {
    "success": ("check", "Indexed"), "skipped": ("skip", "Skipped"),
    "attention": ("alert", "Needs attention"), "failed": ("x", "Failed"),
}


def ingest_results(results):
    """results is a list of (kind, name, detail)."""
    if not results:
        return ""
    counts = {}
    for kind, _, _ in results:
        counts[kind] = counts.get(kind, 0) + 1
    summary = " &middot; ".join(
        f"{counts[k]} {RESULT_STYLES[k][1].lower()}" for k in RESULT_STYLES if k in counts)
    rows = "".join(
        f'<li class="result result-{kind}"><span class="result-ic">{icon(RESULT_STYLES[kind][0], 16)}</span>'
        f'<span class="result-body"><strong>{esc(name)}</strong><span>{esc(detail)}</span></span>'
        f'<span class="result-tag">{RESULT_STYLES[kind][1]}</span></li>'
        for kind, name, detail in results)
    return (f'<div class="results" role="status"><div class="results-head"><h4>Last ingestion</h4>'
            f'<span>{summary}</span></div><ul>{rows}</ul></div>')


def notice(text, tone="warn"):
    return f'<div class="notice notice-{tone}" role="status">{icon("alert", 16)}<span>{esc(text)}</span></div>'


def knowledge_table(documents):
    """documents: dicts with id, name, chunks, location."""
    if not documents:
        return (f'<div class="empty"><span class="empty-ic">{icon("database", 28)}</span>'
                f'<h4>Your knowledge base is empty</h4><p>Add files above and press Ingest. '
                f'Indexed documents will appear here.</p></div>')
    rows = "".join(
        f'<tr><td><div class="doc">{file_badge(d["name"])}<span title="{esc(d["name"])}">{esc(d["name"])}</span></div></td>'
        f'<td><span class="chip">{file_kind(d["name"])[0]}</span></td>'
        f'<td class="num">{esc(d["chunks"])}</td><td>{esc(d["location"])}</td>'
        f'<td>{pill("ok", "Indexed")}</td>'
        f'<td class="actions"><button type="button" class="row-btn danger" data-act="remove" '
        f'data-id="{esc(d["id"])}" aria-label="Remove {esc(d["name"])}">{icon("trash", 15)}<span>Remove</span></button></td></tr>'
        for d in documents)
    return ('<div class="table-wrap"><table class="docs"><thead><tr><th>Document</th>'
            '<th>File Type</th><th class="num">Chunks</th><th>Pages / Rows</th><th>Status</th>'
            f'<th class="actions">Actions</th></tr></thead><tbody>{rows}</tbody></table></div>')


def chat_header(status):
    return (f'<div class="chat-title"><span class="avatar">{icon("sparkles", 18)}</span>'
            f'<span><strong>AI Assistant</strong><small>Answers only from your documents</small></span>'
            f'{pill(*status)}</div>')


def split_citations(text, hits):
    """(parts, cited) where parts alternate plain strings and rank lists.

    Only exact labels of retrieved chunks become citations. The backend has
    already validated them."""
    ranks = {}
    for rank, hit in enumerate(hits, start=1):
        ranks.setdefault(citation_label(hit), []).append(rank)
    if not ranks:
        return [text], []
    pattern = "|".join(re.escape(f"[{label}]") for label in sorted(ranks, key=len, reverse=True))
    parts, cited = [], []
    for index, piece in enumerate(re.split(f"({pattern})", text)):
        if index % 2:
            label = piece[1:-1]
            if label not in cited:
                cited.append(label)
            parts.append((cited.index(label) + 1, ranks[label]))
        else:
            parts.append(piece)
    return parts, [(label, ranks[label]) for label in cited]


def _answer(message, latest):
    hits = message.get("hits", [])
    parts, cited = split_citations(message["text"], hits) if message["kind"] == "answer" else (
        [message["text"]], [])
    body = []
    for index, part in enumerate(parts):
        if isinstance(part, str):
            before_mark = index + 1 < len(parts)
            body.append(esc(part.rstrip(" ") if before_mark else part))
        else:
            body.append(f'<sup class="cite-mark">{part[0]}</sup>')
    chips = ""
    if cited:
        items = []
        for number, (label, ranks) in enumerate(cited, start=1):
            hit = hits[ranks[0] - 1]
            location = label[len(hit["source"]) + 2:]
            inner = (f'<span class="cite-num">{number}</span>'
                     f'<span class="cite-file">{file_badge(hit["source"])}{esc(hit["source"])}</span>'
                     f'<span class="cite-loc">{esc(location[:1].upper() + location[1:])}</span>')
            # Only the newest answer's chips open the panel: it shows that answer.
            if latest:
                items.append(f'<button type="button" class="cite" data-source="{",".join(map(str, ranks))}" '
                             f'title="Show this source">{inner}</button>')
            else:
                items.append(f'<span class="cite">{inner}</span>')
        chips = f'<div class="cites"><small>Sources</small>{"".join(items)}</div>'
    tools = [f'<button type="button" class="msg-tool" data-copy>{icon("copy", 14)}<span>Copy</span></button>']
    if latest and hits:
        tools.append(f'<button type="button" class="msg-tool" data-nav="sources">{icon("search", 14)}'
                     f'<span>{plural(len(hits), "retrieved passage")}</span></button>')
    # data-text keeps the full reply, including complete citations, for Copy.
    return (f'<div class="msg msg-ai kind-{message["kind"]}"><span class="avatar">{icon("sparkles", 16)}</span>'
            f'<div class="bubble" data-text="{esc(message["text"])}"><div class="answer">{"".join(body)}</div>'
            f'{chips}<div class="msg-tools">{"".join(tools)}</div></div></div>')


def conversation(messages, suggestions, documents):
    if not messages:
        if suggestions:
            buttons = "".join(
                f'<button type="button" class="suggest" data-act="suggest" data-q="{esc(q)}">'
                f'<span>{esc(q)}</span>{icon("arrow", 15)}</button>' for q in suggestions)
            extra = f'<div class="suggests">{buttons}</div>'
        elif not documents:
            extra = (f'<button type="button" class="btn btn-primary" data-nav="knowledge">'
                     f'{icon("upload")} Add documents first</button>')
        else:
            extra = ""
        return (f'<div class="chat-empty"><span class="chat-empty-ic">{icon("sparkles", 30)}</span>'
                f'<h3>Ask your knowledge anything.</h3><p>Answers are generated only from your uploaded '
                f'documents, with the file and page or row cited.</p>{extra}</div>')
    latest = max((i for i, m in enumerate(messages) if m["role"] == "assistant"), default=-1)
    out = []
    for index, message in enumerate(messages):
        if message["role"] == "user":
            out.append(f'<div class="msg msg-user"><div class="bubble">{esc(message["text"])}</div></div>')
        elif message["kind"] == "pending":
            out.append(f'<div class="msg msg-ai"><span class="avatar">{icon("sparkles", 16)}</span>'
                       f'<div class="bubble typing" role="status"><i></i><i></i><i></i>'
                       f'<span>Searching your documents</span></div></div>')
        else:
            out.append(_answer(message, index == latest))
    return f'<div class="thread" role="log" aria-live="polite">{"".join(out)}</div>'


def sources(question, cards, cited_ranks):
    """cards come from display.chunk_rows: rank, score, source, location, text."""
    if not cards:
        text = ("No passages to show for the last question." if question
                else "Ask a question, and the passages used to answer it will appear here.")
        return (f'<div class="empty"><span class="empty-ic">{icon("sources", 28)}</span>'
                f'<h4>No retrieved sources</h4><p>{text}</p>'
                f'<button type="button" class="btn btn-ghost" data-nav="chat">Go to AI Chat {icon("arrow")}</button></div>')
    items = []
    for rank, score, source, location, text in cards:
        cited = '<span class="cited-tag">Cited in answer</span>' if rank in cited_ranks else ""
        width = max(0, min(100, round(score * 100)))
        items.append(
            f'<details class="source" id="source-{rank}"{" open" if rank == 1 else ""}><summary>'
            f'<span class="rank">{rank}</span>{file_badge(source)}'
            f'<span class="source-meta"><strong>{esc(source)}</strong><span><span class="chip">{esc(location[:1].upper() + location[1:])}</span>{cited}</span></span>'
            f'<span class="score"><span class="score-num">{score:.3f}</span><span class="meter"><span style="width:{width}%"></span></span>'
            f'<small>similarity</small></span><span class="chev">{icon("chevron")}</span></summary>'
            f'<div class="source-text">{esc(text)}</div></details>')
    return (f'<div class="sources-head"><div><small>Passages retrieved for</small><p>{esc(question)}</p></div>'
            f'<div class="sources-tools"><button type="button" class="row-btn" data-details="open">Expand all</button>'
            f'<button type="button" class="row-btn" data-details="close">Collapse all</button></div></div>'
            f'{"".join(items)}<p class="footnote">Similarity is cosine similarity (1.0 is closest). A passage\'s '
            f'score is its best match among the whole passage and its sentences or rows.</p>')


def settings(rows, gemini):
    groups = "".join(
        f'<section class="card setting-group"><h4>{esc(title)}</h4><dl>' +
        "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in items) +
        "</dl></section>" for title, items in rows)
    return (f'<div class="settings-status">{pill(*gemini)}<span>These settings are read-only here. '
            f'To change them, edit <code>.env</code> and restart the app.</span></div>'
            f'<div class="setting-grid">{groups}</div>'
            f'<div class="notice notice-warn">{icon("shield", 16)}<span>Don\'t upload private or confidential '
            f'files. Everyone using this app shares one knowledge base and can replace or remove documents. '
            f'Questions and retrieved text are sent to the Gemini API.</span></div>')
