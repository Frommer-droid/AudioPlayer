"""Последний трек восстанавливается без автозапуска; явный файл играет сразу."""
from PySide6.QtMultimedia import QMediaPlayer

from app.core.settings import SettingsStore
from app.ui.main_window import PlayerWindow
from tests.test_open_files import make_tracks
from tests.test_runtime import wait_until


def test_last_track_restores_without_autoplay(qt_app, tmp_path):
    paths = make_tracks(tmp_path)
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.volume.setValue(0)
    window.add_paths(paths)
    window.show()
    try:
        window.play(0)
        wait_until(lambda: window.player.media.duration() == 4000)
        window.player.media.pause()
        window.player.media.setPosition(1500)
        wait_until(lambda: window.player.media.position() == 1500)
    finally:
        window.close()
    restored = PlayerWindow(store, restore_last=True)
    restored.volume.setValue(0)
    restored.show()
    try:
        assert restored.player.media.source().toLocalFile() == paths[0].as_posix()
        assert restored.player.media.playbackState() == QMediaPlayer.PlaybackState.StoppedState
        assert restored.playlist.paths == [paths[0]]
        assert restored.playlist.current == 0
        assert restored.table.currentRow() == 0
        wait_until(lambda: restored.player.media.position() == 1500)
        assert restored.elapsed.text() == "00:01"
        assert restored.player.media.playbackState() == QMediaPlayer.PlaybackState.StoppedState
    finally:
        restored.close()


def test_explicit_launch_skips_restore_and_plays_selected_file(qt_app, tmp_path):
    paths = make_tracks(tmp_path)
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.volume.setValue(0)
    window.add_paths(paths)
    window.show()
    try:
        window.play(0)
        wait_until(lambda: window.player.media.duration() == 4000)
    finally:
        window.close()
    launched = PlayerWindow(store, restore_last=False)
    launched.volume.setValue(0)
    launched.show()
    try:
        assert launched.player.media.source().isEmpty()
        assert launched.playlist.paths == []
        launched.open_paths([paths[1]])
        wait_until(lambda: launched.player.media.duration() == 4000)
        assert launched.player.media.source().toLocalFile() == paths[1].as_posix()
        assert launched.player.media.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        assert launched.playlist.paths == [paths[1]]
    finally:
        launched.close()


def test_last_track_restores_into_its_playlist(qt_app, tmp_path):
    paths = make_tracks(tmp_path)
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.volume.setValue(0)
    window.show()
    try:
        window._add_playlist()
        window.add_paths([paths[1]])
        window.play(0)
        wait_until(lambda: window.player.media.duration() == 4000)
    finally:
        window.close()
    restored = PlayerWindow(store, restore_last=True)
    try:
        assert restored.library.tabs.currentIndex() == 1
        assert restored.playlist.paths == [paths[1]]
        assert restored.playlist.current == 0
        assert restored.player.media.playbackState() == QMediaPlayer.PlaybackState.StoppedState
    finally:
        restored.close()


def test_missing_last_track_is_ignored(qt_app, tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    store.save({"last_track": str(tmp_path / "gone.wav"), "last_position": 1000})
    window = PlayerWindow(store, restore_last=True)
    try:
        assert window.player.media.source().isEmpty()
        assert window.playlist.paths == []
    finally:
        window.close()
