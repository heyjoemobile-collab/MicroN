"""Перевод заметки на английский.

ВНИМАНИЕ: это единственное место, где текст заметки покидает компьютер —
он уходит на серверы Google Translate. Всё остальное в приложении офлайн.
"""
import re

MAX_CHUNK = 4000


def _cut_point(line, limit):
    """Где разрезать слишком длинную строку: после последнего конца предложения
    в пределах лимита, иначе по последнему пробелу, иначе жёстко по лимиту."""
    window = line[:limit]
    end = None
    for m in re.finditer(r"[.!?…]\s", window):
        end = m.end()
    if end:
        return end
    space = window.rfind(" ")
    return space + 1 if space > 0 else limit


def split_for_translation(text, limit=MAX_CHUNK):
    """Режет текст на куски не длиннее limit — API ограничивает длину запроса.

    Резать только по "\\n" недостаточно: Transcriber склеивает сегменты через
    пробел и возвращает всё одной строкой, поэтому длинная заметка уходила
    одним запросом и он падал. Сначала дорезаем сами строки, потом склеиваем
    короткие обратно, чтобы не слать по запросу на строку.
    """
    lines = []
    for line in text.split("\n"):
        while len(line) > limit:
            cut = _cut_point(line, limit)
            lines.append(line[:cut].rstrip())
            line = line[cut:].lstrip()
        lines.append(line)

    chunks, cur = [], ""
    for line in lines:
        if cur and len(cur) + 1 + len(line) > limit:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    chunks.append(cur)
    return chunks


def to_english(text):
    """Переводит русский текст на английский. Требует интернета.

    Отправляет текст заметки в Google Translate — вызывать только по явному
    действию пользователя."""
    from deep_translator import GoogleTranslator

    translator = GoogleTranslator(source="ru", target="en")
    return "\n".join(
        translator.translate(c) if c.strip() else c
        for c in split_for_translation(text)
    )
