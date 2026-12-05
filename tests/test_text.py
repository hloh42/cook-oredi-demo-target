import pytest
from demo_lib.text import truncate, word_count


def test_truncate_short_text_unchanged():
    assert truncate("hello", 10) == "hello"


def test_truncate_long_text_adds_ellipsis():
    assert truncate("hello world", 8) == "hello..."


def test_truncate_negative_raises():
    with pytest.raises(ValueError):
        truncate("hello", -1)


def test_word_count_basic():
    assert word_count("kopi o kosong") == 3
    assert word_count("   ") == 0
