"""microN — голосовые заметки из трея: запись, расшифровка (ru), перевод."""
import contextlib
import ctypes
import gc
import os
import subprocess
import threading
import time
import tkinter as tk

import pystray

from micron import notes, translate, ui
from micron.config import Config
from micron.hotkeys import Bindings
from micron.recorder import SAMPLE_RATE, Recorder
from micron.transcriber import Transcriber

IDLE, RECORDING, BUSY = "idle", "recording", "busy"
MIN_SECONDS = 0.5


class App:
    def __init__(self):
        self.config = Config()
        self.state = IDLE
        self.recorder = Recorder()
        self.transcriber = Transcriber(
            self.config["model_size"], self.config["language"]
        )

        self.root = tk.Tk()
        self.root.withdraw()
        self.overlay = ui.Overlay(self.root, self.config, self.toggle)

        self.icon = pystray.Icon(
            "microN", ui.ICON_IDLE, "microN — готов",
            menu=pystray.Menu(
                pystray.MenuItem(
                    "Начать/остановить запись", lambda: self.toggle(),
                    default=True),
                pystray.MenuItem("История заметок", self.open_history),
                pystray.MenuItem("Открыть папку заметок", self.open_notes),
                pystray.MenuItem("Настройки", self.open_settings),
                pystray.MenuItem("Выход", self.quit),
            ),
        )

        self.bindings = Bindings(self.toggle)
        self.apply_bindings()

    # --- запуск/выход ---

    def run(self):
        self.icon.run_detached()
        threading.Thread(target=self._preload_model, daemon=True).start()
        self.root.mainloop()

    def quit(self):
        """Вызывается из потока меню pystray — завершаем всё сами, без tkinter:
        root.after из чужого потока может не разбудить mainloop, и процесс
        зависал, оставляя иконку в трее."""
        # Идёт расшифровка — ждём её, иначе os._exit убьёт фоновый поток и
        # надиктованная заметка не сохранится. Выход вызывается из потока
        # pystray, mainloop продолжает крутиться, поэтому _on_transcribed
        # успевает отработать и записать файл.
        if self.state == BUSY:
            self.notify("Дожидаюсь расшифровки, чтобы не потерять заметку…")
            deadline = time.monotonic() + 30
            while self.state == BUSY and time.monotonic() < deadline:
                time.sleep(0.1)
        with contextlib.suppress(Exception):
            if self.recorder.is_recording:
                self.recorder.stop()
        with contextlib.suppress(Exception):
            self.icon.visible = False
            self.icon.stop()
        with contextlib.suppress(Exception):
            import keyboard
            import mouse
            keyboard.unhook_all()
            mouse.unhook_all()
        time.sleep(0.3)  # даём трею убрать иконку
        # keyboard/mouse держат свои потоки-хуки — завершаем процесс жёстко.
        os._exit(0)

    # --- вспомогательное ---

    def _preload_model(self):
        if self.config.load_error:
            self.notify(self.config.load_error)
            self.config.load_error = None
        if not self.transcriber.is_loaded:
            self.notify("Загружаю модель распознавания… "
                        "(при первом запуске — скачивание)")
            try:
                self.transcriber.load()
                self.notify("Модель готова. X2 или "
                            f"{self.config['hotkey'] or 'хоткей'} — запись.")
            except Exception as e:
                self.notify(f"Ошибка загрузки модели: {e}")

    def notify(self, msg):
        with contextlib.suppress(Exception):
            self.icon.notify(msg, "microN")

    def set_state(self, state):
        self.state = state
        icon, title = {
            IDLE: (ui.ICON_IDLE, "microN — готов"),
            RECORDING: (ui.ICON_REC, "microN — идёт запись"),
            BUSY: (ui.ICON_BUSY, "microN — расшифровка…"),
        }[state]
        self.icon.icon = icon
        self.icon.title = title

    def apply_bindings(self):
        try:
            self.bindings.apply(self.config["hotkey"], self.config["mouse_button"])
        except Exception as e:
            self.notify(f"Не удалось назначить сочетание: {e}")

    # --- основной цикл записи ---

    def toggle(self):
        """Вызывается из потоков keyboard/mouse/pystray — уводим в поток tk."""
        self.root.after(0, self._toggle)

    def _toggle(self):
        if self.state == BUSY:
            self.notify("Ещё идёт расшифровка предыдущей записи")
            return
        if self.state == IDLE:
            try:
                self.recorder.start(self.config["input_device"])
            except Exception as e:
                self.notify(f"Микрофон недоступен: {e}")
                return
            self.set_state(RECORDING)
            self.overlay.show_recording()
        else:
            audio = self.recorder.stop()
            if audio is None or len(audio) < SAMPLE_RATE * MIN_SECONDS:
                self.set_state(IDLE)
                self.overlay.hide()
                self.notify("Запись слишком короткая — заметка не создана")
                return
            self._measure_peak(audio)
            if self.config["save_last_recording"]:
                self._save_last_recording(audio)
            self.set_state(BUSY)
            self.overlay.show_busy()
            threading.Thread(
                target=self._transcribe, args=(audio,), daemon=True
            ).start()

    def _measure_peak(self, audio):
        """Пиковый уровень записи — по нему отличаем тишину от нераспознанной речи."""
        self._last_peak = float(abs(audio).max()) if len(audio) else 0.0

    def _save_last_recording(self, audio):
        """Дамп записи в WAV для отладки микрофона. Пишет голос пользователя на
        диск в открытом виде, поэтому включается только вручную в настройках."""
        import wave

        import numpy as np

        try:
            path = os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "last_recording.wav")
            pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2")
            with wave.open(path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SAMPLE_RATE)
                w.writeframes(pcm.tobytes())
        except OSError:
            pass

    def _transcribe(self, audio):
        try:
            text = self.transcriber.transcribe(audio)
            err = None
        except Exception as e:
            text, err = None, str(e)
        self.root.after(0, lambda: self._on_transcribed(text, err))

    def _on_transcribed(self, text, err):
        self.set_state(IDLE)
        self.overlay.hide()
        if err:
            self.notify(f"Ошибка расшифровки: {err}")
            return
        if not text:
            peak = getattr(self, "_last_peak", 0.0)
            hint = (" Запись: last_recording.wav"
                    if self.config["save_last_recording"]
                    else " Включите «сохранять последнюю запись» в Настройках, "
                         "чтобы послушать, что записалось.")
            if peak < 0.005:
                self.notify(f"В записи тишина (уровень {peak:.3f}) — проверьте "
                            f"микрофон в Настройках.{hint}")
            else:
                self.notify(f"Речь не распознана — заметка не создана.{hint}")
            return
        try:
            path = notes.save_note(self.config["notes_dir"], text)
        except OSError as e:
            path = None
            self.notify(f"Не удалось сохранить файл заметки: {e}")
        if self.config["paste_mode"]:
            if self.config["paste_lang"] == "en":
                threading.Thread(target=self._translate_and_paste,
                                 args=(text, path), daemon=True).start()
            else:
                self._paste(text)
            return
        self._note_window(text, path)

    MODIFIERS = ("ctrl", "alt", "shift", "windows")

    def _paste(self, text):
        """Вставляет текст в позицию курсора: через буфер обмена + Ctrl+V.

        Текст проходит через системный буфер обмена и остаётся там после
        вставки — его прочитает любое приложение и журнал буфера (Win+V)."""
        import keyboard

        # Запись останавливают тем же хоткеем, и модификаторы часто ещё зажаты:
        # отправленный поверх них ctrl+v сложится в чужое сочетание.
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if not any(keyboard.is_pressed(k) for k in self.MODIFIERS):
                break
            time.sleep(0.02)

        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        keyboard.send("ctrl+v")

    def _translate_and_paste(self, text, path):
        try:
            result = translate.to_english(text)
            if path:
                notes.append_translation(path, result)
        except Exception:
            result = text
            self.notify("Перевод не удался (нет интернета?) — "
                        "вставляю русский текст")
        self.root.after(0, lambda: self._paste(result))

    def _note_window(self, text, path, translation=None):
        ui.NoteWindow(
            self.root, text, path,
            translate_fn=translate.to_english,
            update_fn=notes.update_note,
            append_fn=notes.append_translation,
            translation=translation,
            history_fn=lambda: self.root.after(0, self._show_history),
        )

    # --- меню трея ---

    def open_notes(self):
        notes_dir = self.config["notes_dir"]
        os.makedirs(notes_dir, exist_ok=True)
        # Абсолютный путь к explorer.exe: CreateProcess ищет по имени сначала
        # в каталоге приложения, так что подложенный туда explorer.exe
        # запустился бы вместо системного.
        explorer = os.path.join(
            os.environ.get("WINDIR", r"C:\Windows"), "explorer.exe")
        subprocess.Popen([explorer, os.path.abspath(notes_dir)])

    def open_history(self):
        self.root.after(0, self._show_history)

    def _show_history(self):
        existing = getattr(self, "_history", None)
        if existing is not None and existing.win.winfo_exists():
            existing.refresh()
            existing.lift()
            return
        self._history = ui.HistoryWindow(
            self.root,
            list_fn=lambda: notes.list_notes(self.config["notes_dir"]),
            open_fn=self._open_note_file,
            delete_fn=notes.delete_notes,
            notes_dir=self.config["notes_dir"],
        )

    def _open_note_file(self, path):
        try:
            text, translation = notes.read_note(path)
        except OSError as e:
            self.notify(f"Не удалось открыть заметку: {e}")
            return
        self._note_window(text, path, translation)

    def open_settings(self):
        self.root.after(0, lambda: ui.SettingsWindow(
            self.root, self.config, self._on_settings_saved))

    def _on_settings_saved(self):
        self.apply_bindings()
        self._apply_model_change()

    def _apply_model_change(self):
        if self.transcriber.model_size == self.config["model_size"]:
            return
        if self.state == BUSY:
            # Не подменяем модель под работающим потоком расшифровки: он держит
            # ссылку на старую WhisperModel, и обе висели бы в памяти.
            self.notify("Модель сменится после текущей расшифровки")
            self.root.after(1000, self._apply_model_change)
            return
        self.transcriber = Transcriber(
            self.config["model_size"], self.config["language"])
        gc.collect()  # старая модель — сотни МБ, не ждём ленивой сборки
        threading.Thread(target=self._preload_model, daemon=True).start()


_ERROR_ALREADY_EXISTS = 183


def already_running():
    """Именованный мьютекс: второй экземпляр приложения не запускаем.
    Хэндл не закрываем — он живёт до конца процесса."""
    ctypes.windll.kernel32.CreateMutexW(
        None, False, r"Local\microN_single_instance")
    return ctypes.windll.kernel32.GetLastError() == _ERROR_ALREADY_EXISTS


def main():
    if already_running():
        ctypes.windll.user32.MessageBoxW(
            None, "microN уже запущен — ищите иконку-микрофон в трее.",
            "microN", 0x40)
        return
    App().run()


if __name__ == "__main__":
    main()
