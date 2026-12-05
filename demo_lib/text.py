"""Small text utilities for Cook Oredi demo."""


def truncate(text: str, max_length: int) -> str:
    """Truncate text to max_length, appending '...' if shortened."""
    if max_length < 0:
        raise ValueError("max_length must be non-negative")
    if len(text) <= max_length:
        return text
    if max_length <= 3:
        return text[:max_length]
    return text[: max_length - 3] + "..."


def word_count(text: str) -> int:
    """Return the number of whitespace-separated words."""
    return len(text.split())
