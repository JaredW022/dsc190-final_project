"""Timestamped notes for local practice videos."""

from importlib import import_module


def load_review():
    try:
        return import_module(".review", __name__)
    except ModuleNotFoundError as error:
        if not (error.name == "PySide6" or (error.name or "").startswith("PySide6.")):
            raise
        raise ValueError(
            "The review window needs PySide6. Run 'uv sync' in your project "
            "using Python 3.10 through 3.15."
        ) from error
    except ImportError as error:
        raise ValueError(f"Could not load the review window ({error}).") from error
