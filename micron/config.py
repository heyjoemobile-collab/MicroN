"""Загрузка и сохранение настроек приложения (config.json рядом с проектом)."""
import contextlib
import json
import os
import threading

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

# Заметки по умолчанию храним в профиле пользователя, а не внутри папки
# проекта: иначе после git clone личные расшифровки копились бы прямо в
# рабочей копии репозитория, и одна неосторожная команда отправила бы их в push.
DEFAULT_NOTES_DIR = os.path.join(
    os.environ.get("APPDATA") or APP_DIR, "microN", "notes")

DEFAULTS = {
    "hotkey": "ctrl+alt+r",       # глобальное сочетание клавиш ("" — отключено)
    "mouse_button": "x2",          # "", "x1" или "x2"
    "model_size": "small",         # tiny / base / small / medium
    "language": "ru",
    "notes_dir": DEFAULT_NOTES_DIR,
    "input_device": None,          # индекс устройства записи (None — системный)
    "overlay_pos": None,           # [x, y] плавающего индикатора
    "paste_mode": False,           # вставлять текст в позицию курсора без окна
    "paste_lang": "ru",            # какой язык вставлять: "ru" или "en"
    "save_last_recording": False,  # дампить запись в last_recording.wav (отладка)
}

_lock = threading.Lock()


class Config:
    def __init__(self):
        self.data = dict(DEFAULTS)
        self.load_error = None   # текст для уведомления, если конфиг не прочёлся
        self.load()

    def load(self):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                stored = json.load(f)
        except FileNotFoundError:
            return
        except OSError as e:
            self.load_error = f"Настройки не прочитаны ({e}) — взял значения " \
                              "по умолчанию."
            return
        except ValueError:
            stored = None
        # Битый config.json молча откатывал ВСЕ настройки к дефолтам, включая
        # notes_dir — новые заметки уходили в другую папку, а старые «пропадали»
        # из истории. Отодвигаем файл и говорим об этом вслух.
        if not isinstance(stored, dict):
            bad = CONFIG_PATH + ".bad"
            try:
                os.replace(CONFIG_PATH, bad)
                self.load_error = ("Файл настроек повреждён — сохранил его как "
                                   "config.json.bad, взял значения по умолчанию.")
            except OSError:
                self.load_error = ("Файл настроек повреждён — взял значения "
                                   "по умолчанию.")
            return
        self.data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        # Относительный notes_dir (например, из config.example.json) считаем
        # от папки приложения, а не от текущего каталога: ярлык и автозагрузка
        # запускают процесс с непредсказуемым cwd.
        notes_dir = self.data["notes_dir"]
        if not isinstance(notes_dir, str) or not notes_dir.strip():
            self.data["notes_dir"] = DEFAULTS["notes_dir"]
        elif not os.path.isabs(notes_dir):
            self.data["notes_dir"] = os.path.join(APP_DIR, notes_dir)

    def save(self):
        with _lock:
            tmp = CONFIG_PATH + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, CONFIG_PATH)
            except OSError:
                # Приложение завершается жёстко (os._exit), так что оборванный
                # .tmp мог бы залежаться — подчищаем за собой.
                with contextlib.suppress(OSError):
                    os.remove(tmp)
                raise

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value
