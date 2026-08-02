"""Офлайн-распознавание речи через faster-whisper. Модель грузится лениво в фоне."""
import threading


class Transcriber:
    def __init__(self, model_size="small", language="ru"):
        self.model_size = model_size
        self.language = language
        self._model = None
        self._lock = threading.Lock()

    @property
    def is_loaded(self):
        return self._model is not None

    def load(self):
        """Загружает модель (скачивает при первом запуске). Блокирующий вызов."""
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self.model_size, device="cpu", compute_type="int8"
                )
        return self._model

    def transcribe(self, audio):
        """audio — numpy float32 16 кГц моно. Возвращает распознанный текст."""
        model = self.load()
        # Тихие записи (линейный вход и т.п.) нормализуем, иначе VAD режет речь.
        peak = float(abs(audio).max()) if len(audio) else 0.0
        if 0.001 < peak < 0.3:
            audio = audio * (0.9 / peak)
        segments, _info = model.transcribe(
            audio,
            language=self.language,
            vad_filter=True,
            beam_size=5,
        )
        return " ".join(seg.text.strip() for seg in segments).strip()
