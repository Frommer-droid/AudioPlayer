"""Переименование выделенного плейлиста из шапки панели."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from app.core.settings import SettingsStore
from app.ui.main_window import PlayerWindow


def test_rename_button_uses_selected_tab_and_persists(qt_app, tmp_path, monkeypatch):
    store = SettingsStore(tmp_path / "settings.json")
    window = PlayerWindow(store)
    window.show()
    window._show_playlist()
    try:
        window._add_playlist()
        tabs = window.library.tabs
        button = window.library.rename_playlist_button
        assert (window.library.add_playlist_button.x() < button.x()
                < window.library.close_button.x())
        calls = []

        def get_text(parent, title, label, **kwargs):
            calls.append((parent, title, label, kwargs["text"]))
            return "  Любимое  ", True

        monkeypatch.setattr("app.ui.main_window.QInputDialog.getText", get_text)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        assert calls == [
            (window.library, "Переименовать плейлист", "Новое название:", "Плейлист 2")]
        assert window.collection.playlists[1].name == "Любимое"
        assert tabs.tabText(1) == "Любимое"
        assert tabs.currentIndex() == 1
    finally:
        window.close()
    restored = PlayerWindow(store)
    try:
        assert [playlist.name for playlist in restored.collection.playlists] == [
            "Плейлист", "Любимое"]
        assert restored.library.tabs.tabText(1) == "Любимое"
        assert restored.library.tabs.currentIndex() == 1
    finally:
        restored.close()


def test_rename_cancel_blank_and_same_name_keep_original(qt_app, tmp_path, monkeypatch):
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.show()
    window._show_playlist()
    try:
        window._add_playlist()
        original = window.collection.playlists[1].name
        for answer in (("Новое", False), ("   ", True), ("", True), (original, True)):
            monkeypatch.setattr(
                "app.ui.main_window.QInputDialog.getText",
                lambda *args, _answer=answer, **kwargs: _answer)
            window._rename_playlist(1)
            assert window.collection.playlists[1].name == original
            assert window.library.tabs.tabText(1) == original
    finally:
        window.close()


def test_rename_inactive_tab_keeps_selection(qt_app, tmp_path, monkeypatch):
    window = PlayerWindow(SettingsStore(tmp_path / "settings.json"))
    window.show()
    window._show_playlist()
    try:
        window._add_playlist()
        window.library.tabs.setCurrentIndex(0)
        monkeypatch.setattr(
            "app.ui.main_window.QInputDialog.getText", lambda *args, **kwargs: ("Другое", True))
        window._rename_playlist(1)
        assert window.collection.playlists[1].name == "Другое"
        assert window.library.tabs.tabText(1) == "Другое"
        assert window.library.tabs.currentIndex() == 0
    finally:
        window.close()
