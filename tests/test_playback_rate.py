"""Скорость воспроизведения 1×–2×: кнопка, движок и сохранение."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.core.settings import SettingsStore
from app.services.player import PLAYBACK_RATES
from app.ui.main_window import PlayerWindow
from tests.test_lyrics_tabs import tagged_wav


def test_rate_button_cycles_engine_and_restores(qt_app, tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.show()
    try:
        assert window.rate_button.text() == "1×"
        assert window.player.media.playbackRate() == 1.0
        for rate, text in zip(PLAYBACK_RATES[1:], ("1.25×", "1.5×", "1.75×", "2×")):
            QTest.mouseClick(window.rate_button, Qt.MouseButton.LeftButton)
            assert window.rate_button.text() == text
            assert window.player.media.playbackRate() == rate
        QTest.mouseClick(window.rate_button, Qt.MouseButton.LeftButton)
        assert window.rate_button.text() == "1×"
        assert window.player.media.playbackRate() == 1.0
        for _ in range(3):
            QTest.mouseClick(window.rate_button, Qt.MouseButton.LeftButton)
        assert window.player.media.playbackRate() == 1.75
    finally:
        window.close()
    restored = PlayerWindow(store)
    try:
        assert restored.rate_button.text() == "1.75×"
        assert restored.player.media.playbackRate() == 1.75
    finally:
        restored.close()


def test_unknown_saved_rate_falls_back_to_normal(qt_app, tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.save({"playback_rate": 9})
    window = PlayerWindow(store)
    try:
        assert window._playback_rate == 1.0
        assert window.rate_button.text() == "1×"
        assert window.player.media.playbackRate() == 1.0
    finally:
        window.close()


def test_right_click_resets_rate_to_normal(qt_app, tmp_path):
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.show()
    try:
        window._set_playback_rate(1.75)
        assert window.rate_button.text() == "1.75×"
        QTest.mouseClick(window.rate_button, Qt.MouseButton.RightButton)
        assert window._playback_rate == 1.0
        assert window.rate_button.text() == "1×"
        assert window.player.media.playbackRate() == 1.0
        QTest.mouseClick(window.rate_button, Qt.MouseButton.RightButton)
        assert window._playback_rate == 1.0
    finally:
        window.close()


def test_remaining_time_accounts_for_playback_rate(qt_app, tmp_path):
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.show()
    try:
        window._duration(120_000)
        window._position(30_000)
        assert window.total.text() == "01:30"
        window._set_playback_rate(2.0)
        assert window.total.text() == "00:45"
        window._set_playback_rate(1.5)
        assert window.total.text() == "01:00"
        window._set_playback_rate(1.75)
        assert window.total.text() == "00:51"
        window._set_playback_rate(1.0)
        assert window.total.text() == "01:30"
        QTest.mouseClick(window.total, Qt.MouseButton.RightButton)
        assert window.total.text() == "02:00"
        window._set_playback_rate(2.0)
        assert window.total.text() == "02:00"
        QTest.mouseClick(window.total, Qt.MouseButton.RightButton)
        assert window.total.text() == "00:45"
    finally:
        window.close()


def test_rate_is_kept_when_starting_a_track(qt_app, tmp_path, monkeypatch):
    path = tagged_wav(tmp_path / "rate.wav")
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.add_paths([path])
    monkeypatch.setattr(window.player, "open", lambda _path: None)
    monkeypatch.setattr(window.wave_service, "open", lambda _path: None)
    try:
        window._set_playback_rate(1.5)
        window.play(0)
        assert window.player.media.playbackRate() == 1.5
    finally:
        window.close()
