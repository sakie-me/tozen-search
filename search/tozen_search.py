#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Tozen search: stays in the background, shows a large centred search window on Toggle.

D-Bus: service app.tozen.Search, object /Search, method app.tozen.Search.Toggle.
Running it a second time just toggles the running instance.
"""
import os
import sys
from pathlib import Path

from PyQt6.QtCore import Qt, QSize, QTimer, QObject, QUrl, pyqtClassInfo, pyqtProperty, pyqtSignal, pyqtSlot

import threading

from apps import AppIndex

import settings
import files_index
from files_index import FileIndex
from learning import Choices, Shortcuts
import desktop
import system
import settings_index
import answers
import tabs
import browsers
import bubble
import lang
from lang import tr
import content_index
from PyQt6.QtDBus import QDBusAbstractAdaptor, QDBusConnection, QDBusInterface
from PyQt6.QtGui import QColor, QGuiApplication, QIcon, QPainter
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtQuick import QQuickImageProvider

SERVICE, PATH, IFACE = "app.tozen.Search", "/Search", "app.tozen.Search"


MORE_STEP = 40   # rows added by one "See more"


@pyqtClassInfo("D-Bus Interface", IFACE)
class Adaptor(QDBusAbstractAdaptor):
    def __init__(self, parent, window):
        super().__init__(parent)
        self.window = window

    def _to_primary(self):
        # Always open on the main screen, wherever the mouse is. Qt's primaryScreen() does not
        # follow KDE's screen priority here (it can report a smaller one), so take the largest screen.
        screen = max(QGuiApplication.screens(), key=lambda sc: sc.size().width() * sc.size().height(), default=None)
        if screen is not None and self.window.screen() is not screen:
            self.window.setScreen(screen)
            self.window.setGeometry(screen.geometry())

    @pyqtSlot()
    def Toggle(self):
        if not self.window.isVisible():
            self._to_primary()
        self.window.toggle()

    @pyqtSlot(str)
    def SetWindows(self, text):
        """Open windows, pushed by the tozen-search KWin script on every change."""
        system.set_windows(text)

    @pyqtSlot(str)
    def Search(self, text):
        """Open with a pre-filled query (also handy for testing)."""
        self._to_primary()
        self.window.openWith(text)


class Icons(QQuickImageProvider):
    """image://icon/NAME: an app's icon, from the desktop's icon theme or its own file."""
    LABEL = QColor("#C9C4C4")   # win.label in Search.qml

    def __init__(self):
        super().__init__(QQuickImageProvider.ImageType.Pixmap)

    def requestPixmap(self, name, size):
        name = QUrl.fromPercentEncoding(name.encode())
        icon = QIcon(name) if os.path.isabs(name) else QIcon.fromTheme(name)
        if icon.isNull():
            icon = QIcon.fromTheme("application-x-executable")
        picture = icon.pixmap(size if size.width() > 0 else QSize(48, 48), 1.0)
        # One-colour icons are drawn for light windows: ours is dark.
        if icon.isMask() or name.endswith("-symbolic") or self._dark(picture):
            paint = QPainter(picture)
            paint.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
            paint.fillRect(picture.rect(), self.LABEL)
            paint.end()
        return picture, picture.size()

    @staticmethod
    def _dark(picture):
        """Nothing but near-black: invisible on our background (light icon themes, all-black logos)."""
        small = picture.toImage().scaled(12, 12, transformMode=Qt.TransformationMode.SmoothTransformation)
        colors = [small.pixelColor(x, y) for x in range(12) for y in range(12)]
        seen = [c for c in colors if c.alpha() > 60]
        return bool(seen) and all(c.value() < 70 for c in seen)


class AppsBridge(QObject):
    """Exposed to QML as `apps`: our own app search (name, generic name, function words)."""
    shortcutsChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.index = AppIndex()
        self.index.reload()
        self.files = FileIndex()
        self.files.apply_settings(self.files.conf)
        threading.Thread(target=self.files._vocabulary, daemon=True).start()   # typo words, ready before the first slip
        self.choices = Choices()
        self.shortcuts = Shortcuts()
        self.index.choices = self.files.choices = self.choices
        self._shown = {}   # rows shown per section for the current text (see places_more)

    @pyqtSlot()
    def reload(self):
        system.opening()
        self.index.reload()
        # The user may have changed sources or forbidden places: applied at once, rebuilt if needed.
        self.files.apply_settings(settings.load())
        if not self.files.conf["sources"].get("history", False):
            browsers.purge(keep_sources=False)

    @pyqtSlot(str, result="QVariantList")
    def places_search(self, query):
        if not self.files.conf["sources"].get("files", True):
            return []
        if self._shown.get("query") != query:   # a new text: back to the short lists
            self._shown = {"query": query, "mine": 12, "prog": 4}
        return self.files.search(query, limit=self._shown["mine"], prog_limit=self._shown["prog"])

    @pyqtSlot(str, str)
    def places_more(self, query, which):
        """ "See the N others": the section shows MORE_STEP rows more."""
        if self._shown.get("query") == query and which in ("mine", "prog"):
            self._shown[which] += MORE_STEP

    @pyqtSlot(str, result=bool)
    def enabled(self, source):
        return bool(self.files.conf["sources"].get(source, True))

    @pyqtSlot(str, result=str)
    def thumb(self, path):
        """URL of a small picture of an image: the thumbnail KDE already made (freedesktop
        cache, named by the md5 of the file's URI) if there is one, else the file itself."""
        import hashlib
        import urllib.parse
        home = os.path.expanduser("~/.cache/thumbnails")
        for safe in ("/!$&'()*+,;=:@~", "/"):   # how Qt encodes a URI, then a stricter form
            uri = "file://" + urllib.parse.quote(path, safe=safe)
            name = hashlib.md5(uri.encode()).hexdigest() + ".png"
            for size in ("normal", "large", "x-large"):
                cached = f"{home}/{size}/{name}"
                if os.path.exists(cached):
                    return "file://" + cached
        return "file://" + urllib.parse.quote(path, safe="/")

    @pyqtSlot(result="QStringList")
    def image_formats(self):
        """File extensions Qt can show here (png, jpg, svg, webp, heic, psd, kra, raw...)."""
        from PyQt6.QtGui import QImageReader
        return [bytes(f).decode().lower() for f in QImageReader.supportedImageFormats()]

    @pyqtSlot(str, str, result=int)
    def learned(self, query, target):
        """How strongly the user picked `target` ("app:<id>", "file:<path>") for this text before."""
        return self.choices.boost(query, target)

    @pyqtSlot(str, str)
    def remember(self, query, target):
        """The user picked `target` ("app:<id>" or "file:<path>") after typing `query`."""
        for slip in self.choices.remember(query, target):
            if slip.startswith("app:"):   # a quickly corrected pick does not count as a use
                self.index.forget_launch(slip[4:])

    # Empty field: open windows and system actions. Typed: matching actions.
    @pyqtSlot(result="QVariantList")
    def windows(self):
        src = self.files.conf["sources"]
        return system.windows(src.get("private", False)) if src.get("windows", True) else []

    @pyqtSlot(str, result="QVariantList")
    def windows_matching(self, query):
        src = self.files.conf["sources"]
        return system.windows_matching(query, src.get("private", False)) if src.get("windows", True) else []

    @pyqtSlot(result=bool)
    def reading_files(self):
        """First start (or a rebuild from nothing): no file can be found yet."""
        return (self.files.building and not files_index.DB.exists()
                and self.files.conf["sources"].get("files", True))

    @pyqtProperty("QStringList", notify=shortcutsChanged)
    def unused_shortcuts(self):
        return self.shortcuts.unused()

    def _used(self, name):
        if self.shortcuts.use(name):
            self.shortcutsChanged.emit()

    @pyqtSlot(str)
    def activate_window(self, match_id):
        system.activate_window(match_id)

    @pyqtSlot(str, bool, str, bool)
    def close_windows(self, match_id, whole_app, desktop_id, quit_app):
        if match_id or system.window_of_app(desktop_id):   # not on an app with no window
            self._used("quit" if quit_app else "close")
        system.close_windows(match_id, whole_app, desktop_id, quit_app)

    @pyqtSlot(str, result="QVariantList")
    def actions(self, query):
        return system.actions(query)

    @pyqtSlot(str)
    def run_action(self, aid):
        system.run_action(aid)

    @pyqtSlot(str, result="QVariantList")
    def clipboard(self, query):
        return system.clipboard(query)

    @pyqtSlot(str)
    def copy_clip(self, text):
        system.copy_clip(text)

    @pyqtSlot(str, result="QVariantList")
    def content_search(self, query):
        # Read once at start: if this process can reach the network (started by hand, outside
        # its service), the content of files is never read.
        if not hasattr(self, "_content_ok"):
            self._content_ok = content_index.network_blocked()
        if not (self._content_ok and self.files.conf["sources"].get("content", True)):
            return []
        # A folder just forbidden leaves the results at once, before the content index has
        # forgotten it.
        # Still on disk: Recoll purges deleted files every 30 s, maybe later during a long
        # pass. Costs ~0.01 ms for the 5 results (measured), the search itself 3 to 20 ms.
        return [r for r in content_index.search(query)
                if self.files.allowed_path(r["path"]) and os.path.lexists(r["path"])]

    @pyqtSlot(str, result="QVariantList")
    def tabs_search(self, query):
        # Read from the browser's session file, inside the bubble: nothing typed leaves.
        return browsers.tabs(query) if self.files.conf["sources"].get("tabs", True) else []

    @pyqtSlot(str, result="QVariantList")
    def history_search(self, query):
        if not self.files.conf["sources"].get("history", False):
            if browsers.CACHE.exists():
                browsers.purge(keep_sources=False)   # off means no copy left anywhere
            return []
        return browsers.history(query)

    @pyqtSlot(str, result="QVariantList")
    def bookmarks_search(self, query):
        return browsers.bookmarks(query) if self.files.conf["sources"].get("bookmarks", True) else []

    @pyqtSlot(str, result="QVariantList")
    def answers(self, query):
        """A calculation, the date or the time: one line at most."""
        return answers.answers(query)

    @pyqtSlot(str, str, str)
    def open_tab(self, url, title, browser):
        if tabs.activate(url, browser):
            # Wayland: the browser switches tabs but cannot raise itself; KWin does, once
            # the window title has followed the tab.
            QTimer.singleShot(250, lambda: system.raise_browser(browsers.DESKTOP.get(browser, browser), title))
        else:
            QTimer.singleShot(700, lambda: system.raise_browser(system.default_browser()))

    @pyqtSlot(str)
    def open_url(self, url):
        """A bookmark opens through systemd: a browser started from here would be inside the
        search's network-less bubble. An already running browser may open it behind: KWin
        brings it forward."""
        bubble.launch("url", url)
        QTimer.singleShot(700, lambda: system.raise_browser(system.default_browser()))

    @pyqtSlot(str, result="QVariantList")
    def settings_search(self, query):
        return settings_index.search(query) if self.files.conf["sources"].get("settings", True) else []

    @pyqtSlot(str)
    def open_settings(self, kcm):
        """System Settings pages open through systemd, outside the search's network-less bubble.
        Information pages (Vulkan, OpenGL...) live in the Info Center."""
        bubble.launch("settings", kcm)

    @pyqtSlot(str, bool)
    def open_place(self, path, reveal):
        # Folders and files open in their default app; reveal = show the file in Dolphin.
        if reveal:
            self._used("reveal")
        elif not system.can_open(path):
            system.notify(tr("No app opens this file"), os.path.basename(path))
            return
        bubble.launch("reveal" if reveal else "file", path)

    @pyqtSlot(str, result="QVariantList")
    def search(self, query):
        return self.index.search(query)

    @pyqtSlot(str)
    def launch(self, app_id):
        # Already open: bring its last used window to the front instead of starting it again.
        wid = system.window_of_app(app_id)
        self.index.launch(app_id, run=not wid)
        if wid:
            system.activate_window(wid)


NO_BUBBLE = 77   # exit status the service does not restart on (RestartPreventExitStatus)


def _log_error(kind, value, tb):
    # PyQt aborts the whole process on an error inside a slot unless a hook is set: log it
    # instead, so one faulty result source never closes the window under the user.
    import traceback
    traceback.print_exception(kind, value, tb)


def main():
    sys.excepthook = _log_error
    bus = QDBusConnection.sessionBus()
    app = QGuiApplication(sys.argv)
    app.setDesktopFileName("tozen-search")
    app.setQuitOnLastWindowClosed(False)

    if not bus.registerService(SERVICE):
        QDBusInterface(SERVICE, PATH, IFACE, bus).call("Toggle")  # already running
        return 0

    # systemd starts the service even when it could not build its network-less bubble, with only
    # a warning in the log. No bubble, no search: nothing is read, no window is loaded.
    if not content_index.network_blocked():
        print("Network reachable: Tozen Search refuses to run. Start it with its service "
              "(systemctl --user start tozen-search).", file=sys.stderr)
        if "INVOCATION_ID" in os.environ:      # started by systemd: nobody sees the line above
            bubble.warn_cannot_start()
        return NO_BUBBLE

    engine = QQmlApplicationEngine()
    engine.addImageProvider("icon", Icons())
    bridge = AppsBridge()
    bridge.files.scan_at_start()
    browsers.purge(keep_sources=bridge.files.conf["sources"].get("history", False))
    browsers.tabs("")   # decode the browser's session file once, in the background   # the service only: what changed while it was stopped
    engine.rootContext().setContextProperty("apps", bridge)
    engine.rootContext().setContextProperty("texts", lang.TEXTS)
    engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().with_name("Search.qml"))))
    if not engine.rootObjects():
        return 1
    window = engine.rootObjects()[0]

    holder = QObject()
    Adaptor(holder, window)
    bus.registerObject(PATH, holder)
    desktop.start()
    if "--show" in sys.argv:
        window.open()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
