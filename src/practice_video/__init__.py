"""Timestamped notes for local practice videos."""

from importlib import import_module


def load_review():
    try:
        return import_module(".review", __name__)
    except ModuleNotFoundError as error:
        if not (error.name == "PySide6" or (error.name or "").startswith("PySide6.")):
            raise
        raise ValueError(
            "The review window needs the review extra and Python 3.11 through 3.15. "
            "For a GitHub install, run uv add 'practice-video[review]'. "
            "In a source checkout, run uv sync --extra review."
        ) from error
    except ImportError as error:
        raise ValueError(f"Could not load the review window ({error}).") from error
