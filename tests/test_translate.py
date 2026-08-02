"""Разбиение текста на куски перед отправкой в переводчик."""
from micron.translate import split_for_translation


def test_short_text_stays_one_chunk():
    assert split_for_translation("Привет, это заметка.") == [
        "Привет, это заметка."]


def test_long_single_line_is_split():
    # Расшифровка приходит одной строкой без "\n" — раньше она уходила
    # в переводчик целиком и запрос падал.
    text = "Это предложение. " * 500
    chunks = split_for_translation(text, limit=100)
    assert len(chunks) > 1
    assert all(len(c) <= 100 for c in chunks)


def test_split_prefers_sentence_boundaries():
    text = "Первое предложение. Второе предложение. Третье предложение."
    chunks = split_for_translation(text, limit=40)
    assert all(len(c) <= 40 for c in chunks)
    # Ни один кусок не начинается с обрубка предыдущего предложения.
    assert all(c[0].isupper() for c in chunks if c)


def test_word_boundary_when_no_sentence_end():
    text = "слово " * 100  # ни одной точки
    chunks = split_for_translation(text, limit=50)
    assert all(len(c) <= 50 for c in chunks)
    assert "".join(chunks).replace("\n", "").replace(" ", "") == \
        text.replace(" ", "")


def test_very_long_word_is_cut_hard():
    chunks = split_for_translation("a" * 250, limit=100)
    assert [len(c) for c in chunks] == [100, 100, 50]


def test_short_lines_are_merged_back():
    # Иначе на заметку из 50 строк ушло бы 50 запросов.
    text = "\n".join(f"строка {i}" for i in range(50))
    chunks = split_for_translation(text, limit=4000)
    assert len(chunks) == 1


def test_empty_text():
    assert split_for_translation("") == [""]
