"""Чтение, запись и — главное — удаление файлов заметок."""
from micron import notes


def test_save_and_read_roundtrip(tmp_path):
    path = notes.save_note(str(tmp_path), "Текст заметки")
    assert notes.read_note(path) == ("Текст заметки", None)


def test_translation_roundtrip(tmp_path):
    path = notes.save_note(str(tmp_path), "Текст заметки")
    notes.append_translation(path, "Note text")
    assert notes.read_note(path) == ("Текст заметки", "Note text")


def test_second_note_in_same_second_gets_suffix(tmp_path):
    first = notes.save_note(str(tmp_path), "раз")
    second = notes.save_note(str(tmp_path), "два")
    assert first != second
    assert notes.is_note_file(second)


def test_is_note_file_recognises_own_names():
    assert notes.is_note_file("2026-08-02_18-54-22.txt")
    assert notes.is_note_file(r"C:\notes\2026-08-02_18-54-22_2.txt")


def test_is_note_file_rejects_foreign_names():
    for name in ("заметки.txt", "readme.txt", "2026-08-02.txt",
                 "2026-08-02_18-54-22.txt.exe", "budget.xlsx"):
        assert not notes.is_note_file(name), name


def test_list_notes_ignores_foreign_txt(tmp_path):
    notes.save_note(str(tmp_path), "моя заметка")
    (tmp_path / "важный документ.txt").write_text("не трогать", encoding="utf-8")
    listed = notes.list_notes(str(tmp_path))
    assert len(listed) == 1


def test_delete_notes_refuses_foreign_files(tmp_path):
    # Защита от «Очистить всё» в чужой папке: пользователь может указать
    # в настройках, скажем, «Документы».
    victim = tmp_path / "важный документ.txt"
    victim.write_text("не трогать", encoding="utf-8")
    deleted, failed = notes.delete_notes([str(victim)])
    assert (deleted, failed) == (0, 1)
    assert victim.exists()


def test_delete_notes_removes_own_files(tmp_path):
    path = notes.save_note(str(tmp_path), "на удаление")
    assert notes.delete_notes([path]) == (1, 0)
    assert notes.list_notes(str(tmp_path)) == []


def test_list_notes_on_missing_dir_is_empty(tmp_path):
    assert notes.list_notes(str(tmp_path / "нет-такой-папки")) == []
