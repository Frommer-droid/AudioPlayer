"""Сохранение реальной волны и повторное открытие без декодирования."""
import os
import subprocess
import time
import wave
from pathlib import Path
from threading import Event

import numpy as np
import pytest
from PySide6.QtTest import QTest

from app.services.waveform import WaveformService, calculate_peaks
from app.services.waveform_cache import WaveformCache
from tests.test_runtime import wait_until


def test_cache_invalidation_and_corruption(tmp_path):
    audio = tmp_path / "source.wav"
    audio.write_bytes(b"original")
    cache = WaveformCache(tmp_path / "cache")
    key = cache.key(audio)
    cache.save(key, [0, 0.5, 1])
    assert cache.has(key)
    assert cache.load(key) == [0, 0.5, 1]
    stat = audio.stat()
    os.utime(audio, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000000))
    assert cache.key(audio) != key
    audio.write_bytes(b"changed size")
    assert cache.load(cache.key(audio)) is None
    entry = cache.directory / f"{key}.json"
    for content in ('broken', '{"version":3,"peaks":[NaN]}', '[]',
                    '{"version":3,"peaks":[true]}'):
        entry.write_text(content)
        assert cache.load(key) is None
        assert cache.has(key)
        assert entry.exists()


def test_real_decode_cache_and_inflight_reuse(qt_app, tmp_path):
    audio = tmp_path / "tone.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x10" * 16000)
    cache = WaveformCache(tmp_path / "cache")
    service = WaveformService(cache=cache)
    results = []
    service.ready.connect(results.append)
    service.open(audio)
    key = service._key
    service.open(audio)
    assert service._active and service._key == key
    for _ in range(400):
        if results:
            break
        QTest.qWait(20)
        time.sleep(0.001)
    assert results and max(results[0]) == 1
    assert cache.load(key) == results[0]
    service.open(audio)
    assert len(results) == 2  # Синхронный результат из памяти.
    service.cancel()
    restored = WaveformService(cache=cache)
    warm = []
    restored.ready.connect(warm.append)
    restored.open(audio)
    assert warm == [results[0]]  # Уже доступна до прохода event loop.
    assert not restored._active
    restored.cancel()
    assert not restored._active


def test_prefetch_caches_without_ready_signal(qt_app, tmp_path):
    audio = tmp_path / "tone.wav"
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(b"\x00\x10" * 16000)
    cache = WaveformCache(tmp_path / "cache")
    service = WaveformService(cache=cache)
    ready, failed = [], []
    service.ready.connect(ready.append)
    service.failed.connect(failed.append)
    service.prefetch([audio])
    key = cache.key(audio)
    wait_until(lambda: cache.has(key), timeout=5000)
    assert not ready and not failed
    assert cache.load(key)
    service.prefetch([audio])
    assert not service._prefetch and not service._active
    service.cancel()


def test_urgent_open_preempts_prefetch(qt_app, tmp_path, monkeypatch):
    first = tmp_path / "first.wav"
    second = tmp_path / "second.wav"
    for path in (first, second):
        with wave.open(str(path), "wb") as stream:
            stream.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            stream.writeframes(b"\x00\x10" * 16000)
    cache = WaveformCache(tmp_path / "cache")
    service = WaveformService(cache=cache)
    ready = []
    service.ready.connect(ready.append)
    gate, started = Event(), Event()
    original = calculate_peaks

    def slow(path, cancelled):
        if Path(path).name == "first.wav":
            started.set()
            gate.wait(5)
        return original(path, cancelled)

    monkeypatch.setattr("app.services.waveform.calculate_peaks", slow)
    service.prefetch([first, second])
    wait_until(started.is_set, timeout=5000)
    service.open(second)
    gate.set()
    wait_until(lambda: cache.has(cache.key(second)), timeout=5000)
    assert ready and max(ready[-1]) == 1
    service.cancel()


def test_unwritable_cache_is_optional(tmp_path):
    directory = tmp_path / "file-instead-of-directory"
    directory.write_text("keep")
    cache = WaveformCache(directory)
    cache.save("example", [1])
    assert cache.load("example") is None
    assert directory.read_text() == "keep"


def test_stereo_phase_and_time_alignment(tmp_path):
    audio = tmp_path / "stereo.wav"
    mono = np.tile(np.array([12000, -12000], dtype=np.int16), 8000)
    mono[:8000] = 0
    stereo = np.column_stack((mono, -mono)).astype("<i2")
    with wave.open(str(audio), "wb") as stream:
        stream.setparams((2, 2, 16000, 0, "NONE", "not compressed"))
        stream.writeframes(stereo.tobytes())
    peaks = calculate_peaks(audio, Event())
    assert peaks == [0] * 10 + [1] * 10


def test_damaged_mp3_packets_keep_the_rest_of_the_waveform(tmp_path):
    ffmpeg = Path(r"C:\ffmpeg\bin\ffmpeg.exe")
    if not ffmpeg.is_file():
        pytest.skip("Нужен FFmpeg для генерации временного fixture")
    audio = tmp_path / "source.mp3"
    subprocess.run([str(ffmpeg), "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=3:sample_rate=24000",
                    "-c:a", "libmp3lame", "-b:a", "64k", "-y", str(audio)],
                   check=True, timeout=30)
    data = bytearray(audio.read_bytes())
    middle = len(data) * 3 // 4
    data[middle:middle + 60] = b"\xff" * 60
    damaged = tmp_path / "damaged.mp3"
    damaged.write_bytes(data)
    peaks = calculate_peaks(damaged, Event())
    assert len(peaks) > 20 and max(peaks) == pytest.approx(1)


def test_embedded_id3_tag_does_not_truncate_the_waveform(tmp_path):
    ffmpeg = Path(r"C:\ffmpeg\bin\ffmpeg.exe")
    if not ffmpeg.is_file():
        pytest.skip("Нужен FFmpeg для генерации временного fixture")
    audio = tmp_path / "source.mp3"
    subprocess.run([str(ffmpeg), "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=3:sample_rate=24000",
                    "-c:a", "libmp3lame", "-b:a", "64k", "-y", str(audio)],
                   check=True, timeout=30)
    data = audio.read_bytes()
    frames = [index for index in range(len(data) - 1)
              if data[index] == 0xFF and data[index + 1] == 0xF3]
    assert frames
    tag = b"ID3\x04\x00\x00\x00\x00\x00\x23TSSE" + b"\x00" * 403
    middle = frames[len(frames) // 2]
    tagged = tmp_path / "tagged.mp3"
    tagged.write_bytes(data[:middle] + tag + data[middle:])
    peaks = calculate_peaks(tagged, Event())
    assert len(peaks) >= 55 and max(peaks) == pytest.approx(1)


def test_cancel_discards_queued_result(qt_app, tmp_path):
    service = WaveformService(cache=WaveformCache(tmp_path / "cache"))
    results, errors = [], []
    service.ready.connect(results.append)
    service.failed.connect(errors.append)
    audio = tmp_path / "broken.mp3"
    audio.write_bytes(b"broken")
    service.open(audio)
    token = service._token
    service.cancel()
    service._complete(token, [1], "")
    service._complete(token, [], "old failure")
    assert not results and not errors
    assert service.cache.load(service._key) is None
