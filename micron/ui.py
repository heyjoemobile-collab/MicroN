"""UI: трей-иконка, плавающий индикатор записи, окно заметки, окно настроек."""
import contextlib
import ctypes
import threading
import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageDraw

BG = "#14161c"        # фон окон
CARD = "#1f2330"      # фон текстовых полей
BORDER = "#2a3040"
FG = "#e8eaf0"
MUTED = "#8a91a3"
ACCENT = "#4f8cff"
BTN = "#262b3a"


def dark_titlebar(win):
    """Тёмный системный заголовок окна (Windows 10+)."""
    try:
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (и старый id)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), 4) == 0:
                break
    except Exception:
        pass


def flat_button(parent, text, command, primary=False):
    """Плоская кнопка в тёмной теме."""
    bg = ACCENT if primary else BTN
    hover = "#699dff" if primary else "#333a4e"
    b = tk.Button(parent, text=text, command=command, bg=bg,
                  fg="#ffffff" if primary else FG,
                  activebackground=hover, activeforeground="#ffffff",
                  relief="flat", bd=0, padx=14, pady=7,
                  font=("Segoe UI", 10), cursor="hand2",
                  disabledforeground="#5d6478")

    def on_enter(_e):
        if b["state"] != "disabled":
            b.configure(bg=hover)

    b.bind("<Enter>", on_enter)
    b.bind("<Leave>", lambda _e: b.configure(bg=bg))
    return b


def make_icon(color):
    """Рисует иконку-микрофон 64x64 заданного цвета для трея."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([24, 6, 40, 36], radius=8, fill=color)
    d.arc([16, 20, 48, 46], start=0, end=180, fill=color, width=4)
    d.line([32, 46, 32, 54], fill=color, width=4)
    d.line([22, 56, 42, 56], fill=color, width=4)
    return img


ICON_IDLE = make_icon("#9e9e9e")
ICON_REC = make_icon("#e53935")
ICON_BUSY = make_icon("#fbc02d")


class Overlay:
    """Плавающее окошко-индикатор: красная точка, таймер, кнопка стоп."""

    def __init__(self, root, config, on_stop):
        self.root = root
        self.config = config
        self.on_stop = on_stop
        self.win = None
        self._seconds = 0
        self._timer_job = None
        self._drag = None

    def show_recording(self):
        self._ensure_window()
        self._seconds = 0
        self._set_text("● 00:00")
        self.dot.configure(fg="#e53935")
        self.btn.configure(text="■ стоп", state="normal")
        self._tick()

    def show_busy(self):
        if self.win is None:
            self._ensure_window()
        self._cancel_timer()
        self.dot.configure(fg="#fbc02d")
        self._set_text("Расшифровка…")
        self.btn.configure(state="disabled")

    def hide(self):
        self._cancel_timer()
        if self.win is not None:
            self.win.destroy()
            self.win = None

    # --- внутреннее ---

    def _ensure_window(self):
        if self.win is not None:
            return
        self.win = tk.Toplevel(self.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=BG)
        frame = tk.Frame(self.win, bg=BG, padx=10, pady=6)
        frame.pack()
        self.dot = tk.Label(frame, text="●", bg=BG, fg="#e53935",
                            font=("Segoe UI", 12, "bold"))
        self.dot.pack(side="left")
        self.label = tk.Label(frame, text="00:00", bg=BG, fg=FG,
                              font=("Consolas", 12, "bold"))
        self.label.pack(side="left", padx=(6, 10))
        self.btn = tk.Label(frame, text="■ стоп", bg="#333333",
                            fg=FG, padx=8, pady=2, cursor="hand2",
                            font=("Segoe UI", 9))
        self.btn.pack(side="left")
        self.btn.bind("<Button-1>", lambda e: self.on_stop())

        for w in (self.win, frame, self.dot, self.label):
            w.bind("<Button-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)

        pos = self.config["overlay_pos"]
        if pos:
            x, y = pos
        else:
            self.win.update_idletasks()
            x = self.win.winfo_screenwidth() - 220
            y = 40
        self.win.geometry(f"+{x}+{y}")

    def _set_text(self, text):
        if text.startswith("● "):
            self.label.configure(text=text[2:])
        else:
            self.label.configure(text=text)

    def _tick(self):
        m, s = divmod(self._seconds, 60)
        self.label.configure(text=f"{m:02d}:{s:02d}")
        self._seconds += 1
        self._timer_job = self.win.after(1000, self._tick)

    def _cancel_timer(self):
        if self._timer_job is not None and self.win is not None:
            self.win.after_cancel(self._timer_job)
        self._timer_job = None

    def _drag_start(self, event):
        self._drag = (event.x_root - self.win.winfo_x(),
                      event.y_root - self.win.winfo_y())

    def _drag_move(self, event):
        if self._drag:
            x = event.x_root - self._drag[0]
            y = event.y_root - self._drag[1]
            self.win.geometry(f"+{x}+{y}")

    def _drag_end(self, event):
        if self._drag and self.win is not None:
            self.config["overlay_pos"] = [self.win.winfo_x(), self.win.winfo_y()]
            with contextlib.suppress(OSError):
                self.config.save()
        self._drag = None


class NoteWindow:
    """Окно заметки: редактируемый текст, копирование, перевод на английский."""

    def __init__(self, root, text, note_path, translate_fn, update_fn, append_fn,
                 translation=None, history_fn=None):
        self.root = root
        self.note_path = note_path
        self.translate_fn = translate_fn
        self.update_fn = update_fn
        self.append_fn = append_fn
        self.translation = None
        self._force_close = False

        win = tk.Toplevel(root)
        self.win = win
        win.title("Заметка — microN")
        win.geometry("700x430")
        win.minsize(460, 300)
        win.attributes("-topmost", True)  # окно результата всегда поверх
        win.configure(bg=BG)
        dark_titlebar(win)

        # Шапка: заголовок + булавка «поверх всех окон».
        header = tk.Frame(win, bg=BG)
        header.pack(side="top", fill="x", padx=16, pady=(12, 4))
        tk.Label(header, text="Заметка", bg=BG, fg=FG,
                 font=("Segoe UI", 13, "bold")).pack(side="left")
        name = ""
        if note_path:
            import os
            name = os.path.splitext(os.path.basename(note_path))[0]
            name = name.replace("_", "  ")
        tk.Label(header, text=name, bg=BG, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left", padx=10)
        self._pinned = True
        self.pin = tk.Label(header, text="📌 поверх окон", bg=BTN, fg=FG,
                            padx=10, pady=3, cursor="hand2",
                            font=("Segoe UI", 9))
        self.pin.pack(side="right")
        self.pin.bind("<Button-1>", lambda _e: self._toggle_pin())
        if history_fn is not None:
            hist = tk.Label(header, text="🕘 история", bg=BTN, fg=FG,
                            padx=10, pady=3, cursor="hand2",
                            font=("Segoe UI", 9))
            hist.pack(side="right", padx=(0, 8))
            hist.bind("<Button-1>", lambda _e: history_fn())

        # Нижние панели пакуем первыми (side=bottom), чтобы кнопки никогда
        # не вытеснялись текстовым полем при нехватке высоты.
        self.status = tk.Label(win, text=note_path or "", bg=BG, fg=MUTED,
                               anchor="w", font=("Segoe UI", 8))
        self.status.pack(side="bottom", fill="x", padx=16, pady=(0, 8))

        btns = tk.Frame(win, bg=BG)
        btns.pack(side="bottom", fill="x", padx=16, pady=8)
        self.copy_ru_btn = flat_button(
            btns, "Копировать русский", self.copy_russian, primary=True)
        self.copy_ru_btn.pack(side="left")
        # В подписи явно указан Google: это единственное место, где текст
        # заметки уходит с компьютера, и пользователь должен видеть это до клика.
        self.tr_btn = flat_button(
            btns, "Перевести (отправит текст в Google)", self.translate)
        self.tr_btn.pack(side="left", padx=8)
        self.copy_en_btn = flat_button(
            btns, "Копировать английский", self.copy_english)
        self.copy_en_btn.configure(state="disabled")
        self.copy_en_btn.pack(side="left")
        flat_button(btns, "Закрыть", self.close).pack(side="right")

        # Две панели: слева русский, справа английский (появляется при переводе).
        panes = tk.Frame(win, bg=BG)
        panes.pack(side="top", fill="both", expand=True, padx=16, pady=(4, 0))
        panes.rowconfigure(0, weight=1)
        panes.columnconfigure(0, weight=1)
        self.panes = panes

        ru_wrap, self.text = self._pane(panes, "РУССКИЙ", FG)
        ru_wrap.grid(row=0, column=0, sticky="nsew")
        self.text.insert("1.0", text)

        self.en_wrap, self.en_text = self._pane(panes, "ENGLISH", "#cfe3cf")

        if translation:
            self.translation = translation
            self._show_en_pane()
            self.en_text.insert("1.0", translation)
            self.copy_en_btn.configure(state="normal")

        win.protocol("WM_DELETE_WINDOW", self.close)

    def _pane(self, parent, title, text_fg):
        """Панель с подписью и текстовым полем в тонкой рамке."""
        wrap = tk.Frame(parent, bg=BG)
        tk.Label(wrap, text=title, bg=BG, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(0, 4))
        border = tk.Frame(wrap, bg=BORDER, padx=1, pady=1)
        border.pack(fill="both", expand=True)
        t = tk.Text(border, wrap="word", bg=CARD, fg=text_fg,
                    insertbackground=FG, font=("Segoe UI", 11),
                    padx=12, pady=10, height=5, bd=0, relief="flat",
                    undo=True, selectbackground="#3a5f8a")
        t.pack(fill="both", expand=True)
        return wrap, t

    def _toggle_pin(self):
        self._pinned = not self._pinned
        self.win.attributes("-topmost", self._pinned)
        if self._pinned:
            self.pin.configure(bg=BTN, fg=FG, text="📌 поверх окон")
        else:
            self.pin.configure(bg=BG, fg=MUTED, text="📌 закрепить")

    def _original_text(self):
        return self.text.get("1.0", "end").strip()

    def _show_en_pane(self):
        self.panes.columnconfigure(1, weight=1)
        self.en_wrap.grid(row=0, column=1, sticky="nsew", padx=(10, 0))

    def copy_russian(self):
        self._to_clipboard(self._original_text())
        self._flash("Русский текст скопирован")

    def copy_english(self):
        en = self.en_text.get("1.0", "end").strip()
        if en:
            self._to_clipboard(en)
            self._flash("Английский текст скопирован")

    def _to_clipboard(self, s):
        self.win.clipboard_clear()
        self.win.clipboard_append(s)

    def translate(self):
        src = self._original_text()
        if not src:
            return
        self.tr_btn.configure(state="disabled")
        self._flash("Перевожу…", sticky=True)

        def worker():
            try:
                result = self.translate_fn(src)
                err = None
            except Exception as e:  # сеть недоступна и т.п.
                result, err = None, str(e)
            self.root.after(0, lambda: self._on_translated(result, err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_translated(self, result, err):
        if not self.win.winfo_exists():
            return
        self.tr_btn.configure(state="normal")
        if err or not result:
            self._flash("Ошибка перевода (нет интернета?): "
                        + (err or ""), sticky=True)
            return
        self.translation = result
        self._show_en_pane()
        self.en_text.delete("1.0", "end")
        self.en_text.insert("1.0", result)
        self.copy_en_btn.configure(state="normal")
        if self.note_path:
            try:
                self.append_fn(self.note_path, result)
            except OSError as e:
                self._flash(f"Перевод готов, но не записан в файл: {e}",
                            sticky=True)
                return
        self._flash("Готово")

    def _flash(self, msg, sticky=False):
        self.status.configure(text=msg)
        if not sticky:
            self.status.after(
                3000, lambda: self.status.winfo_exists()
                and self.status.configure(text=self.note_path or ""))

    def close(self):
        # Сохраняем правки текста в файл заметки при закрытии.
        if self.note_path and not self._force_close:
            content = self._original_text()
            if self.translation:
                en = self.en_text.get("1.0", "end").strip()
                if en:
                    content += "\n\n--- English ---\n" + en
            try:
                self.update_fn(self.note_path, content)
            except OSError as e:
                # Раньше ошибка глоталась и правки исчезали молча. Оставляем
                # окно открытым, чтобы текст можно было скопировать; повторное
                # закрытие закроет окно принудительно.
                self._force_close = True
                self._flash(f"Не удалось сохранить: {e}. Скопируйте текст — "
                            "повторное закрытие потеряет правки.", sticky=True)
                return
        self.win.destroy()


class HistoryWindow:
    """История заметок: таблица с галочками, открытие, удаление, очистка."""

    def __init__(self, root, list_fn, open_fn, delete_fn, notes_dir=""):
        self.list_fn = list_fn
        self.open_fn = open_fn
        self.delete_fn = delete_fn
        self.notes_dir = notes_dir
        self.checked = set()   # пути отмеченных заметок

        win = tk.Toplevel(root)
        self.win = win
        win.title("История заметок — microN")
        win.geometry("680x460")
        win.configure(bg=BG)
        dark_titlebar(win)

        header = tk.Frame(win, bg=BG)
        header.pack(side="top", fill="x", padx=16, pady=(12, 4))
        tk.Label(header, text="История заметок", bg=BG, fg=FG,
                 font=("Segoe UI", 13, "bold")).pack(side="left")

        self.status = tk.Label(win, text="", bg=BG, fg=MUTED,
                               anchor="w", font=("Segoe UI", 8))
        self.status.pack(side="bottom", fill="x", padx=16, pady=(0, 8))

        btns = tk.Frame(win, bg=BG)
        btns.pack(side="bottom", fill="x", padx=16, pady=(4, 6))
        flat_button(btns, "Открыть", self.open_selected,
                    primary=True).pack(side="left")
        flat_button(btns, "Удалить отмеченные",
                    self.delete_checked).pack(side="left", padx=8)
        flat_button(btns, "Очистить всё", self.delete_all).pack(side="left")
        flat_button(btns, "Закрыть",
                    self.win.destroy).pack(side="right")

        style = ttk.Style(win)
        style.theme_use("clam")
        style.configure("Hist.Treeview", background=CARD, fieldbackground=CARD,
                        foreground=FG, rowheight=26, borderwidth=0,
                        font=("Segoe UI", 10))
        style.configure("Hist.Treeview.Heading", background=BTN,
                        foreground=MUTED, borderwidth=0,
                        font=("Segoe UI", 9, "bold"))
        style.map("Hist.Treeview",
                  background=[("selected", "#3a5f8a")],
                  foreground=[("selected", "#ffffff")])

        frame = tk.Frame(win, bg=BORDER, padx=1, pady=1)
        frame.pack(side="top", fill="both", expand=True, padx=16, pady=6)
        self.tree = ttk.Treeview(
            frame, columns=("stamp", "preview"), show="headings",
            style="Hist.Treeview", selectmode="browse")
        self.tree.heading("stamp", text="   Дата и время")
        self.tree.heading("preview", text="Текст")
        self.tree.column("stamp", width=200, stretch=False)
        self.tree.column("preview", width=420)
        sb = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<Double-Button-1>", lambda e: self.open_selected())
        self.tree.bind("<Return>", lambda e: self.open_selected())
        self.tree.bind("<space>", self._on_space)

        self.refresh()

    def refresh(self):
        self.checked.clear()
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self.items = self.list_fn()
        for path, name, preview in self.items:
            stamp = name.replace("_", "  ")
            self.tree.insert("", "end", iid=path,
                             values=(f"☐  {stamp}", preview[:90]))
        self.status.configure(
            text=f"Заметок: {len(self.items)}" if self.items
            else "Заметок пока нет")

    # --- галочки ---

    def _toggle(self, iid):
        stamp = self.tree.set(iid, "stamp")
        if iid in self.checked:
            self.checked.discard(iid)
            self.tree.set(iid, "stamp", "☐" + stamp[1:])
        else:
            self.checked.add(iid)
            self.tree.set(iid, "stamp", "☑" + stamp[1:])
        self.status.configure(text=f"Отмечено: {len(self.checked)}")

    def _on_click(self, event):
        # Клик по началу колонки с датой (зона галочки) переключает отметку.
        iid = self.tree.identify_row(event.y)
        if iid and self.tree.identify_column(event.x) == "#1":
            bbox = self.tree.bbox(iid, "stamp")
            if bbox and event.x - bbox[0] < 28:
                self._toggle(iid)
                return "break"

    def _on_space(self, _event):
        sel = self.tree.selection()
        if sel:
            self._toggle(sel[0])

    # --- действия ---

    def open_selected(self):
        sel = self.tree.selection()
        if sel:
            self.open_fn(sel[0])

    def _confirm(self, text):
        from tkinter import messagebox
        return messagebox.askyesno("microN", text, parent=self.win)

    def delete_checked(self):
        if not self.checked:
            self.status.configure(
                text="Отметьте заметки галочкой (клик по ☐ или пробел)")
            return
        if not self._confirm(
                f"Удалить отмеченные заметки ({len(self.checked)})?\n\n"
                f"Из папки: {self.notes_dir}\n\n"
                "Файлы будут удалены безвозвратно."):
            return
        self._delete(list(self.checked))

    def delete_all(self):
        paths = [p for p, _n, _pr in self.list_fn()]
        if not paths:
            return
        # Показываем папку: notes_dir задаётся в настройках, и удалять «всё»
        # вслепую там, куда пользователь мог его перенастроить, — плохая идея.
        if not self._confirm(
                f"Удалить ВСЕ заметки ({len(paths)})?\n\n"
                f"Из папки: {self.notes_dir}\n\n"
                "Файлы будут удалены безвозвратно."):
            return
        self._delete(paths)

    def _delete(self, paths):
        deleted, failed = self.delete_fn(paths)
        self.refresh()
        msg = f"Удалено: {deleted}"
        if failed:
            msg += f", не удалось удалить: {failed}"
        self.status.configure(text=msg)

    def lift(self):
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()


class SettingsWindow:
    """Настройки: сочетание клавиш, кнопка мыши, размер модели."""

    MOUSE_CHOICES = [
        ("Нет", ""),
        ("X1 («назад»)", "x1"),
        ("X2 («вперёд»)", "x2"),
    ]
    MODELS = ["tiny", "base", "small", "medium"]

    @staticmethod
    def _input_devices():
        """[(подпись, индекс|None)] — системный по умолчанию + входы MME."""
        import sounddevice as sd

        items = [("Системный по умолчанию", None)]
        try:
            for i, dev in enumerate(sd.query_devices()):
                if dev["max_input_channels"] > 0 and dev["hostapi"] == 0:
                    items.append((f"{i}: {dev['name']}", i))
        except Exception:
            pass
        return items

    def __init__(self, root, config, on_apply):
        self.config = config
        self.on_apply = on_apply
        self.root = root

        win = tk.Toplevel(root)
        self.win = win
        win.title("Настройки — microN")
        win.resizable(False, False)
        win.attributes("-topmost", True)
        frame = ttk.Frame(win, padding=14)
        frame.pack()

        ttk.Label(frame, text="Сочетание клавиш:").grid(
            row=0, column=0, sticky="w", pady=4)
        self.hotkey_var = tk.StringVar(value=config["hotkey"])
        ttk.Entry(frame, textvariable=self.hotkey_var, width=18).grid(
            row=0, column=1, padx=6)
        self.capture_btn = ttk.Button(
            frame, text="Захватить…",
            command=self.capture)
        self.capture_btn.grid(row=0, column=2)

        ttk.Label(frame, text="Кнопка мыши:").grid(
            row=1, column=0, sticky="w", pady=4)
        labels = [l for l, _ in self.MOUSE_CHOICES]
        current = next((l for l, v in self.MOUSE_CHOICES
                        if v == config["mouse_button"]), labels[0])
        self.mouse_var = tk.StringVar(value=current)
        ttk.Combobox(frame, textvariable=self.mouse_var, values=labels,
                     state="readonly", width=16).grid(row=1, column=1, padx=6)

        ttk.Label(frame, text="Микрофон:").grid(
            row=2, column=0, sticky="w", pady=4)
        self.devices = self._input_devices()
        dev_labels = [l for l, _ in self.devices]
        cur_dev = next((l for l, v in self.devices
                        if v == config["input_device"]), dev_labels[0])
        self.device_var = tk.StringVar(value=cur_dev)
        ttk.Combobox(frame, textvariable=self.device_var, values=dev_labels,
                     state="readonly", width=34).grid(
            row=2, column=1, columnspan=2, padx=6, sticky="w")

        ttk.Label(frame, text="Модель Whisper:").grid(
            row=3, column=0, sticky="w", pady=4)
        self.model_var = tk.StringVar(value=config["model_size"])
        ttk.Combobox(frame, textvariable=self.model_var, values=self.MODELS,
                     state="readonly", width=16).grid(row=3, column=1, padx=6)
        ttk.Label(frame, text="(смена модели — новая загрузка)",
                  foreground="#888888").grid(row=3, column=2, sticky="w")

        self.paste_var = tk.BooleanVar(value=bool(config["paste_mode"]))
        ttk.Checkbutton(
            frame, text="Режим вставки: без окна заметки, текст сразу "
            "печатается в позицию курсора",
            variable=self.paste_var).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(10, 2))

        ttk.Label(frame, text="Язык вставки:").grid(
            row=5, column=0, sticky="w", pady=4)
        self.paste_lang_var = tk.StringVar(
            value="английский" if config["paste_lang"] == "en" else "русский")
        ttk.Combobox(frame, textvariable=self.paste_lang_var,
                     values=["русский", "английский"], state="readonly",
                     width=16).grid(row=5, column=1, padx=6)
        ttk.Label(frame, text="(английский — каждая заметка уйдёт в Google)",
                  foreground="#a06000").grid(row=5, column=2, sticky="w")

        self.save_wav_var = tk.BooleanVar(
            value=bool(config["save_last_recording"]))
        ttk.Checkbutton(
            frame, text="Сохранять последнюю запись в last_recording.wav "
            "(отладка микрофона)",
            variable=self.save_wav_var).grid(
            row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Label(frame, text="Ваш голос будет записан на диск в открытом виде.",
                  foreground="#a06000").grid(
            row=7, column=0, columnspan=3, sticky="w", padx=(22, 0))

        ttk.Button(frame, text="Сохранить",
                   command=self.save).grid(row=8, column=1, pady=(12, 0))

    def capture(self):
        self.capture_btn.configure(
            text="Нажмите…", state="disabled")

        def worker():
            import keyboard
            try:
                combo = keyboard.read_hotkey(suppress=False)
            except Exception:
                combo = None
            def done():
                if not self.win.winfo_exists():
                    return
                if combo:
                    self.hotkey_var.set(combo)
                self.capture_btn.configure(
                    text="Захватить…",
                    state="normal")
            self.root.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def save(self):
        self.config["hotkey"] = self.hotkey_var.get().strip()
        self.config["mouse_button"] = next(
            (v for l, v in self.MOUSE_CHOICES if l == self.mouse_var.get()), "")
        self.config["model_size"] = self.model_var.get()
        self.config["input_device"] = next(
            (v for l, v in self.devices if l == self.device_var.get()), None)
        self.config["paste_mode"] = self.paste_var.get()
        self.config["paste_lang"] = (
            "en" if self.paste_lang_var.get() == "английский" else "ru")
        self.config["save_last_recording"] = self.save_wav_var.get()
        try:
            self.config.save()
        except OSError as e:
            from tkinter import messagebox
            messagebox.showerror(
                "microN", f"Не удалось сохранить настройки:\n{e}",
                parent=self.win)
            return
        self.on_apply()
        self.win.destroy()
