"""Gradio layout and event wiring."""
import os

import gradio as gr

from assistant import config
from assistant.loaders import LOADERS

from . import APP_NAME, components as html
from . import services

TEXT_PLACEHOLDER = "Ask a question about your documents..."


def build_app(pipeline):
    if not isinstance(pipeline.generate, services.GeminiMonitor):
        pipeline.generate = services.GeminiMonitor(pipeline.generate)
    monitor = pipeline.generate
    suggestions = services.Suggestions(pipeline)

    # ---- screen state -------------------------------------------------------
    def system_state(documents):
        if not config.gemini_api_key():
            return ("error", "Setup needed: add a Gemini API key")
        if not documents:
            return ("warn", "Waiting for documents")
        if monitor.last == "error":
            return ("warn", "Ready, but the last request failed")
        return ("ok", "Ready to answer")

    def refresh(messages, asked):
        """Redraw everything that depends on the knowledge base or Gemini."""
        documents = services.snapshot(pipeline)
        chunks = sum(d["chunks"] for d in documents)
        formats = sorted({html.file_kind(d["source"])[0] for d in documents})
        system, gemini = system_state(documents), monitor.status()
        # "Online" only after a real Gemini request has succeeded.
        chat = {"ok": ("ok", "Online"), "idle": ("idle", "Ready, Gemini not tested yet"),
                "error": ("error", gemini[1])}[gemini[0]]
        if gemini[1] == "API key missing":
            chat = ("error", "Offline: API key missing")
        questions = suggestions.get(documents) if not messages else []
        return (
            html.hero(system),
            html.stats(len(documents), chunks, asked, formats),
            html.getting_started(len(documents), asked, bool(config.gemini_api_key())),
            html.sidebar_status(("ok" if system[0] == "ok" else system[0],
                                 "Ready" if system[0] == "ok" else system[1].split(":")[0]),
                                gemini),
            html.knowledge_table(documents),
            html.chat_header(chat),
            html.conversation(messages, questions, len(documents)),
            html.settings(services.settings_rows(pipeline), gemini),
        )

    # ---- ingestion ----------------------------------------------------------
    def show_selection(paths, processed=False):
        files = [(os.path.basename(p), os.path.getsize(p)) for p in paths or []
                 if os.path.exists(p)]
        return html.selection(files, processed)

    def lock_ingest():
        return gr.update(value="Processing...", interactive=False)

    def unlock_ingest():
        return gr.update(value="Ingest documents", interactive=True)

    def run_ingest(paths, replace, progress=gr.Progress()):
        # The Replace tick applies to one upload only, so it is cleared afterwards.
        if not paths:
            return html.notice("Choose at least one file first."), False, ""
        total = len(paths)

        def on_stage(number, name, stage):
            # The bar counts finished files; the label is the step now starting.
            progress((number - 1) / total,
                     desc=f"{services.STAGES[stage]}: {name} (file {number} of {total})")

        progress(0, desc="Processing files")
        try:
            results = services.ingest(pipeline, paths, bool(replace), on_stage)
        except Exception:
            services.log.exception("Ingestion failed")
            return (html.notice("Ingestion failed. Check the server log.", "error"), False,
                    gr.skip())
        # Toast text is fixed wording and counts only: no file names.
        done = sum(kind == "success" for kind, _, _ in results)
        problems = sum(kind in ("failed", "attention") for kind, _, _ in results)
        skipped = total - done - problems
        parts = [f"{done} indexed"] + ([f"{skipped} already stored"] if skipped else [])
        if problems:
            parts.append(f"{problems} not indexed (details below the button)")
        (gr.Warning if problems else gr.Info)(", ".join(parts) + ".", duration=4)
        return html.ingest_results(results), False, show_selection(paths, processed=True)

    # ---- removal ------------------------------------------------------------
    def pick_row(event: gr.EventData):
        data = event._data or {}
        for document in services.snapshot(pipeline):
            if data.get("act") == "remove" and document["id"] == data.get("id"):
                text = (f"Remove {document['name']} and its {html.plural(document['chunks'], 'chunk')}? "
                        "This affects everyone using the app. To add it back, upload it again.")
                return document["id"], gr.update(visible=True), html.notice(text, "error")
        return None, gr.update(visible=False), ""

    def cancel_remove():
        return None, gr.update(visible=False), ""

    def confirm_remove(digest):
        name = services.remove_document(pipeline, digest)
        if name is not None:
            gr.Info("Document removed from the knowledge base.", duration=4)
        return None, gr.update(visible=False), ""

    # ---- chat ---------------------------------------------------------------
    def composer(enabled):
        return (gr.update(interactive=enabled), gr.update(interactive=enabled),
                gr.update(interactive=enabled))

    def begin(text, messages):
        """Show the question at once and lock the composer while it is answered."""
        text = (text or "").strip()
        if not text:
            return gr.skip(), gr.skip(), gr.skip(), messages, gr.skip(), None
        messages = messages + [
            {"role": "user", "text": services.shorten(text)},
            {"role": "assistant", "text": "", "kind": "pending"}]
        box, send, clear = composer(False)
        return (gr.update(value="", interactive=False), send, clear, messages,
                html.conversation(messages, [], 1), text)

    def respond(question, messages, asked):
        if not question:
            return (*composer(True), messages, gr.skip(), None, asked, gr.skip())
        message, cards, cited = services.ask(pipeline, question)
        messages = [m for m in messages if m.get("kind") != "pending"] + [message]
        return (*composer(True), messages, html.conversation(messages, [], 1), None, asked + 1,
                html.sources(services.shorten(question), cards, cited))

    def pick_suggestion(event: gr.EventData):
        data = event._data or {}
        return data.get("q", "") if data.get("act") == "suggest" else gr.skip()

    def clear_chat():
        return [], html.sources("", [], [])

    # Buttons inside custom HTML report which one was pressed.
    forward_clicks = """
    element.addEventListener('click', (e) => {
      const b = e.target.closest('[data-act]');
      if (b) trigger('click', {act: b.dataset.act, id: b.dataset.id, q: b.dataset.q});
    });
    """

    def block(value="", **kwargs):
        return gr.HTML(value, padding=False, apply_default_css=False, **kwargs)

    with gr.Blocks(title=f"{APP_NAME} | AI & Machine Learning Knowledge Assistant",
                   fill_width=True) as demo:
        messages = gr.State([])
        asked = gr.State(0)
        pending = gr.State(None)
        removing = gr.State(None)

        block(html.mobile_bar(), elem_id="topbar")
        with gr.Column(elem_id="sidebar"):
            block(html.navigation(), elem_id="nav")
            side_status = block(elem_id="side-status")

        with gr.Column(elem_id="main"):
            with gr.Column(elem_id="view-overview", elem_classes="view"):
                hero = block()
                stats = block()
                steps = block()

            with gr.Column(elem_id="view-knowledge", elem_classes="view"):
                block(html.heading("Knowledge Base", "Add documents and manage what the assistant can search."))
                with gr.Column(elem_classes="card upload-card"):
                    block('<div class="card-head"><h3>Upload documents</h3><p>Drag files into the box, '
                          f'or browse. PDF, DOCX, TXT, MD or CSV, up to {config.MAX_FILE_MB} MB each.</p></div>')
                    files = gr.File(label="Files to ingest", show_label=False, file_count="multiple",
                                    file_types=list(LOADERS), type="filepath", elem_id="uploader")
                    selected = block()
                    with gr.Row(elem_id="ingest-row", equal_height=True):
                        replace = gr.Checkbox(
                            label="Replace stored files that have the same name", value=False,
                            info="Off: a changed file with an existing name is not stored. On: it replaces "
                                 "the stored version. Resets after each upload.",
                            elem_id="replace", scale=4)
                        ingest_button = gr.Button("Ingest documents", variant="primary",
                                                  elem_id="ingest", scale=1, min_width=190)
                    results = block(elem_id="ingest-results", min_height=0)
                block('<h3 class="section-title">Indexed documents</h3>')
                with gr.Row(elem_id="confirm", visible=False) as confirm_row:
                    confirm_text = block()
                    cancel_button = gr.Button("Cancel", elem_classes="btn-secondary", scale=0, min_width=100)
                    remove_button = gr.Button("Remove document", elem_classes="btn-danger", scale=0, min_width=170)
                table = block(elem_id="kb-table", js_on_load=forward_clicks)

            with gr.Column(elem_id="view-chat", elem_classes="view"):
                with gr.Column(elem_id="chat-card", elem_classes="card"):
                    with gr.Row(elem_id="chat-head", equal_height=True):
                        chat_head = block()
                        clear_button = gr.Button("Clear conversation", elem_classes="btn-secondary",
                                                 elem_id="clear", scale=0, min_width=160)
                    chat = block(elem_id="chat-log", js_on_load=forward_clicks)
                    with gr.Row(elem_id="composer", equal_height=True):
                        question = gr.Textbox(label="Your question", show_label=False, lines=1, max_lines=1,
                                              placeholder=TEXT_PLACEHOLDER, container=False,
                                              elem_id="question", scale=1)
                        send_button = gr.Button("Send", variant="primary", elem_id="send",
                                                scale=0, min_width=104)
                    block('<p class="composer-note">Press Enter to send. Each question is answered on its own, '
                          'so include the full context.</p>')

            with gr.Column(elem_id="view-sources", elem_classes="view"):
                block(html.heading("Retrieved Sources", "See exactly which passages the latest answer was given."))
                source_panel = block(html.sources("", [], []), elem_id="source-panel")

            with gr.Column(elem_id="view-settings", elem_classes="view"):
                block(html.heading("Settings", "The configuration this app is running with."))
                settings_panel = block()

        # ---- wiring (internal events are not exposed as a public API) --------
        screen = [hero, stats, steps, side_status, table, chat_head, chat, settings_panel]
        private = {"api_visibility": "private"}
        quiet = {**private, "show_progress": "hidden"}

        def then_refresh(event):
            return event.then(refresh, [messages, asked], screen, **quiet)

        demo.load(refresh, [messages, asked], screen, **quiet)
        files.change(show_selection, files, selected, **quiet)
        flow = ingest_button.click(lock_ingest, None, ingest_button, **quiet)
        flow = flow.then(run_ingest, [files, replace], [results, replace, selected],
                         show_progress="full", show_progress_on=results, **private)
        then_refresh(flow.then(unlock_ingest, None, ingest_button, **quiet))

        table.click(pick_row, None, [removing, confirm_row, confirm_text], **quiet)
        cancel_button.click(cancel_remove, None, [removing, confirm_row, confirm_text], **quiet)
        then_refresh(remove_button.click(confirm_remove, removing,
                                         [removing, confirm_row, confirm_text], **quiet))

        begin_out = [question, send_button, clear_button, messages, chat, pending]
        answer_out = [question, send_button, clear_button, messages, chat, pending, asked, source_panel]

        def answer_flow(event):
            event = event.then(respond, [pending, messages, asked], answer_out, **quiet)
            then_refresh(event)

        for trigger in (question.submit, send_button.click):
            answer_flow(trigger(begin, [question, messages], begin_out, trigger_mode="once", **quiet))
        picked = chat.click(pick_suggestion, None, question, trigger_mode="once", **quiet)
        answer_flow(picked.then(begin, [question, messages], begin_out, **quiet))

        then_refresh(clear_button.click(clear_chat, None, [messages, source_panel], **quiet))
    return demo
