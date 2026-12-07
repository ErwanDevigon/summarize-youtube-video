"""Local LLM summarization with hard failure on bad results."""

from __future__ import annotations

from typing import Dict, Iterable

from summarize_me_this_text.summarizer import LocalSummarizer, SummarizeError

DEFAULT_STYLES = ("detailed", "structured", "bullets")

__all__ = ["SummarizeError", "generate_summaries", "DEFAULT_STYLES"]


def generate_summaries(
    text: str,
    *,
    title: str,
    language: str,
    base_url: str,
    styles: Iterable[str] | None = None,
    focus: str | None = None,
) -> Dict[str, str]:
    """
    Generate only the requested styles against a live OpenAI-compatible endpoint.
    Delegates to LocalSummarizer (context-aware truncation + optional focus).
    Raises SummarizeError if any style fails.
    """
    wanted = tuple(styles) if styles is not None else DEFAULT_STYLES
    summarizer = LocalSummarizer(base_url=base_url)
    return summarizer.summarize(
        text,
        title=title,
        language=language,
        styles=wanted,
        focus=focus,
        raise_on_error=True,
    )
