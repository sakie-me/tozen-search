# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""What Tozen Search may ask KDE Plasma from inside its network-less bubble (see bubble.py).
A closed list, with no code of the search in it. Each desktop has its own version of this file
and of desktop.py; nothing else in this folder depends on the desktop."""
import os
import re
from pathlib import Path

from PyQt6.QtCore import QLibraryInfo

# KDE's settings pages, wherever this distribution keeps Qt's plugins.
PLUGINS = QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath) + "/plasma/kcms"
KWIN_SCRIPTS = Path.home() / ".cache" / "tozen"

# (bus name, or prefix ending with "*"), interface, methods
DBUS_ALLOWED = [
    ("org.kde.KWin", "org.kde.KWin", {"getWindowInfo"}),
    ("org.kde.KWin", "org.kde.kwin.Scripting", {"loadScript", "unloadScript"}),
    ("org.kde.KWin", "org.kde.kwin.Script", {"run"}),
    ("org.kde.KWin", "org.kde.krunner1", {"Match", "Run"}),             # open windows
    ("org.kde.klipper", "org.kde.klipper.klipper",
     {"getClipboardHistoryMenu", "getClipboardHistoryItem", "setClipboardContents"}),
    ("org.kde.plasma.browser_integration*", "org.kde.krunner1", {"Match", "Run"}),  # tabs, history
    ("org.freedesktop.Notifications", "org.freedesktop.DBus.Properties", {"Get"}),  # do not disturb
    ("org.freedesktop.Notifications", "org.freedesktop.Notifications", {"Notify"}),   # "no app opens this file"
    ("org.kde.kglobalaccel", "org.kde.kglobalaccel.Component", {"invokeShortcut"}),
    ("org.kde.LogoutPrompt", "org.kde.LogoutPrompt", {"promptReboot", "promptShutDown", "promptLogout"}),
    ("org.freedesktop.ScreenSaver", "org.freedesktop.ScreenSaver", {"Lock"}),
]


def wrong_arguments(method, args):
    """Why these arguments are refused, for the methods that could do more than needed."""
    if method == "loadScript":   # only the KWin scripts the search writes itself
        path = Path(str(args[0])).resolve() if args else None
        if not path or path.parent != KWIN_SCRIPTS or not re.fullmatch(r"kwin-[\w-]+\.js", path.name):
            return f"KWin script outside {KWIN_SCRIPTS}"
    if method == "invokeShortcut" and tuple(args) != ("toggle do not disturb",):
        return "only the do-not-disturb shortcut"
    return None


def opening(call):
    """KWin lets what was just opened come to the front by itself."""


def reveal_command(path):
    """Show a file in its folder."""
    return ["dolphin", "--select", path]


def settings_command(page):
    """Open a System Settings or Info Center page; None if there is no such page."""
    if os.path.exists(f"{PLUGINS}/kinfocenter/{page}.so"):
        return ["kinfocenter", page]
    if any(os.path.exists(f"{PLUGINS}/{d}/{page}.so")
           for d in ("systemsettings", "systemsettings_qwidgets", "desktop")):
        return ["systemsettings", page]
    return None
