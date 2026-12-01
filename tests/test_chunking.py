"""Unit tests for the text chunking helper."""

import pytest

from app.services.chunking import chunk_text


def test_empty_or_whitespace_returns_empty_list():
    assert chunk_text("") == []
    assert chunk_text("   \n\t  ") == []


def test_short_text_returns_single_chunk():
    text = "Short sentence that fits in one chunk."
    assert chunk_text(text, chunk_size=100, chunk_overlap=10) == [text]


def test_prefers_sentence_boundaries():
    text = (
        "First sentence ends here. "
        "Second sentence ends here. "
        "Third sentence is also here."
    )
    chunks = chunk_text(text, chunk_size=55, chunk_overlap=10)

    assert len(chunks) >= 2
    assert chunks[0].endswith(".")


def test_never_breaks_inside_a_word():
    text = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda"
    chunks = chunk_text(text, chunk_size=20, chunk_overlap=5)

    words = set(text.split())
    for chunk in chunks:
        # Every token in every chunk must be a complete original word
        for token in chunk.split():
            assert token in words


def test_single_word_longer_than_chunk_size_is_not_split():
    long_word = "supercalifragilisticexpialidocious"
    text = f"start {long_word} end"
    chunks = chunk_text(text, chunk_size=10, chunk_overlap=2)

    assert any(long_word in chunk for chunk in chunks)


def test_invalid_chunk_parameters_raise_value_error():
    with pytest.raises(ValueError):
        chunk_text("hello world", chunk_size=0, chunk_overlap=0)

    with pytest.raises(ValueError):
        chunk_text("hello world", chunk_size=50, chunk_overlap=-1)

    with pytest.raises(ValueError):
        chunk_text("hello world", chunk_size=50, chunk_overlap=50)
