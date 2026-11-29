"""Быстрый независимый анализ аудио в рабочем потоке и чтение из кеша."""
from collections import deque
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Event

import av
import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from app.services.waveform_cache import WaveformCache

MAX_PEAKS = 1800


def calculate_peaks(path, cancelled):
    """Читаем с максимальной скоростью; храним только пики за блок и хвост.

    Целевое число блоков известно заранее, поэтому длинные треки не создают
    промежуточный список из десятков тысяч пиков. Битые пакеты пропускаются:
    один повреждённый кадр не должен лишать волну всего трека.
    """
    peaks = []
    tail = np.empty(0, dtype=np.float32)
    decoded = 0
    failure = None
    if cancelled.is_set():
        return None
    with av.open(str(path)) as container:
        stream = container.streams.audio[0]
        duration = (container.duration or 0) / 1_000_000
        expected = (min(MAX_PEAKS, max(1, round(duration / 0.05)))
                    if duration > 0 else MAX_PEAKS)
        bin_samples = None
        for packet in container.demux(stream):
            if cancelled.is_set():
                return None
            # Склеенные MP3 могут содержать ID3-теги в середине файла:
            # демуксер отдаёт их как аудиопакеты, декодер падает на них.
            if packet.size >= 3 and memoryview(packet)[:3] == b"ID3":
                continue
            try:
                frames = packet.decode()
            except av.FFmpegError as error:
                failure = error
                break
            decoded += len(frames)
            for frame in frames:
                if cancelled.is_set():
                    return None
                if bin_samples is None:
                    rate = frame.sample_rate or stream.codec_context.sample_rate or 1
                    bin_samples = (max(1, round(duration * rate / expected))
                                   if duration > 0 else max(1, rate // 20))
                samples = np.abs(frame.to_ndarray().astype(np.float32, copy=False))
                np.nan_to_num(samples, copy=False, nan=0, posinf=0, neginf=0)
                # Packed WAV и planar MP3: максимум каналов сохраняет также
                # противофазный стереосигнал, исчезающий при усреднении.
                if frame.format.is_planar:
                    samples = samples.max(axis=0)
                else:
                    samples = samples.reshape(-1, len(frame.layout.channels)).max(axis=1)
                if tail.size:
                    samples = np.concatenate((tail, samples))
                complete = samples.size // bin_samples * bin_samples
                if complete:
                    peaks.extend(samples[:complete].reshape(-1, bin_samples).max(axis=1).tolist())
                tail = samples[complete:].copy()
    if not decoded and failure is not None:
        raise failure
    if tail.size:
        peaks.append(float(tail.max()))
    count = min(MAX_PEAKS, len(peaks))
    if not count:
        return []
    values = np.asarray(peaks, dtype=np.float32)
    if len(peaks) > count:
        reduced = np.maximum.reduceat(values, np.arange(count) * len(peaks) // count)
    else:
        reduced = values
    return (reduced / (float(reduced.max()) or 1)).tolist()


class _Analysis(QRunnable):
    def __init__(self, path, token, cancelled, results):
        super().__init__()
        self.path, self.token = path, token
        self.cancelled, self.results = cancelled, results

    def run(self):
        try:
            peaks = calculate_peaks(self.path, self.cancelled)
            if peaks is not None and not self.cancelled.is_set():
                self.results.put((self.token, peaks, ""))
        except (av.FFmpegError, OSError, ValueError, IndexError) as error:
            if not self.cancelled.is_set():
                self.results.put((self.token, [], str(error)))


class WaveformService(QObject):
    ready = Signal(list)
    failed = Signal(str)
    POLL_INTERVAL = 30
    PREFETCH_LIMIT = 200

    def __init__(self, parent=None, cache=None):
        super().__init__(parent)
        self.cache = cache if cache is not None else WaveformCache()
        self._results = SimpleQueue()
        self._poll = QTimer(self)
        self._poll.setInterval(self.POLL_INTERVAL)
        self._poll.timeout.connect(self._drain)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(1)
        self._cancelled = Event()
        self._token = 0
        self._worker = None
        self._key = None
        self._path = None
        self._result = None
        self._active = False
        self._active_key = None
        self._active_path = None
        self._active_kind = None
        self._prefetch = deque()
        self._queued_keys = set()

    def cancel(self):
        self._cancel_active(requeue=False)
        self._prefetch.clear()
        self._queued_keys.clear()

    def prefetch(self, paths):
        room = self.PREFETCH_LIMIT - len(self._prefetch)
        if self._active_kind == "prefetch":
            room -= 1
        for value in paths:
            if room <= 0:
                break
            key = self.cache.key(value)
            if key is None or key == self._key or key in self._queued_keys:
                continue
            if self._active and key == self._active_key:
                continue
            if self.cache.has(key):
                continue
            self._prefetch.append((Path(value), key))
            self._queued_keys.add(key)
            room -= 1
        self._pump()

    def open(self, path):
        key = self.cache.key(path)
        if self._active and key == self._active_key:
            if self._active_kind == "prefetch":
                self._active_kind = "urgent"
                self._queued_keys.discard(key)
                self._key, self._path = key, Path(path)
                self._result = None
            return
        if key is not None and key == self._key:
            if self._active and self._active_kind == "urgent":
                return
            if self._result is not None:
                self.ready.emit(list(self._result))
                return
        cached = self.cache.load(key)
        if cached is not None:
            if self._active and self._active_kind == "urgent":
                self._cancel_active(requeue=False)
            self._key, self._path = key, Path(path)
            self._result = cached
            self.ready.emit(list(cached))
            self._pump()
            return
        self._cancel_active(requeue=True)
        self._key, self._path = key, Path(path)
        self._result = None
        self._start(path, key, "urgent")

    def _cancel_active(self, requeue):
        kind, key, path = self._active_kind, self._active_key, self._active_path
        self._cancelled.set()
        self._token += 1
        self._active = False
        self._active_kind = None
        self._active_key = None
        self._active_path = None
        self._poll.stop()
        self._pool.clear()
        if requeue and kind == "prefetch" and key is not None:
            if key not in self._queued_keys and not self.cache.has(key):
                self._prefetch.appendleft((path, key))
                self._queued_keys.add(key)

    def _start(self, path, key, kind):
        self._token += 1
        self._active = True
        self._active_kind = kind
        self._active_key = key
        self._active_path = Path(path)
        self._cancelled = Event()
        self._worker = _Analysis(self._active_path, self._token, self._cancelled, self._results)
        self._pool.start(self._worker)
        self._poll.start()

    def _pump(self):
        if self._active:
            return
        while self._prefetch:
            path, key = self._prefetch.popleft()
            self._queued_keys.discard(key)
            if self.cache.has(key) or key == self._key:
                continue
            self._start(path, key, "prefetch")
            return

    @Slot()
    def _drain(self):
        while True:
            try:
                token, peaks, error = self._results.get(block=False)
            except Empty:
                return
            if token == self._token and self._active:
                self._complete(token, peaks, error)
                return

    @Slot(int, list, str)
    def _complete(self, token, peaks, error):
        if token != self._token or not self._active:
            return
        kind, key = self._active_kind, self._active_key
        self._active = False
        self._active_kind = None
        self._active_key = None
        self._active_path = None
        self._poll.stop()
        if kind == "prefetch":
            self._queued_keys.discard(key)
            if not error and peaks is not None:
                self.cache.save(key, peaks)
            self._pump()
            return
        if error:
            if key == self._key:
                self.failed.emit(error)
            self._pump()
            return
        self.cache.save(key, peaks)
        if key == self._key:
            self._result = peaks
            self.ready.emit(list(peaks))
        self._pump()
