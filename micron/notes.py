"""Сохранение заметок с расшифровками в текстовые файлы."""
import os
import re
from datetime import datetime

# Заметку узнаём по имени, которое сгенерировали сами: 2026-08-02_18-54-22.txt
# (с возможным суффиксом _2 при совпадении секунды). Всё остальное в notes_dir
# приложению не принадлежит — иначе «Очистить всё» снесло бы чужие .txt,
# если пользователь укажет в настройках, скажем, папку «Документы».
NOTE_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(_\d+)?\.txt$")


def is_note_file(path):
    return bool(NOTE_NAME_RE.match(os.path.basename(path)))


def save_note(notes_dir, text):
    """Создаёт notes_dir при необходимости и сохраняет заметку. Возвращает путь."""
    os.makedirs(notes_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = os.path.join(notes_dir, f"{stamp}.txt")
    n = 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(notes_dir, f"{stamp}_{n}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n")
    return path


def update_note(path, text):
    """Перезаписывает файл заметки (после правки или добавления перевода)."""
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.rstrip() + "\n")


MARKER = "--- English ---"


def list_notes(notes_dir):
    """[(путь, имя, превью-строка)] — новые сверху."""
    try:
        files = [f for f in os.listdir(notes_dir) if NOTE_NAME_RE.match(f)]
    except OSError:
        return []
    items = []
    for name in sorted(files, reverse=True):
        path = os.path.join(notes_dir, name)
        preview = ""
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.read(200).strip().splitlines()
            preview = lines[0] if lines else ""
        except OSError:
            pass
        items.append((path, name[:-4], preview))
    return items


def read_note(path):
    """Возвращает (русский_текст, перевод_или_None)."""
    with open(path, encoding="utf-8") as f:
        content = f.read()
    if MARKER in content:
        ru, en = content.split(MARKER, 1)
        return ru.strip(), en.strip() or None
    return content.strip(), None


def delete_notes(paths):
    """Удаляет файлы заметок. Возвращает (удалено, не_удалось)."""
    deleted, failed = 0, 0
    for p in paths:
        if not is_note_file(p):   # страховка: удаляем только свои файлы
            failed += 1
            continue
        try:
            os.remove(p)
            deleted += 1
        except OSError:
            failed += 1
    return deleted, failed


def append_translation(path, translation):
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n--- English ---\n" + translation.rstrip() + "\n")
