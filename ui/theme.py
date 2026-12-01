"""Gradio theme, stylesheet and script, passed to launch()."""
from pathlib import Path

import gradio as gr

ASSETS = Path(__file__).parent / "assets"
# System fonts only: crisp on macOS and Windows, and nothing is downloaded.
FONT = ["-apple-system", "BlinkMacSystemFont", "Segoe UI", "Inter", "Roboto",
        "Helvetica Neue", "Arial", "sans-serif"]
MONO = ["SF Mono", "Cascadia Mono", "Consolas", "Menlo", "monospace"]


def theme():
    return gr.themes.Base(font=FONT, font_mono=MONO).set(
        body_background_fill="#F7F6FC", body_text_color="#211D30",
        body_text_color_subdued="#77718B", background_fill_primary="#FFFFFF",
        background_fill_secondary="#F0EDFA", border_color_primary="#E8E4F0",
        border_color_accent="#7657E8", color_accent="#7657E8", color_accent_soft="#F0EDFA",
        block_background_fill="#FFFFFF", block_border_color="#E8E4F0", block_shadow="none",
        input_background_fill="#FFFFFF", input_border_color="#E8E4F0",
        input_border_color_focus="#7657E8", input_shadow="none", input_shadow_focus="none",
        button_primary_background_fill="#7657E8",
        button_primary_background_fill_hover="#6444D5", button_primary_text_color="#FFFFFF",
        button_primary_border_color="#7657E8", button_primary_shadow="none",
        button_secondary_background_fill="#FFFFFF",
        button_secondary_background_fill_hover="#F0EDFA",
        button_secondary_border_color="#E8E4F0", button_secondary_text_color="#211D30",
        checkbox_background_color_selected="#7657E8", checkbox_border_color_selected="#7657E8",
        checkbox_border_color_focus="#7657E8", loader_color="#7657E8",
        slider_color="#7657E8", link_text_color="#6444D5",
    )


def launch_options(max_file_size):
    script = (ASSETS / "app.js").read_text(encoding="utf-8")
    styles = (ASSETS / "styles.css").read_text(encoding="utf-8")
    return {
        "theme": theme(),
        # In the head, not css=: Gradio rewrites css= selectors, which would break
        # the rules that depend on the current view and screen size.
        "head": f"<style>{styles}</style><script>{script}</script>",
        "footer_links": [],
        "max_file_size": max_file_size,
    }
