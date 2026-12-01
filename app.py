"""Start the app: build the pipeline once, then the Gradio interface."""
import logging

try:  # Present on Hugging Face ZeroGPU hardware; not needed on your computer.
    import spaces
except ImportError:
    spaces = None

from assistant import config
from assistant.embeddings import get_embedder
from assistant.pipeline import Pipeline
from ui.layout import build_app
from ui.theme import launch_options

if spaces is not None:
    @spaces.GPU
    def _zerogpu_placeholder():
        """ZeroGPU expects a decorated function. The app runs on CPU and never calls it."""

logging.basicConfig(level=logging.INFO)
demo = build_app(Pipeline(get_embedder()))

if __name__ == "__main__":
    demo.queue().launch(**launch_options(f"{config.MAX_FILE_MB}mb"))
