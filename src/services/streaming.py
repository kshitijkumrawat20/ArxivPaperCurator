"""Helpers for normalizing provider-specific streaming content."""

from typing import Any


def streamed_content_to_text(content: Any) -> str:
    """Extract text from plain strings and structured provider content blocks."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, (list, tuple)):
        return "".join(streamed_content_to_text(part) for part in content)
    if isinstance(content, dict):
        if "text" in content:
            return streamed_content_to_text(content["text"])
        if "content" in content:
            return streamed_content_to_text(content["content"])
        return ""

    text = getattr(content, "text", None)
    if text is not None:
        return streamed_content_to_text(text)
    nested_content = getattr(content, "content", None)
    if nested_content is not None:
        return streamed_content_to_text(nested_content)
    return ""
