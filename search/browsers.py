# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Browser history, bookmarks and open tabs, read from the browsers' own files, inside the network-less
bubble: nothing typed ever leaves the search. Desktop-agnostic.

- History: Firefox places.sqlite, Chrome/Chromium/Brave/Vivaldi/Edge History. The browser keeps
  them locked, so a private copy is refreshed at most every 2 minutes. Copies live in memory
  (XDG_RUNTIME_DIR, a tmpfs gone at shutdown, never in a backup), one per source, files 600;
  anything else in that folder is deleted, and everything when the history source is off.
- Bookmarks: the same places.sqlite, read in place (no copy of the history for that), and
  Chrome's Bookmarks file. Kept in memory, read again when the browser changes them.
- Open tabs: Firefox's session file (sessionstore-backups/recovery.jsonlz4), which Firefox
  rewrites about every 15 s; Chrome and its family: the running browser's current
  session file (Sessions/Session_*), which it updates within seconds. Private windows are never written
  to either. Chrome is moving to encrypted session files (Sessions_Encrypted): those are never
  read, their key also guards the saved passwords. The day the clear ones stop, Chrome's tabs
  simply no longer show up.
"""

import ctypes
import ctypes.util
import hashlib
import json
import os
import shutil
import sqlite3
import struct
import threading
import time
import unicodedata
import urllib.parse
from pathlib import Path

HOME = Path.home()
CACHE = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}") / "tozen-browsers"
FIREFOX_ROOTS = [HOME / ".mozilla/firefox", HOME / ".config/mozilla/firefox",
                 HOME / "snap/firefox/common/.mozilla/firefox",
                 HOME / ".var/app/org.mozilla.firefox/.mozilla/firefox"]
CHROMIUM_ROOTS = [HOME / ".config" / d for d in ("google-chrome", "chromium", "BraveSoftware/Brave-Browser",
                                                 "vivaldi", "microsoft-edge")]
# Our browser name -> start of its process name.
PROCESS = {"google-chrome": "chrome", "chromium": "chromium", "brave-browser": "brave", "vivaldi": "vivaldi",
           "microsoft-edge": "msedge", "firefox": "firefox"}
DESKTOP = {"vivaldi": "vivaldi-stable"}   # desktop file, where it differs from the icon name
COPY_EVERY = 120        # seconds between two copies of a history database
SESSION_EVERY = 15      # Firefox rewrites its session file about this often

_lock = threading.Lock()
_state = {"copied": {}, "bookmarks": {}, "tabs": [], "tabs_stamp": {}, "busy": False}


def _plain(text):
    text = unicodedata.normalize("NFD", text or "").lower()
    return "".join(c for c in text if not unicodedata.combining(c))


def _firefox_profiles():
    for root in FIREFOX_ROOTS:
        if root.is_dir():
            for p in root.iterdir():
                if (p / "places.sqlite").exists():
                    yield p


def _chromium_profiles():
    for root in CHROMIUM_ROOTS:
        if root.is_dir():
            for p in root.iterdir():
                if (p / "History").exists():
                    yield p


def _browser(path):
    s = str(path)
    for key, icon in (("google-chrome", "google-chrome"), ("chromium", "chromium"), ("Brave", "brave-browser"),
                      ("vivaldi", "vivaldi"), ("microsoft-edge", "microsoft-edge")):
        if key in s:
            return icon
    return "firefox"


def _copy(db):
    """Private copy of a locked SQLite database (with its write-ahead log), refreshed when it
    changed and at most every COPY_EVERY seconds. Returns the copy's path, or None."""
    CACHE.mkdir(parents=True, exist_ok=True)
    os.chmod(CACHE, 0o700)
    name = _name(db)
    dest = CACHE / name
    try:
        stamp = max(os.stat(f).st_mtime for f in (db, Path(str(db) + "-wal")) if f.exists())
    except OSError:
        return None
    last = _state["copied"].get(str(db), (0, 0))
    if dest.exists() and (stamp == last[0] or time.time() - last[1] < COPY_EVERY):
        return dest
    try:
        shutil.copyfile(db, str(dest) + ".tmp")
        os.chmod(str(dest) + ".tmp", 0o600)
        wal = Path(str(db) + "-wal")
        if wal.exists():
            shutil.copyfile(wal, str(dest) + ".tmp-wal")
            os.chmod(str(dest) + ".tmp-wal", 0o600)
        os.replace(str(dest) + ".tmp", dest)
        if Path(str(dest) + ".tmp-wal").exists():
            os.replace(str(dest) + ".tmp-wal", str(dest) + "-wal")
        else:
            Path(str(dest) + "-wal").unlink(missing_ok=True)
        _state["copied"][str(db)] = (stamp, time.time())
    except OSError:
        return dest if dest.exists() else None
    return dest


def _name(db):
    # Stable across restarts (Python's hash() is not): one copy per source, never more.
    return hashlib.sha1(str(db).encode()).hexdigest()[:16] + ".sqlite"


def purge(keep_sources=True):
    """Delete every copy that does not belong to a current source (all of them if
    keep_sources is False: the history source was turned off)."""
    keep = set()
    if keep_sources:
        for db in [p / "places.sqlite" for p in _firefox_profiles()] + [p / "History" for p in _chromium_profiles()]:
            n = _name(db)
            keep |= {n, n + "-wal", n + "-shm"}
    with _lock:
        if not keep_sources:
            _state["copied"].clear()
        if CACHE.is_dir():
            for f in CACHE.iterdir():
                if f.name not in keep:
                    f.unlink(missing_ok=True)


def _firefox_bookmarks(db):
    # "immutable": the browser holds a lock on it. At worst its last minutes are missing.
    con = sqlite3.connect(f"file:{urllib.parse.quote(str(db))}?mode=ro&immutable=1", uri=True, timeout=0.2)
    try:
        return con.execute("SELECT b.title, p.url FROM moz_bookmarks b JOIN moz_places p ON p.id = b.fk "
                           "WHERE b.type = 1 AND b.title IS NOT NULL").fetchall()
    finally:
        con.close()


def _chromium_bookmarks(file):
    out, left = [], list(json.loads(file.read_text()).get("roots", {}).values())
    while left:
        node = left.pop()
        if isinstance(node, dict):
            left += node.get("children", [])
            if node.get("type") == "url":
                out.append((node.get("name") or "", node.get("url") or ""))
    return out


def bookmarks(query, limit=4):
    """[{title, url, icon}] for bookmarks whose title or site name holds every typed word. The
    rest of the address does not count: "5" or "the" are in half of them."""
    words = _plain(query).split()
    if not words or max(len(w) for w in words) < 2:
        return []
    for file, read in ([(p / "places.sqlite", _firefox_bookmarks) for p in _firefox_profiles()]
                       + [(p / "Bookmarks", _chromium_bookmarks) for p in _chromium_profiles()]):
        try:
            stamp = file.stat().st_mtime
            known = _state["bookmarks"].get(file)
            # Firefox touches its file all the time, for the history.
            if known and (known[0] == stamp or time.time() - known[1] < COPY_EVERY):
                continue
            rows = [(title or url, url, _plain(title), _plain(urllib.parse.urlsplit(url).hostname or ""), _browser(file))
                    for title, url in read(file) if url.startswith(("http://", "https://"))]
            _state["bookmarks"][file] = (stamp, time.time(), rows)
        except (OSError, ValueError, AttributeError, sqlite3.Error):
            continue
    best = {}
    for _stamp, _when, rows in _state["bookmarks"].values():
        for title, url, plain, site, icon in rows:
            if not all(w in plain or w in site for w in words):
                continue
            starts = plain.split() + site.split()
            whole = all(any(s.startswith(w) for s in starts) for w in words)
            if not whole and min(len(w) for w in words) < 3:
                continue                # two letters inside a word mean nothing
            score = (plain.startswith(" ".join(words)), whole, -len(title))
            if url not in best or score > best[url][0]:
                best[url] = (score, {"title": title, "url": url, "icon": icon})
    return [b for _score, b in sorted(best.values(), key=lambda b: b[0], reverse=True)[:limit]]


def history(query, limit=4):
    """[{title, url, icon}] for visited pages whose title or address holds every typed word,
    most visited first. Read only from private copies."""
    words = _plain(query).split()
    if not words or max(len(w) for w in words) < 2:
        return []
    like = " AND ".join(["(lower(title) LIKE ? OR lower(url) LIKE ?)"] * len(words))
    params = [p for w in words for p in ("%" + w + "%", "%" + w + "%")]
    out = []
    sources = [(p / "places.sqlite", "SELECT title, url, frecency FROM moz_places WHERE hidden = 0 AND "
                + like + " ORDER BY frecency DESC LIMIT 40") for p in _firefox_profiles()]
    sources += [(p / "History", "SELECT title, url, visit_count FROM urls WHERE hidden = 0 AND "
                 + like + " ORDER BY visit_count DESC LIMIT 40") for p in _chromium_profiles()]
    with _lock:
        for db, sql in sources:
            copy = _copy(db)
            if not copy:
                continue
            try:
                con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True, timeout=0.2)
                rows = con.execute(sql, params).fetchall()
                con.close()
            except sqlite3.Error:
                continue
            for title, url, score in rows:
                # Words are matched on the plain title too ("ecran" finds "écran").
                if url and url.startswith(("http://", "https://")) and \
                        all(w in _plain((title or "") + " " + url) for w in words):
                    out.append({"title": title or url, "url": url, "icon": _browser(db),
                                "score": score or 0})
    seen, uniq = set(), []
    for h in sorted(out, key=lambda h: -h["score"]):
        if h["url"] not in seen:
            seen.add(h["url"])
            uniq.append(h)
    return uniq[:limit]


def _read_session(path):
    lz4 = ctypes.CDLL(ctypes.util.find_library("lz4"))
    raw = path.read_bytes()
    if raw[:8] != b"mozLz40\0":
        return []
    size = int.from_bytes(raw[8:12], "little")
    buf = ctypes.create_string_buffer(size)
    n = lz4.LZ4_decompress_safe(raw[12:], buf, len(raw) - 12, size)
    if n < 0:
        return []
    data = json.loads(buf.raw[:n])
    tabs = []
    for win in data.get("windows", []):
        if win.get("isPrivate"):
            continue
        for tab in win.get("tabs", []):
            entries = tab.get("entries", [])
            if entries:
                e = entries[min(max(tab.get("index", len(entries)) - 1, 0), len(entries) - 1)]
                if e.get("url", "").startswith(("http://", "https://")):
                    tabs.append({"title": e.get("title") or e["url"], "url": e["url"], "icon": "firefox"})
    return tabs


def _started(pid):
    """When a process started, in seconds since 1970."""
    with open(f"/proc/{pid}/stat") as f:
        ticks = int(f.read().rsplit(")", 1)[1].split()[19])
    with open("/proc/uptime") as f:
        uptime = float(f.read().split()[0])
    return time.time() - uptime + ticks / os.sysconf("SC_CLK_TCK")


def _chromium_sessions():
    """Current session file of each profile of the running Chromium-family browsers. The folder
    also keeps the previous session, so only the newest file counts, and only if the browser
    created it since it started (the date is in its name)."""
    for root in CHROMIUM_ROOTS:
        try:
            pid = int(os.readlink(root / "SingletonLock").rsplit("-", 1)[-1])
            with open(f"/proc/{pid}/comm") as f:
                if not f.read().lower().startswith(PROCESS[_browser(root)]):
                    continue   # left by a crash, the number now belongs to another program
            since = _started(pid) - 60   # margin: the clock may be adjusted after start-up
        except (OSError, ValueError, IndexError):
            continue   # not installed, or not running
        for folder in root.glob("*/Sessions"):
            # Session_<microseconds since 1601>
            dates = [int(f.name[8:]) for f in folder.glob("Session_*") if f.name[8:].isdigit()]
            if dates and max(dates) / 1e6 - 11644473600 >= since:
                yield folder / f"Session_{max(dates)}"


class _Pickle:
    """Chromium's base::Pickle: a size, then values aligned on 4 bytes."""
    def __init__(self, data):
        self.data, self.at = data, 4

    def int(self):
        value, = struct.unpack_from("<i", self.data, self.at)
        self.at += 4
        return value

    def text(self, wide=False):
        n = self.int() * (2 if wide else 1)
        raw = self.data[self.at:self.at + n]
        if n < 0 or len(raw) < n:
            raise ValueError("truncated")
        self.at += (n + 3) & ~3
        return raw.decode("utf-16-le" if wide else "utf-8", "replace")


def _read_chromium_session(path):
    """Replays Chromium's session log (SNSS, clear versions 1 and 3): one command per change
    (tab placed, page visited, tab closed...). What is left at the end is what is open.
    Command numbers: components/sessions/core/session_service_commands.cc."""
    data = path.read_bytes()
    if data[:4] != b"SNSS" or struct.unpack_from("<i", data, 4)[0] not in (1, 3):
        return []
    tabs = {}   # tab id -> {"window", "pos", "current", "pages": {index: (url, title)}}
    tab = lambda i: tabs.setdefault(i, {"window": 0, "pos": 0, "current": 0, "pages": {}})
    at = 8
    while at + 3 <= len(data):
        size, = struct.unpack_from("<H", data, at)
        if not size or at + 2 + size > len(data):
            break   # the browser is writing the end of the file right now
        command, body = data[at + 2], data[at + 3:at + 2 + size]
        at += 2 + size
        try:
            if command == 0:      # tab placed in a window
                window, i = struct.unpack_from("<ii", body)
                tab(i)["window"] = window
            elif command == 2:    # position in the window
                i, tab_pos = struct.unpack_from("<ii", body)
                tab(i)["pos"] = tab_pos
            elif command == 6:    # a page of the tab's history
                p = _Pickle(body)
                i, index = p.int(), p.int()
                tab(i)["pages"][index] = (p.text(), p.text(wide=True))
            elif command == 7:    # the page shown
                i, index = struct.unpack_from("<ii", body)
                tab(i)["current"] = index
            elif command == 5:    # history cut from `count` on
                i, count = struct.unpack_from("<ii", body)
                t = tab(i)
                t["pages"] = {k: v for k, v in t["pages"].items() if k < count}
            elif command in (11, 24):   # history pages removed: 11 = the oldest, 24 = anywhere
                i, first, count = (*struct.unpack_from("<i", body), 0, *struct.unpack_from("<i", body, 4)) \
                    if command == 11 else struct.unpack_from("<iii", body)
                t = tab(i)
                t["pages"] = {k if k < first else k - count: v for k, v in t["pages"].items()
                              if k < first or k >= first + count}
                if t["current"] >= first + count:
                    t["current"] -= count
                elif t["current"] >= first:
                    t["current"] = max(first - 1, 0)
            elif command == 16:   # tab closed
                tabs.pop(struct.unpack_from("<i", body)[0], None)
            elif command == 17:   # window closed, with its tabs
                window, = struct.unpack_from("<i", body)
                tabs = {k: t for k, t in tabs.items() if t["window"] != window}
        except (struct.error, ValueError):
            continue
    out = []
    for t in sorted(tabs.values(), key=lambda t: (t["window"], t["pos"])):
        url, title = t["pages"].get(t["current"], ("", ""))
        if url.startswith(("http://", "https://")):
            out.append({"title": title, "url": url, "icon": _browser(path)})
    _add_titles(out, path.parent.parent / "History")
    return out


def _add_titles(tabs, history_db):
    """A page just opened has no title in the session file: Chromium writes it to its history
    some seconds later. Only the open tabs' addresses are looked up, nothing is copied or kept,
    so this holds even with the history source off. "immutable" reads past the browser's lock;
    a read during a write fails or misses, and the address stands in until the next one."""
    if any(not t["title"] for t in tabs):
        try:
            con = sqlite3.connect(f"file:{urllib.parse.quote(str(history_db))}?mode=ro&immutable=1", uri=True)
            try:
                for t in tabs:
                    if not t["title"]:
                        row = con.execute("SELECT title FROM urls WHERE url = ?", (t["url"],)).fetchone()
                        t["title"] = (row and row[0]) or ""
            finally:
                con.close()
        except sqlite3.Error:
            pass
    for t in tabs:
        t["title"] = t["title"] or t["url"]


def _refresh_tabs():
    try:
        files = [(f, _read_session) for f in (p / "sessionstore-backups" / "recovery.jsonlz4"
                                              for p in _firefox_profiles()) if f.exists()]
        files += [(f, _read_chromium_session) for f in set(_chromium_sessions())]
        # A Chromium title can arrive later, in the history: that file counts too.
        watched = [f for f, _ in files] + [f.parent.parent / "History" for f, read in files
                                           if read is _read_chromium_session]
        stamps = {str(f): f.stat().st_mtime for f in watched if f.exists()}
        if stamps != _state["tabs_stamp"]:
            found = []
            for f, read in files:
                try:
                    found += read(f)
                except Exception:
                    continue   # one unreadable browser must not hide the others' tabs
            _state["tabs"], _state["tabs_stamp"] = found, stamps
    except Exception:
        pass
    finally:
        _state["busy"] = False


def tabs(query, limit=4):
    """[{title, url, icon}] for open tabs whose title or address holds every typed word.
    The session file is decoded in the background when it changes (about 0.1 s)."""
    if not _state["busy"] and time.time() - _state.get("tabs_checked", 0) > SESSION_EVERY:
        _state["busy"], _state["tabs_checked"] = True, time.time()
        threading.Thread(target=_refresh_tabs, daemon=True).start()
    words = _plain(query).split()
    if not words or max(len(w) for w in words) < 2:
        return []
    out = [t for t in _state["tabs"] if all(w in _plain(t["title"] + " " + t["url"]) for w in words)]
    return out[:limit]
