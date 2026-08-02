"""Запись звука с микрофона: 16 кГц, моно, float32."""
import threading

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000


class Recorder:
    def __init__(self):
        self._stream = None
        self._chunks = []
        self._lock = threading.Lock()

    @property
    def is_recording(self):
        return self._stream is not None

    def start(self, device=None):
        if self._stream is not None:
            return
        self._chunks = []

        def callback(indata, frames, time_info, status):
            with self._lock:
                self._chunks.append(indata.copy())

        stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            callback=callback, device=device,
        )
        # Присваиваем self._stream только после успешного start(): иначе занятый
        # другим приложением микрофон оставлял бы здесь незапущенный поток,
        # и все следующие start() молча выходили бы по проверке выше —
        # индикатор показывал бы запись, а звук не писался бы до перезапуска.
        try:
            stream.start()
        except Exception:
            stream.close()
            raise
        self._stream = stream

    def stop(self):
        """Останавливает запись и возвращает аудио одним массивом float32 (или None)."""
        stream, self._stream = self._stream, None
        if stream is None:
            return None
        try:
            stream.stop()
        finally:
            stream.close()
        with self._lock:
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return None
        return np.concatenate(chunks)[:, 0]
