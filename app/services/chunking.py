"""Text chunking helper.

Kept in its own small module with no external dependencies so it is easy to
understand and unit test.
"""


def _find_sentence_break(text: str, start: int, end: int, min_pos: int) -> int:
    """Find the rightmost sentence-ending boundary inside text[start:end].

    Returns the slice index right after the punctuation mark, or -1 if none
    is found at or after `min_pos`.
    """
    best = -1
    for ending in (". ", "! ", "? "):
        idx = text.rfind(ending, start, end + 1)
        if idx != -1:
            candidate = idx + 1  # Keep the punctuation, drop the trailing space
            if min_pos <= candidate <= end and candidate > best:
                best = candidate
    return best


def _snap_to_word_start(text: str, pos: int, fallback_end: int) -> int:
    """Move `pos` forward if needed so the next chunk never starts mid-word."""
    total_len = len(text)
    if pos <= 0 or pos >= total_len:
        return pos

    # Already right after a space
    if text[pos - 1] == " ":
        return pos + 1 if text[pos] == " " else pos

    # Landed directly on a space
    if text[pos] == " ":
        return pos + 1

    # Inside a word: advance to the start of the following word
    next_space = text.find(" ", pos)
    if next_space != -1 and next_space + 1 < total_len:
        return next_space + 1

    # No later space in text; jump past the current chunk's end
    return fallback_end + 1 if fallback_end < total_len and text[fallback_end] == " " else fallback_end


def chunk_text(text: str, chunk_size: int = 500, chunk_overlap: int = 50) -> list[str]:
    """Split `text` into overlapping chunks without ever breaking inside a word.

    Prefers breaking at sentence boundaries ('.', '!', '?') when possible,
    falling back to whitespace boundaries.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than 0")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and less than chunk_size")

    # Normalize newlines and repeated spaces so chunks are clean and predictable
    cleaned = " ".join(text.split())
    if not cleaned:
        return []

    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    total_len = len(cleaned)

    while start < total_len:
        end = min(start + chunk_size, total_len)

        if end < total_len:
            # Prefer a sentence end in the latter two-thirds of the window
            min_sentence_pos = start + max(1, chunk_size // 3)
            split_at = _find_sentence_break(cleaned, start, end, min_sentence_pos)

            # Otherwise break at the last whitespace within the window
            if split_at == -1:
                space_idx = cleaned.rfind(" ", start, end + 1)
                if space_idx > start:
                    split_at = space_idx

            # If a single word is longer than chunk_size, extend to its end
            # rather than splitting inside the word
            if split_at == -1:
                next_space = cleaned.find(" ", end)
                split_at = next_space if next_space != -1 else total_len

            end = split_at

        chunk = cleaned[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= total_len:
            break

        # Rewind by chunk_overlap, then snap to a clean word start
        raw_next = max(end - chunk_overlap, start + 1)
        next_start = _snap_to_word_start(cleaned, raw_next, end)

        # Guarantee forward progress in all cases
        start = next_start if next_start > start else end + 1

    return chunks
