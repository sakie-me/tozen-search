# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Open windows, system actions and clipboard history for the Tozen search: what is shown and
in which order. What depends on the desktop is in desktop.py. All local."""
import json
import os
import signal
import threading
import time
import re
import unicodedata

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

import bubble  # noqa: E402
import desktop  # noqa: E402
from lang import tr  # noqa: E402


def notify(title, text):
    """A desktop notification. Only for what the search cannot say in its own window."""
    try:
        bubble.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications", "Notify",
                    GLib.Variant("(susssasa{sv}i)", ("Tozen Search", 0, "system-search", title, text, [],
                                                     {"desktop-entry": GLib.Variant("s", "tozen-search-settings")}, 0)))
    except GLib.Error:
        pass


def can_open(path):
    """Whether some app opens this kind of file. Without one, the desktop does nothing and says nothing."""
    if os.path.isdir(path):
        return True
    kind, _uncertain = Gio.content_type_guess(path, None)
    return Gio.AppInfo.get_default_for_type(kind, False) is not None


# id, label, icon, words people type for it (no accents; both are translated)
ACTIONS = [
    ("lock", "Lock", "system-lock-screen", "lock screen"),
    ("suspend", "Sleep", "system-suspend", "sleep suspend standby"),
    ("reboot", "Restart…", "system-reboot", "restart reboot"),
    ("shutdown", "Shut down…", "system-shutdown", "shutdown shut down power off turn off"),
    ("logout", "Log out…", "system-log-out", "logout log out sign out signout"),
    ("silence", "Total silence", "notifications-disabled",
     "silence silent mute quiet do not disturb dnd notifications focus"),
    ("clipboard", "Clipboard", "edit-paste", "clipboard history copy paste"),
]


def _norm(text):
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _app_from(desktop_file, resource_class, resource_name):
    key = desktop_file or resource_class or ""
    try:
        app = Gio.DesktopAppInfo.new(key + ".desktop") if key else None
    except TypeError:   # no such desktop file (some apps report a bare class name)
        app = None
    if app:
        icon = app.get_icon()
        return app.get_name(), icon.to_string() if icon else key
    name = resource_name or key or tr("Other")
    return name[:1].upper() + name[1:], key or "window"


# Open windows as the desktop pushes them, on every change. None until the first push.
_pushed = None


def set_windows(text):
    global _pushed
    try:
        _pushed = json.loads(text)
    except ValueError:
        pass


def _windows():
    """Every window people switch to, the most recently used last."""
    if desktop.PUSHED and _pushed is not None:
        return _pushed
    return desktop.list_windows()


def _details(window):
    known = next((w for w in _windows() if w["id"] == window), {})
    return known if known.get("pid") else desktop.details(window)


# Private browsing windows, by the end of their title (it depends on the language):
# Firefox "… — Navigation privée de Mozilla Firefox" / "… — Mozilla Firefox Private Browsing",
# Chrome and Chromium "(Incognito)" / "(Navigation privée)", Edge "InPrivate".
PRIVATE_TITLE = re.compile(r"(?:\s[—–-]\s|^)[^—–]*?(navigation priv[ée]e|private browsing|incognito|"
                           r"inprivate|privates surfen|navegaci[óo]n privada|navigazione anonima)"
                           r"[^—–]*$", re.I)   # only in the last part, the browser's own suffix


def windows(private=False):
    """Every open window, grouped by application: apps in alphabetical order, windows by title
    within each app, so each one keeps a stable place instead of a jumbled list.
    Private browsing windows only with private=True: someone who opens one does not expect
    a search box to show it."""
    out = []
    for w in _windows():
        match_id, title = w["id"], w["title"]
        if not private and PRIVATE_TITLE.search(title):
            continue
        name, icon = _app_from(w["desktop"], w["cls"], w["name"])
        name = re.sub(r"\s*\(/[^)]*\)\s*$", "", name)   # "Chatgpt (/home/…/Codex)": no paths
        # The app name already heads the group: drop it from the end of the title.
        # ("Documents — Dolphin", "Example — Mozilla Firefox").
        for sep in (" — ", " – ", " - "):
            head, found, tail = title.rpartition(sep)
            if found and head and _norm(name) in _norm(tail):
                title = head
                break
        out.append({"id": match_id, "title": title or name, "app": name, "icon": icon})
    out.sort(key=lambda w: (_norm(w["app"]), _norm(w["title"])))
    return out


def windows_matching(query, private=False):
    """Open windows whose title or app name contains every typed word (accents and case ignored)."""
    words = _norm(query).split()
    if not words:
        return []
    return [w for w in windows(private) if all(x in _norm(w["title"] + " " + w["app"]) for x in words)]


def window_of_app(app_id):
    """The app's most recently used window (top of the stack), or "" if it has none open.
    Matched by desktop file, then window class (some apps leave the desktop file empty)."""
    key = app_id.lower().removesuffix(".desktop")
    keys = {key, key.rsplit(".", 1)[-1]}
    try:
        info = Gio.DesktopAppInfo.new(key + ".desktop")
        if info and info.get_startup_wm_class():
            keys.add(info.get_startup_wm_class().lower())
    except TypeError:
        pass
    found = ""
    for w in _windows():
        desktop_id = (w.get("desktop") or "").lower().removesuffix(".desktop")
        if desktop_id == key or (not desktop_id and (w.get("cls") or "").lower() in keys):
            found = w["id"]
    return found


def default_browser():
    """Desktop id of the default web browser ("firefox"), or ""."""
    info = Gio.AppInfo.get_default_for_type("x-scheme-handler/https", False)
    return (info.get_id() or "").removesuffix(".desktop") if info else ""


def raise_browser(app_id, title=""):
    """Bring the browser's window to the front after a tab was picked. Under Wayland the
    browser may not raise itself (no activation token), so the desktop does it. With several
    windows, the one whose live title holds the tab's title wins, else the most recent."""
    key = app_id.lower().removesuffix(".desktop")
    want = " ".join(_norm(title).split())
    best = window_of_app(key)
    if want:
        for w in _windows():
            if (w.get("desktop") or "").lower().removesuffix(".desktop") != key:
                continue
            caption = _details(w["id"]).get("title", "")
            if want in " ".join(_norm(caption).split()):   # spaces normalised (nbsp)
                best = w["id"]
                break
    if best:
        activate_window(best)


def activate_window(window):
    desktop.activate(window)


def _app_key(w):
    """What ties a window to its app. Some apps (ChatGPT) leave the desktop file empty:
    fall back to the window class."""
    return (w.get("desktop") or w.get("cls") or "").lower().removesuffix(".desktop")


def close_windows(match_id="", whole_app=False, desktop_id="", quit_app=False):
    """Ctrl+W: close the selected window (or, on an app result, all its windows).
    Ctrl+Q (quit_app): close every window of the app, then, if it only hid itself in the
    background (ChatGPT, Discord...), ask it to quit (SIGTERM, a polite quit). Never forced
    while one of its windows is still open, e.g. a "save before closing?" question."""
    known = {w["id"]: _details(w["id"]) for w in _windows()}
    if desktop_id:
        key = desktop_id.lower().removesuffix(".desktop")
        targets = {i for i, w in known.items() if _app_key(w) == key}
    elif whole_app or quit_app:
        key = _app_key(known.get(match_id) or _details(match_id))
        targets = {i for i, w in known.items() if key and _app_key(w) == key} or {match_id}
    else:
        targets = {match_id}
    pids = {known[i].get("pid") for i in targets if i in known} - {None, 0}
    desktop.close(targets)
    if quit_app and pids:
        threading.Thread(target=_quit_when_hidden, args=(pids,), daemon=True).start()


# Never asked to quit, whatever the desktop (its own list adds its pieces).
NEVER_QUIT = desktop.NEVER_QUIT | {"Xwayland", "Xorg", "systemd", "dbus-daemon", "dbus-broker",
                                   "xdg-desktop-por", "pipewire", "wireplumber"}


def _may_quit(pid):
    if pid in (os.getpid(), os.getppid(), 1):
        return False
    try:
        with open(f"/proc/{pid}/comm") as f:
            name = f.read().strip()
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            cmd = f.read().decode(errors="replace")
    except OSError:
        return False
    return name not in NEVER_QUIT and "tozen" not in cmd   # nor any Tozen piece


def _quit_when_hidden(pids, wait=2.5):
    time.sleep(wait)
    still_open = {_details(w["id"]).get("pid") for w in _windows()}
    for pid in pids:
        if pid not in still_open and _may_quit(pid):   # no window left: only hiding, ask it to quit
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass


_silent = False


def opening():
    """The window is about to open. Plasma silences notifications for an instant when a window
    covers the screen: read that setting before."""
    global _silent
    _silent = desktop.silent()


def actions(query=""):
    """All actions for an empty field; otherwise those whose words start with what is typed."""
    words = _norm(query).split()
    out = []
    for aid, label, icon, keys in ACTIONS:
        if aid not in desktop.ACTIONS:
            continue
        label, keys = tr(label), tr(keys)
        hay = (_norm(label) + " " + keys).split()
        if all(any(h.startswith(w) for h in hay) for w in words):
            if aid == "silence" and _silent:
                label, icon = tr("Turn notifications back on"), "notifications"
            # Strong: each word is most of a keyword ("veill" > veille). Weak: only its start
            # ("logo" < logout): shown after the files, which are more likely what was meant.
            strong = all(any(h.startswith(w) and len(w) >= 0.75 * len(h) for h in hay) for w in words)
            out.append({"id": aid, "label": label, "icon": icon, "strong": strong or not words})
    return out


def run_action(aid):
    try:
        if aid == "silence":
            desktop.toggle_silence()
        elif aid == "suspend":
            bubble.launch("suspend", "")
        else:
            desktop.run(aid)
    except GLib.Error:
        pass


def clipboard(query=""):
    """Clipboard history, newest first, filtered by what is typed."""
    try:
        items = desktop.clipboard()
    except GLib.Error:
        return []
    words = _norm(query).split()
    out = []
    for i, text in enumerate(items):
        flat = " ".join(text.split())
        if all(w in _norm(flat) for w in words):
            # Shown flat and short; copied back whole, line breaks and all.
            out.append({"index": i, "text": flat[:300], "full": text})
    return out[:30]


def copy_clip(text):
    try:
        desktop.copy(text)
    except GLib.Error:
        pass
