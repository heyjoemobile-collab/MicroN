"""Глобальные биндинги: сочетание клавиш (keyboard) и боковые кнопки мыши (mouse).

Хуки ловят ровно одну комбинацию клавиш и одну кнопку мыши. Нажатия никуда
не пишутся и не передаются — это не кейлоггер, и проверить это можно прямо здесь.
"""
import contextlib

import keyboard
import mouse


class Bindings:
    def __init__(self, callback):
        self._callback = callback
        self._hotkey_handle = None
        self._mouse_hooked = False
        self._mouse_button = ""

    def apply(self, hotkey, mouse_button):
        """Перерегистрирует биндинги под новые настройки."""
        if self._hotkey_handle is not None:
            with contextlib.suppress(KeyError, ValueError):
                keyboard.remove_hotkey(self._hotkey_handle)
            self._hotkey_handle = None
        if hotkey:
            self._hotkey_handle = keyboard.add_hotkey(
                hotkey, self._callback, suppress=False
            )

        self._mouse_button = mouse_button or ""
        if self._mouse_button and not self._mouse_hooked:
            mouse.hook(self._on_mouse_event)
            self._mouse_hooked = True
        elif not self._mouse_button and self._mouse_hooked:
            mouse.unhook(self._on_mouse_event)
            self._mouse_hooked = False

    def _on_mouse_event(self, event):
        if (
            isinstance(event, mouse.ButtonEvent)
            and event.event_type == mouse.DOWN
            and event.button == self._mouse_button
        ):
            self._callback()
