# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""KDE Plasma's side of the search: open windows, "do not disturb", lock and log out, clipboard
history, settings pages. All local: KWin, Klipper and Plasma over the session bus.

Each desktop has its own version of this file, with the same functions. A window is
{"id", "title", "desktop", "cls", "name", "pid"}: the id means something only here.
"""
import glob
import io
import json
import os
import threading
from pathlib import Path

import cbor2
import gi

gi.require_version("Gio", "2.0")
from gi.repository import GLib  # noqa: E402

from bubble import call  # noqa: E402
from desktop_rules import KWIN_SCRIPTS, PLUGINS  # noqa: E402
from lang import local  # noqa: E402

# What this desktop can do (see ACTIONS in system.py).
ACTIONS = ["lock", "suspend", "reboot", "shutdown", "logout", "silence", "clipboard"]

# The desktop itself: a window of theirs (a Plasma settings dialog belongs to plasmashell) may
# be closed, but they are never asked to quit. Quitting plasmashell would restart the bar.
NEVER_QUIT = {"plasmashell", "kwin_wayland", "kwin_x11", "kwin_wayland_wr", "ksmserver",
              "kded6", "kded5", "krunner", "polkit-kde-auth"}


# --- windows ---

# KWin pushes the list on every change (kwin/tozen-search), so it is ready the instant the
# search opens. Before the first push, its window runner is asked: correct, but ~0.8 s.
PUSHED = True
_PUSH_JS = Path(__file__).resolve().parent / "windows-push.js"


def _uuid(window):
    return window.split("_", 1)[-1]     # "0_{…}", as the window runner names them


def _script(name, text):
    """Run a few lines in KWin, once."""
    path = KWIN_SCRIPTS / f"kwin-{name}.js"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    try:
        sid = call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript",
                   GLib.Variant("(ss)", (str(path), f"tozen-{name}")), "(i)").unpack()[0]
        call("org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script", "run")
    except GLib.Error:
        pass
    finally:
        try:
            call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript",
                 GLib.Variant("(s)", (f"tozen-{name}",)))
        except GLib.Error:
            pass


def start():
    """The search is ready: ask KWin for the list now, before the first change."""
    threading.Thread(target=lambda: _script("windows-once", _PUSH_JS.read_text() + "\ntozenPush();\n"),
                     daemon=True).start()


def list_windows():
    try:
        res = call("org.kde.KWin", "/WindowsRunner", "org.kde.krunner1", "Match",
                   GLib.Variant("(s)", ("",)), "(a(sssida{sv}))").unpack()[0]
    except GLib.Error:
        return []
    out, seen = [], set()
    for window, title, _icon, *_rest in res:
        # "0_" = activate a window; KWin lists each one twice, and adds desktops ("8_").
        if not window.startswith("0_") or window in seen:
            continue
        seen.add(window)
        info = _info(window)
        if info and not info.get("skipSwitcher") and not info.get("skipTaskbar"):   # panels, popups
            out.append(_window(window, info) | {"title": title})
    return out


def _info(window):
    try:
        return call("org.kde.KWin", "/KWin", "org.kde.KWin", "getWindowInfo",
                    GLib.Variant("(s)", (_uuid(window),)), "(a{sv})").unpack()[0]
    except GLib.Error:
        return {}


def _window(window, info):
    return {"id": window, "title": info.get("caption") or "", "desktop": info.get("desktopFile") or "",
            "cls": info.get("resourceClass") or "", "name": info.get("resourceName") or "", "pid": info.get("pid") or 0}


def details(window):
    """One window as it is now, its process included."""
    return _window(window, _info(window))


def activate(window):
    try:
        call("org.kde.KWin", "/WindowsRunner", "org.kde.krunner1", "Run", GLib.Variant("(ss)", (window, "")))
    except GLib.Error:
        pass


def close(windows):
    """Close windows like their title-bar cross does (the app may still ask to save).
    A one-shot KWin script: the only way KWin offers to close a given window."""
    _script("close", "const ids = " + json.dumps(sorted(map(_uuid, windows))) + ";\n"
            "for (const w of workspace.windowList())\n"
            "    if (ids.includes(w.internalId.toString())) w.closeWindow();\n")


# --- actions ---

def silent():
    """True while KDE's "Do not disturb" is on (KDE publishes it on the notification server)."""
    try:
        return bool(call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                         "org.freedesktop.DBus.Properties", "Get",
                         GLib.Variant("(ss)", ("org.freedesktop.Notifications", "Inhibited")),
                         "(v)", quick=True).unpack()[0])
    except GLib.Error:
        return False


def toggle_silence():
    """Total silence on/off: KDE's own "Do not disturb" toggle, so the bar's bell and every part
    of Plasma agree. Critical popups are off in that mode too (CriticalInDndMode=false).
    (The standard Inhibit call was tried first: Plasma ignores it.)"""
    call("org.kde.kglobalaccel", "/component/plasmashell", "org.kde.kglobalaccel.Component",
         "invokeShortcut", GLib.Variant("(s)", ("toggle do not disturb",)))


def run(action):
    """lock, reboot, shutdown, logout. The last three open KDE's own dialog: nothing happens
    without a confirmation."""
    prompt = {"reboot": "promptReboot", "shutdown": "promptShutDown", "logout": "promptLogout"}
    if action in prompt:
        call("org.kde.LogoutPrompt", "/LogoutPrompt", "org.kde.LogoutPrompt", prompt[action])
    elif action == "lock":
        call("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "Lock")


# --- clipboard (Klipper) ---

def clipboard():
    """Its history, newest first."""
    return call("org.kde.klipper", "/klipper", "org.kde.klipper.klipper",
                "getClipboardHistoryMenu", None, "(as)").unpack()[0]


def copy(text):
    call("org.kde.klipper", "/klipper", "org.kde.klipper.klipper", "setClipboardContents",
         GLib.Variant("(s)", (text,)))


# --- settings pages ---

def _metadata(path):
    """The plugin's metadata: a CBOR map stored in the .so, found next to its "KPlugin" key."""
    try:
        data = open(path, "rb").read()
    except OSError:
        return None
    k = data.find(b"gKPlugin")
    for off in range(k - 1, max(0, k - 200), -1):
        try:
            m = cbor2.load(io.BytesIO(data[off:]))
        except Exception:
            continue
        if isinstance(m, dict) and "KPlugin" in m:
            return m
    return None


def settings_pages():
    """[{id, name, desc, icon, keys, technical}], from KDE's own plugin files."""
    pages = []
    for path in sorted(glob.glob(PLUGINS + "/*/*.so")):
        m = _metadata(path)
        if not m:
            continue
        kp = m["KPlugin"]
        if "desktop" not in kp.get("FormFactors", ["desktop"]):
            continue   # phone and tablet pages
        if m.get("X-KDE-OnlyShowOnQtPlatforms") and os.environ.get("XDG_SESSION_TYPE") == "wayland" \
                and "wayland" not in m["X-KDE-OnlyShowOnQtPlatforms"]:
            continue
        pages.append({
            "id": os.path.basename(path)[:-3],
            "name": local(kp, "Name"),
            "desc": local(kp, "Description"),
            "icon": kp.get("Icon", "preferences-system"),
            "keys": ",".join(dict.fromkeys(filter(None, [local(m, "X-KDE-Keywords"), m.get("X-KDE-Keywords")]))),
            "technical": os.path.basename(os.path.dirname(path)) == "kinfocenter",
        })
    return pages
