"""Замок вкладок плейлиста: защита от закрытия и сохранение между запусками."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QTabBar

from app.core.settings import SettingsStore
from app.ui.main_window import PlayerWindow
from tests.test_lyrics_tabs import tagged_wav


def tab_lock(window, index):
    return window.library.tabs.tabButton(index, QTabBar.ButtonPosition.RightSide)


def test_double_click_shows_lock_and_protects_playlist(qt_app, tmp_path):
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.show()
    window._show_playlist()
    try:
        window._add_playlist()
        tabs = window.library.tabs
        assert tabs.count() == 2
        assert tab_lock(window, 0) is None
        assert tab_lock(window, 1) is None
        QTest.mouseDClick(tabs, Qt.MouseButton.LeftButton, pos=tabs.tabRect(1).center())
        button = tab_lock(window, 1)
        assert window.collection.playlists[1].locked
        assert button is not None and button.isVisible()
        assert button.icon.isChecked() and button.icon.symbol == "lock"
        assert button.width() == 28
        assert button.icon.width() == 16
        assert button.width() - button.icon.geometry().right() - 1 == 12
        assert tabs.tabRect(1).contains(button.geometry().center())
        QTest.mouseClick(tabs, Qt.MouseButton.RightButton, pos=tabs.tabRect(1).center())
        assert tabs.count() == 2
        QTest.mouseDClick(tabs, Qt.MouseButton.LeftButton, pos=tabs.tabRect(1).center())
        assert not window.collection.playlists[1].locked
        assert tab_lock(window, 1) is None
        QTest.mouseClick(tabs, Qt.MouseButton.RightButton, pos=tabs.tabRect(1).center())
        assert tabs.count() == 1
        assert tab_lock(window, 0) is None
    finally:
        window.close()


def test_double_click_on_lock_area_toggles_evenly_spaced_lock(qt_app, tmp_path):
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.show()
    window._show_playlist()
    try:
        window._add_playlist()
        window._toggle_playlist_lock(1)
        tabs = window.library.tabs
        button = tab_lock(window, 1)
        assert button.width() == 28 and button.icon.width() == 16
        QTest.mouseDClick(tabs, Qt.MouseButton.LeftButton,
                          pos=button.icon.mapTo(tabs, button.icon.rect().center()))
        assert not window.collection.playlists[1].locked
        assert tab_lock(window, 1) is None
    finally:
        window.close()


def test_double_click_toggles_persisted_lock(qt_app, tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.show()
    window._show_playlist()
    try:
        window._add_playlist()
        tabs = window.library.tabs
        QTest.mouseDClick(tabs, Qt.MouseButton.LeftButton, pos=tabs.tabRect(1).center())
        assert window.collection.playlists[1].locked
        assert tab_lock(window, 1) is not None
        assert tab_lock(window, 1).icon.isChecked()
        assert tab_lock(window, 1).icon.symbol == "lock"
    finally:
        window.close()
    restored = PlayerWindow(store)
    try:
        assert restored.collection.playlists[1].locked
        assert tab_lock(restored, 1).icon.isChecked()
        assert tab_lock(restored, 1).icon.symbol == "lock"
        restored.show()
        restored._show_playlist()
        tabs = restored.library.tabs
        QTest.mouseClick(tabs, Qt.MouseButton.RightButton, pos=tabs.tabRect(1).center())
        assert tabs.count() == 2
        QTest.mouseDClick(tabs, Qt.MouseButton.LeftButton, pos=tabs.tabRect(1).center())
        assert not restored.collection.playlists[1].locked
        assert tab_lock(restored, 1) is None
        QTest.mouseClick(tabs, Qt.MouseButton.RightButton, pos=tabs.tabRect(1).center())
        assert tabs.count() == 1
    finally:
        restored.close()


def test_lock_survives_reopening_and_new_tabs_are_unlocked(qt_app, tmp_path):
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.show()
    try:
        window._add_playlist()
        window._toggle_playlist_lock(1)
        window._add_playlist()
        assert [playlist.locked for playlist in window.collection.playlists] == [False, True, False]
        assert tab_lock(window, 2) is None
        window._close_playlist(0)
        assert [playlist.locked for playlist in window.collection.playlists] == [True, False]
        assert tab_lock(window, 0) is not None
        assert tab_lock(window, 1) is None
    finally:
        window.close()
    restored = PlayerWindow(store)
    try:
        assert [playlist.locked for playlist in restored.collection.playlists] == [True, False]
        assert tab_lock(restored, 0) is not None
        assert tab_lock(restored, 1) is None
    finally:
        restored.close()


def test_locked_playlist_keeps_tracks_across_restarts(qt_app, tmp_path):
    paths = [tagged_wav(tmp_path / f"locked{i}.wav") for i in range(2)]
    session = tagged_wav(tmp_path / "session.wav")
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.show()
    try:
        window.add_paths([session])
        window._add_playlist()
        window.add_paths(paths)
        window._toggle_playlist_lock(1)
        window._add_playlist()
    finally:
        window.close()
    restored = PlayerWindow(store)
    try:
        assert [playlist.paths for playlist in restored.collection.playlists] == [[], paths, []]
        assert [playlist.locked for playlist in restored.collection.playlists] == [False, True, False]
        restored.library.tabs.setCurrentIndex(1)
        assert restored.table.rowCount() == 2
        assert [restored.table.item(row, 1).text() for row in range(2)] == [
            path.stem for path in paths]
    finally:
        restored.close()


def test_explorer_open_starts_new_unlocked_playlist_when_active_is_locked(qt_app, tmp_path):
    locked_track = tagged_wav(tmp_path / "locked.wav")
    opened = [tagged_wav(tmp_path / f"opened{i}.wav") for i in range(2)]
    extra = tagged_wav(tmp_path / "extra.wav")
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.volume.setValue(0)
    window.show()
    try:
        window.add_paths([locked_track])
        window._toggle_playlist_lock(0)
        window._add_playlist()
        window.library.tabs.setCurrentIndex(0)
        assert window.playlist.locked
        window.open_paths([str(path) for path in opened])
        assert [playlist.paths for playlist in window.collection.playlists] == [
            [locked_track], [], opened]
        assert [playlist.locked for playlist in window.collection.playlists] == [
            True, False, False]
        assert window.playlist is window.collection.playlists[2]
        assert window.library.tabs.currentIndex() == 2
        assert window.playlist.paths[window.playlist.current] == opened[0]
        # Следующее открытие из Проводника использует уже созданную вкладку.
        window.open_paths([str(extra)])
        assert len(window.collection.playlists) == 3
        assert window.playlist.paths == opened + [extra]
        assert window._playing_playlist is window.playlist
    finally:
        window.close()


def test_explorer_open_of_track_already_in_locked_playlist_keeps_tabs(qt_app, tmp_path):
    track = tagged_wav(tmp_path / "locked.wav")
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.volume.setValue(0)
    try:
        window.add_paths([track])
        window._toggle_playlist_lock(0)
        window.open_paths([str(track)])
        assert len(window.collection.playlists) == 1
        assert window.playlist.locked
        assert window.playlist.paths == [track]
        assert window.playlist.current == 0
    finally:
        window.close()


def test_locked_playlist_restores_only_existing_files_and_unlock_releases_them(qt_app, tmp_path):
    keep = tagged_wav(tmp_path / "keep.wav")
    gone = tagged_wav(tmp_path / "gone.wav")
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    try:
        window.add_paths([keep, gone])
        window._toggle_playlist_lock(0)
    finally:
        window.close()
    gone.unlink()
    restored = PlayerWindow(store)
    try:
        assert restored.collection.playlists[0].paths == [keep]
        assert restored.collection.playlists[0].locked
        restored._toggle_playlist_lock(0)
    finally:
        restored.close()
    unlocked = PlayerWindow(store)
    try:
        assert unlocked.collection.playlists[0].paths == []
        assert not unlocked.collection.playlists[0].locked
    finally:
        unlocked.close()
