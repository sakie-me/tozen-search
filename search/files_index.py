# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""File index of the Tozen search: every file and folder name on the user's disks, in a
SQLite FTS5 table (~/.cache/tozen/files.db). Words are matched by prefix, without
accents, dashes or case; folder names count as words too ("holidays beach" finds
Images/Holidays/Sorted/beach1.png). Plain names only, never file contents.

Rules (see DECISIONS.md): what exists comes first, nothing is guessed, hidden folders
(app internals such as .local/share/dolphin) and forbidden places are never read."""
import bisect
import ctypes
import json
import ctypes.util
import fcntl
import fnmatch
import struct
import os
import re
import sqlite3
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

import meta
import typo
import settings
from lang import CODE, mine, number, tr

DB = Path.home() / ".cache/tozen/files.db"
BUILT_WITH = DB.with_suffix(".settings.json")   # what the index on disk was built with

# inotify (Linux): new, moved and deleted entries are seen live, between two full scans.
IN_CREATE, IN_MOVED_TO, IN_DELETE, IN_MOVED_FROM = 0x100, 0x80, 0x200, 0x40
IN_ISDIR, IN_Q_OVERFLOW, IN_ONLYDIR, IN_IGNORED = 0x40000000, 0x4000, 0x01000000, 0x8000
WATCH_MASK = IN_CREATE | IN_MOVED_TO | IN_DELETE | IN_MOVED_FROM | IN_ONLYDIR
# Names cut in 3-letter pieces, to find a word from its middle or end ("shot" -> Screenshot).
# Reads the names stored by `f` (no copy): rebuilt after every change to `f` (about 3 s).
TRIGRAM_SQL = ("CREATE VIRTUAL TABLE IF NOT EXISTS t USING fts5(c0, content='f_content', "
               "content_rowid='id', tokenize='trigram')")
FULL_SCAN_EVERY = 6 * 3600   # safety net: the watcher keeps the index current in between

KINDS = {
    "image": "jpg jpeg png webp gif bmp tif tiff heic avif svg psd xcf kra raw cr2 nef dng",
    "video": "mp4 mkv webm mov avi m4v wmv flv",
    "audio": "mp3 flac wav ogg opus m4a aac aiff",
    "document": "pdf doc docx odt txt md rtf xls xlsx ods ppt pptx odp epub",
    "archive": "zip rar 7z tar gz xz zst",
}
EXT_KIND = {ext: kind for kind, exts in KINDS.items() for ext in exts.split()}
# Words a person uses for a kind of file. They are soft: they boost matching files but are
# not required ("photos holidays beach" = images first, other files after).
KIND_WORDS = mine({
    "fr": {"image": "image images photo photos picture capture captures",
           "video": "video videos film films clip clips",
           "audio": "audio son sons musique musiques morceau morceaux",
           "document": "document documents doc docs texte textes note notes",
           "archive": "archive archives",
           "folder": "dossier dossiers repertoire folder"},
    "en": {"image": "image images picture pictures photo photos pic pics screenshot screenshots",
           "video": "video videos film films movie movies clip clips",
           "audio": "audio sound sounds music song songs track tracks",
           "document": "document documents doc docs text texts note notes",
           "archive": "archive archives",
           "folder": "folder folders directory directories"}})
CONCEPTS = {w: kind for kind, words in KIND_WORDS.items() for w in words.split()}


def norm(text):
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)          # camelCase -> camel Case
    text = re.sub(r"([A-Za-z])(\d)|(\d)([A-Za-z])", lambda m: " ".join(g for g in m.groups() if g), text)
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def glued_singles(query):
    """One-character pieces cut off a typed word ("mp3" -> "mp" "3"): looked for as whole
    words. As a prefix, "3"* reads every number of the index (90 ms for "mp3", 15 without)."""
    out = set()
    for token in query.split():
        pieces = norm(token).split()
        if len(pieces) > 1:
            out.update(p for p in pieces if len(p) == 1)
    return out


# Above this many matches, ranking them all costs more than it brings ("2026": 94 000 rows,
# 115 ms): take them unranked; the best by name are added by a second, ranked query.
RANK_AT_MOST = 20000


def stem(word):
    """Singular form for prefix search: 'images' -> 'image', 'jeux' -> 'jeu'."""
    if len(word) > 3 and word[-1] in "sx":
        return word[:-1]
    return word


class FileIndex:
    def __init__(self):
        self.lock = threading.Lock()
        self.building = False
        self.built_at = 0.0
        self.conf = settings.load()
        self.live = {}           # path -> row, entries seen by the watcher since the last scan
        self.metacache = meta.MetaCache()
        self.choices = None
        self.no_tier = False     # index built before the "mine / prog" split
        self._allowed_conf, self._dir_ok = None, {}
        self.libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
        self.ifd = self.libc.inotify_init1(0)
        self.wd_path = {}
        self.path_wd = {}
        self._mend()
        threading.Thread(target=self._watch_loop, daemon=True).start()
        threading.Thread(target=self._watch_existing, daemon=True).start()

    def _mend(self):
        """After a power cut or a crash, SQLite must first replay its journal, which the
        read-only openings used everywhere below may not do."""
        if not DB.exists():
            return
        try:
            db = sqlite3.connect(DB, timeout=10)
            try:
                db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
            finally:
                db.close()
        except sqlite3.Error:
            pass

    def scan_at_start(self):
        threading.Thread(target=self._scan_at_start, daemon=True).start()

    def _scan_at_start(self):
        """At start-up: a fresh scan in the background. What the watcher saw before a restart
        lived in memory only; without this it came back up to 6 h later. The search works on
        the previous index meanwhile. The scan also brings an old index up to date (columns,
        3-letter table). Called by the service only (tozen_search.main), never by a tool or
        test that merely loads the index: each one used to start a 40 s rebuild."""
        # No index at all (first start, or "Rebuild the index" in the settings): built now.
        self.refresh(max_age=0)

    def _watch_existing(self):
        """At start-up, watch the folders of the index already on disk."""
        if not DB.exists():
            return
        db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        try:
            folders = [r[0] for r in db.execute("SELECT path FROM f WHERE isdir = 1")]
        finally:
            db.close()
        for folder in self.conf["roots"] + folders:
            self._add_watch(folder)

    # ---------- building ----------

    @staticmethod
    def _scope(conf):
        return {"roots": conf["roots"], "forbidden": conf["forbidden"], "ignored": conf["ignored"],
                "files": conf["sources"].get("files", True), "language": CODE}

    def apply_settings(self, conf):
        """New settings take effect at once: results are filtered right away (see _allowed) and,
        if what may be indexed changed, the index is rebuilt without the now-forbidden places."""
        self.conf = conf
        try:
            built = json.loads(BUILT_WITH.read_text())
        except (OSError, ValueError):
            built = None
        new = self._scope(conf)
        if built == new:
            self.refresh()
            return
        same_rest = built and all(built.get(k) == new[k] for k in ("ignored", "files", "language"))
        if same_rest and not self.building:
            # Only forbidden folders or disks changed (a USB key plugged in, a disk mounted late):
            # touch just those parts of the index, not a full 25 s scan.
            added = [f for f in new["forbidden"] if f not in built["forbidden"]]
            removed = [f for f in built["forbidden"] if f not in new["forbidden"]]
            gone = [r for r in built["roots"] if r not in new["roots"]]
            plugged = [r for r in new["roots"] if r not in built["roots"]]
            threading.Thread(target=self._update_forbidden,
                             args=(added + gone, removed + plugged, new, set(gone)),
                             daemon=True).start()
        else:
            self.refresh(max_age=0)

    def _update_forbidden(self, added, removed, scope, unplugged=()):
        """Forget newly forbidden folders (or unplugged disks), index newly allowed ones (or
        plugged disks); the rest stays as is."""
        # Walk the folders allowed again (and read their tags) before taking the lock: the
        # search needs it at every key press.
        fresh, walked = [], []
        cached = self.metacache.load()
        for folder in removed:
            if not os.path.isdir(folder) or self._forbidden(folder):
                continue
            root = self._root_of(folder)
            parent = os.path.dirname(folder)
            walked.append(folder)
            if folder != root:   # a disk itself has no row, only what it holds
                fresh.append((norm(os.path.basename(folder)),
                              norm(parent.replace(root, os.path.basename(root), 1)), "folder",
                              "", folder, parent.count("/") - root.count("/"), 1, tier_of(folder)))
            for name, dirs, kind, path, depth, isdir in self._walk(self.conf, [(root, folder)], walked):
                fresh.append((name, dirs, kind, self._meta_words(path, kind, isdir, cached),
                              path, depth, isdir, tier_of(path)))
        with self.lock:
            db = sqlite3.connect(DB, timeout=30)
            try:
                for folder in added:
                    # Everything under it leaves the index, the metadata cache and the watcher.
                    db.execute("DELETE FROM f WHERE path = ? OR substr(path, 1, ?) = ?",
                               (folder, len(folder) + 1, folder + "/"))
                    for path in [p for p in self.path_wd if p == folder or p.startswith(folder + "/")]:
                        self.libc.inotify_rm_watch(self.ifd, self.path_wd.pop(path))
                    self.live = {p: r for p, r in self.live.items()
                                 if not (p == folder or p.startswith(folder + "/"))}
                    if folder not in unplugged:   # a disk back later keeps its photo tags
                        self.metacache.forget(folder)
                for folder in [f for f in removed if f in walked]:
                    # A disk plugged back may still have rows from before: no duplicates.
                    db.execute("DELETE FROM f WHERE path = ? OR substr(path, 1, ?) = ?",
                               (folder, len(folder) + 1, folder + "/"))
                db.executemany("INSERT INTO f VALUES (?,?,?,?,?,?,?,?)", fresh)
                for w in walked:
                    self._add_watch(w)
                db.execute(TRIGRAM_SQL)
                db.execute("INSERT INTO t(t) VALUES('rebuild')")
                db.commit()
                BUILT_WITH.write_text(json.dumps(scope))
            finally:
                db.close()
        if removed:
            self._read_metadata()   # photos and music of the folder allowed again: read their tags

    def _allowed(self, path):
        """False for anything the current settings exclude, even if the index still holds it.
        The folder's answer is kept (hundreds of results share a few folders); emptied when
        the settings change."""
        if self.conf is not self._allowed_conf:
            self._allowed_conf, self._dir_ok = self.conf, {}
        parent, name = os.path.split(path)
        ok = self._dir_ok.get(parent)
        if ok is None:
            ok = self._dir_ok[parent] = self._allowed_uncached(parent)
        if not ok:
            return path in self.conf["roots"] and not self._forbidden(path)
        return not self._ignored(name) and path not in self.conf["forbidden"]

    def _allowed_uncached(self, path):
        if self._forbidden(path):
            return False
        root = self._root_of(path)
        if root not in self.conf["roots"]:
            return False
        rel = path[len(root):].strip("/")
        return not any(self._ignored(part) for part in rel.split("/") if part)

    def refresh(self, max_age=FULL_SCAN_EVERY):
        """Rebuild in the background if the index is older than max_age seconds."""
        if self.building:
            return
        age = time.time() - (DB.stat().st_mtime if DB.exists() else 0)
        if age < max_age:
            return
        self.building = True
        threading.Thread(target=self._build, daemon=True).start()

    def _build(self):
        try:
            os.nice(10)  # stay out of the way of whatever the user is doing
        except OSError:
            pass
        # One build at a time across processes (the service, a test, a second launch):
        # two builds writing the same temporary file once left a corrupt index.
        lock = open(DB.with_suffix(".lock"), "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            lock.close()
            self.building = False
            return
        try:
            started = time.time()
            self.conf = conf = settings.load()
            walked = []
            tmp = DB.with_suffix(".new")
            DB.parent.mkdir(parents=True, exist_ok=True)
            tmp.unlink(missing_ok=True)
            db = sqlite3.connect(tmp)
            db.execute("PRAGMA journal_mode=OFF")
            db.execute("PRAGMA synchronous=OFF")
            db.execute("CREATE VIRTUAL TABLE f USING fts5(name, dirs, kind, meta, path UNINDEXED, "
                       "depth UNINDEXED, isdir UNINDEXED, tier, prefix='2 3')")
            if conf["sources"].get("files", True):
                cached = self.metacache.load()
                rows = []
                for name, dirs, kind, path, depth, isdir in self._walk(conf, walked=walked):
                    rows.append((name, dirs, kind, self._meta_words(path, kind, isdir, cached),
                                 path, depth, isdir, tier_of(path)))
                    if len(rows) >= 20000:
                        db.executemany("INSERT INTO f VALUES (?,?,?,?,?,?,?,?)", rows)
                        rows.clear()
                db.executemany("INSERT INTO f VALUES (?,?,?,?,?,?,?,?)", rows)
            db.execute("INSERT INTO f(f) VALUES('optimize')")
            db.execute(TRIGRAM_SQL)
            db.execute("INSERT INTO t(t) VALUES('rebuild')")
            db.commit()
            db.close()
            with self.lock:
                # Companion files of the old index must not be read against the new one
                # (SQLite could mix them after a crash).
                for extra in ("-wal", "-shm"):
                    Path(str(DB) + extra).unlink(missing_ok=True)
                os.replace(tmp, DB)
                BUILT_WITH.write_text(json.dumps(self._scope(conf)))
                # Keep only what the watcher saw after this scan started.
                self.live = {p: r for p, r in self.live.items() if r[-1] >= started}
            self.built_at = time.time()
            self.no_tier = False
            for folder in conf["roots"] + walked:
                self._add_watch(folder)
            self._read_metadata()
        finally:
            self.building = False
            lock.close()

    def _ignored(self, name):
        patterns = self.conf["ignored"]
        return name.startswith(".") or any(
            fnmatch.fnmatch(name, p) if any(c in p for c in "*?[") else name == p for p in patterns)

    def allowed_path(self, path):
        """Under a searched disk and not in a forbidden folder (content results are checked
        against the current settings, not the ones the content index was built with)."""
        path = os.path.realpath(path)
        return not self._forbidden(path) and any(path == r or path.startswith(r + "/") for r in self.conf["roots"])

    def _forbidden(self, path):
        return any(path == f or path.startswith(f + "/") for f in self.conf["forbidden"])

    def _root_of(self, path):
        best = ""
        for r in self.conf["roots"]:
            if (path == r or path.startswith(r + "/")) and len(r) > len(best):
                best = r
        return best or os.path.dirname(path)

    def _walk(self, conf, starts=None, walked=None):
        """Yield index rows. starts: (root, folder) pairs; default = every root."""
        forbidden = conf["forbidden"]
        ignored = self._ignored
        seen = set()
        for root, start in (starts or [(r, r) for r in conf["roots"]]):
            if any(root == f or root.startswith(f + "/") for f in forbidden):
                continue
            base_depth = root.count("/")
            stack = [start]
            while stack:
                folder = stack.pop()
                try:
                    st = os.stat(folder)
                    key = (st.st_dev, st.st_ino)
                    if key in seen:          # bind mounts, links: index once
                        continue
                    seen.add(key)
                    entries = list(os.scandir(folder))
                    if walked is not None:
                        walked.append(folder)
                except OSError:
                    continue
                dirs_words = norm(folder.replace(root, os.path.basename(root), 1))
                depth = folder.count("/") - base_depth
                for e in entries:
                    if ignored(e.name):
                        continue
                    try:
                        is_dir = e.is_dir(follow_symlinks=False)
                    except OSError:
                        continue
                    if is_dir:
                        if any(e.path == f or e.path.startswith(f + "/") for f in forbidden):
                            continue
                        stack.append(e.path)
                        kind = "folder"
                    else:
                        ext = e.name.rsplit(".", 1)[-1].lower() if "." in e.name else ""
                        kind = EXT_KIND.get(ext, "")
                    yield (norm(e.name), dirs_words, kind, e.path, depth, 1 if is_dir else 0)

    # ---------- metadata ----------

    @staticmethod
    def _meta_words(path, kind, isdir, cached):
        """Words for the 'meta' column at scan time: the cached rich metadata if the file has
        not changed, else just its format and date (the worker reads the rest later)."""
        if isdir:
            return ""
        try:
            mtime = os.stat(path, follow_symlinks=False).st_mtime
        except OSError:
            return ""
        hit = cached.get(path)
        if hit and hit[0] == mtime:
            return norm(hit[1])
        ext = path.rsplit(".", 1)[-1].lower() if "." in os.path.basename(path) else ""
        return norm(f"{ext} {meta.date_words(mtime)}")

    def _read_metadata(self):
        """Read EXIF/XMP/tags of images and music not yet in the cache, then write them into the
        live index. Runs in the scan thread (low priority); searches keep working meanwhile."""
        cached = self.metacache.load()
        db = sqlite3.connect(DB, timeout=30)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            todo = []
            for rowid, path, kind in db.execute(
                    "SELECT rowid, path, kind FROM f WHERE kind IN ('image', 'audio')"):
                try:
                    mtime = os.path.getmtime(path)
                except OSError:
                    continue
                hit = cached.get(path)
                if not hit or hit[0] != mtime:
                    todo.append((rowid, path, kind, mtime))
            batch, updates = [], []
            for rowid, path, kind, mtime in todo:
                words = meta.extract(path, kind, mtime)
                batch.append((path, mtime, words))
                updates.append((norm(words), rowid))
                if len(batch) >= 500:
                    self.metacache.save(batch)
                    db.executemany("UPDATE f SET meta = ? WHERE rowid = ?", updates)
                    db.commit()
                    batch, updates = [], []
            if batch:
                self.metacache.save(batch)
                db.executemany("UPDATE f SET meta = ? WHERE rowid = ?", updates)
                db.commit()
        finally:
            db.close()

    # ---------- live watching ----------

    def _add_watch(self, folder):
        if folder in self.path_wd:
            return
        wd = self.libc.inotify_add_watch(self.ifd, os.fsencode(folder), WATCH_MASK)
        if wd >= 0:
            self.wd_path[wd] = folder
            self.path_wd[folder] = wd

    def _watch_loop(self):
        header = struct.calcsize("iIII")
        while True:
            try:
                data = os.read(self.ifd, 1 << 16)
            except OSError:
                time.sleep(1)
                continue
            pos = 0
            while pos + header <= len(data):
                wd, mask, _cookie, size = struct.unpack_from("iIII", data, pos)
                name = os.fsdecode(data[pos + header:pos + header + size].rstrip(b"\0"))
                pos += header + size
                if mask & IN_Q_OVERFLOW:
                    self.refresh(max_age=0)      # too many changes at once: rescan everything
                    continue
                if mask & IN_IGNORED:
                    folder = self.wd_path.pop(wd, None)
                    self.path_wd.pop(folder, None)
                    continue
                folder = self.wd_path.get(wd)
                if not folder or not name:
                    continue
                path = os.path.join(folder, name)
                try:
                    self._on_event(path, name, mask)
                except Exception:
                    pass   # a vanished file must never stop the watcher

    def _on_event(self, path, name, mask):
        if mask & (IN_DELETE | IN_MOVED_FROM):
            with self.lock:
                for p in [p for p in self.live if p == path or p.startswith(path + "/")]:
                    del self.live[p]
            return   # rows of the main index are checked for existence at search time
        if self._ignored(name) or self._forbidden(path):
            return
        root = self._root_of(path)
        parent = os.path.dirname(path)
        is_dir = bool(mask & IN_ISDIR)
        rows = []
        if is_dir:
            rows.append((norm(name), norm(parent.replace(root, os.path.basename(root), 1)), "folder",
                         path, parent.count("/") - root.count("/"), 1))
            # A folder moved or unpacked in: index (and watch) its content too.
            found = [path]
            rows += list(self._walk(self.conf, [(root, path)], found))
            for folder in found:
                self._add_watch(folder)
        else:
            ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
            rows.append((norm(name), norm(parent.replace(root, os.path.basename(root), 1)),
                         EXT_KIND.get(ext, ""), path, parent.count("/") - root.count("/"), 0))
        now = time.time()
        # Tags are read before taking the lock: a folder of thousands of photos moved in at
        # once must not freeze the search while they are read.
        ready = [(*r, norm(meta.extract(r[3], r[2], now) if r[2] in ("image", "audio") and not r[5] else ""), now)
                 for r in rows]
        with self.lock:
            for r in ready:
                self.live[r[3]] = r

    # ---------- searching ----------

    def _query(self, hard, kinds, synonyms, tier="mine", cols="{name dirs meta}", limit=400, exact=frozenset()):
        """Rows whose name or folders contain every word of `hard` (synonyms accepted).
        tier: "mine" (the user's files) or "prog" (inside games and programs), chosen in the
        SQL itself, before the 400 cut: programs' files can never push the user's own out."""
        if hard:
            parts = []
            for w in hard:
                alts = [w] + [stem(norm(s)) for s in synonyms.get(w, [])]
                parts.append("(" + " OR ".join(cols + (' : "%s"' if a in exact else ' : "%s"*') % a
                                               for a in alts if a) + ")")
            match = " AND ".join(parts)
        else:
            match = " OR ".join('kind : "%s"' % k for k in kinds)
        match = "(" + match + ") AND tier : " + tier
        self._last_match = match
        with self.lock:
            db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
            try:
                if self.no_tier:   # old index, being rebuilt: no split yet
                    match = match.rsplit(" AND tier : ", 1)[0]
                many = False
                if hard:
                    n = db.execute("SELECT count(*) FROM f WHERE f MATCH ?", (match,)).fetchone()[0]
                    self._counted = (match, n)   # reused by _count: same query, same index
                    many = n > RANK_AT_MOST
                rows = db.execute(
                    "SELECT name, dirs, kind, path, depth, isdir, meta FROM f WHERE f MATCH ? "
                    + ("" if many else "ORDER BY bm25(f, 10.0, 2.0, 1.0, 3.0) ") + "LIMIT ?",
                    (match, limit)).fetchall()
                if hard and len(rows) == limit and cols != "{name}":
                    # Cut at 400: the best by name may be past it (folders and metadata weigh in
                    # bm25). Add the 400 best whose name itself has every word.
                    name_match = match.replace("{name dirs meta} :", "{name} :")
                    have = {r[3] for r in rows}
                    rows += [r for r in db.execute(
                        "SELECT name, dirs, kind, path, depth, isdir, meta FROM f WHERE f MATCH ? "
                        "ORDER BY bm25(f, 10.0, 2.0, 1.0, 3.0) LIMIT 400", (name_match,)).fetchall()
                        if r[3] not in have]
            except sqlite3.OperationalError:
                rows = []
                retry = (not self.no_tier
                         and "tier" not in [c[1] for c in db.execute("PRAGMA table_info(f)")])
            else:
                retry = False
            finally:
                db.close()
            live = list(self.live.values())
        if retry:   # old index without the column: search it the old way (outside the lock)
            self.no_tier = True
            return self._query(hard, kinds, synonyms, tier, exact=exact)
        if self.no_tier and tier == "prog":
            return []
        seen = {r[3] for r in rows}
        for r in live:
            if r[3] in seen or (not self.no_tier and tier_of(r[3]) != tier):
                continue
            words = (r[0] + " " + r[1] + " " + r[6]).split()
            if hard and all(any(t.startswith(a) for t in words for a in [w] + synonyms.get(w, [])) for w in hard):
                rows.append(r[:7])
            elif not hard and r[2] in kinds:
                rows.append(r[:7])
        # Deleted since the scan, or excluded by settings changed since: gone at once.
        return [r for r in rows if os.path.lexists(r[3]) and self._allowed(r[3])]

    def _inner(self, hard, seen, tier="mine"):
        """Names holding every typed word *inside* a word ("shot" in Screenshot), for what
        the word-start search missed. Words of 3 letters or more only (3-letter pieces)."""
        if not hard or min(len(w) for w in hard) < 3:
            return []
        match = " AND ".join('"%s"' % w.replace('"', "") for w in hard)
        with self.lock:
            db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
            try:
                rows = db.execute(
                    "SELECT f.name, f.dirs, f.kind, f.path, f.depth, f.isdir, f.meta FROM t "
                    "JOIN f ON f.rowid = t.rowid WHERE t MATCH ? LIMIT 200", (match,)).fetchall()
            except sqlite3.OperationalError:
                rows = []   # index from before this feature, being completed in the background
            finally:
                db.close()
            live = list(self.live.values())
        rows += [r[:7] for r in live if all(w in r[0].replace(" ", "") for w in hard)]
        out, have = [], set(seen)
        for r in rows:
            if (r[3] not in have and (self.no_tier or tier_of(r[3]) == tier)
                    and os.path.lexists(r[3]) and self._allowed(r[3])):
                have.add(r[3])
                out.append(r)
        return out

    def _score(self, row, hard, kinds, synonyms):
        name, dirs, kind, path, depth, isdir = row[:6]
        meta_words = row[6].split() if len(row) > 6 and row[6] else []
        name_words = name.split()
        score = 0
        for w in hard:
            alts = [w] + [stem(norm(s)) for s in synonyms.get(w, [])]
            if any(a in name_words or a + "s" in name_words for a in alts):
                score += 40                 # whole word in the name
            elif any(a in meta_words for a in alts):
                score += 35                 # whole word the file says about itself (an artist)
            elif any(n.startswith(a) for n in name_words for a in alts):
                score += 30                 # start of a word in the name
            elif any(m.startswith(a) for m in meta_words for a in alts):
                score += 15                 # what the file says about itself (camera, world...)
            else:
                score += 10                 # only in a parent folder
        if hard and " ".join(hard) == " ".join(stem(n) for n in name_words):
            score += 30                     # the name is exactly what was typed
        if kind in kinds:
            score += 50                     # "photos": images before everything else
        return score - 3 * depth            # shallow places are the user's own

    def _personal(self, scored, hard):
        """Favour what the user made or used over imported material, from three hints:
        a name copied many times (assets pasted into every project), technical file types
        nobody opens by hand, and files the user opened or changed lately."""
        def copy_key(r):
            # Same name in a same-named folder (Assets/Common in seven projects) = copies.
            # Same name in different folders (Images/X/Graphics, Images/Y/Graphics) = distinct.
            return (r[0], r[5], os.path.basename(os.path.dirname(r[3])).lower())
        counts = {}
        for _s, r in scored:
            counts[copy_key(r)] = counts.get(copy_key(r), 0) + 1
        opened = recently_opened()
        now = time.time()
        out, shown = [], set()
        for score, r in scored:
            name, path, isdir = r[0], r[3], r[5]
            key = copy_key(r)
            if counts[key] >= 3:
                if key in shown:
                    continue                    # one line per copied item, not seven
                shown.add(key)
                score -= 30
            if TECH_DIRS & set(path.split("/")):
                score -= 40                     # installed programs and games, not the user's files
            ext = path.rsplit(".", 1)[-1].lower() if "." in os.path.basename(path) else ""
            if not isdir and ext in TECH_EXT:
                score -= 40
            seen = opened.get(path, 0)
            try:
                changed = os.path.getmtime(path)
            except OSError:
                changed = 0
            # Use counts only when the name itself matches: a recent file that merely sits in
            # a matching folder must not jump over what was actually asked for.
            in_name = not hard or any(n.startswith(w) for w in hard for n in name.split())
            weight = 1.0 if in_name else 0.3
            if now - seen < 90 * 86400:
                score += 30 * weight            # opened by the user in the last 3 months
            if now - changed < 30 * 86400:
                score += 15 * weight            # changed in the last month
            out.append((score, r))
        return out

    def _vocabulary(self):
        """Every word of the index, for typo correction; reloaded after each rebuild."""
        try:
            stamp = DB.stat().st_mtime
        except OSError:
            return {}, []
        if getattr(self, "_voc_stamp", None) != stamp:
            db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
            try:
                db.execute("CREATE VIRTUAL TABLE temp.v USING fts5vocab(main, f, row)")
                rows = db.execute("SELECT term, doc FROM temp.v").fetchall()
            finally:
                db.close()
            by_letter = {}
            for term, doc in rows:
                if len(term) >= 3 and not term.isdigit():
                    by_letter.setdefault(term[0], []).append((term, doc))
            self._voc = (by_letter, sorted(t for t, _ in rows))
            self._voc_stamp = stamp
        return self._voc

    def _corrected(self, words, typed):
        """Same words with likely typos fixed; None if nothing needed fixing. The guess starts
        from the word as typed, not its plural-stripped form (firfox, not firfo)."""
        by_letter, terms = self._vocabulary()
        originals = {stem(t): t for t in typed}
        out, changed = [], False
        for w in words:
            i = bisect.bisect_left(terms, w)
            if i < len(terms) and terms[i].startswith(w):   # exists as typed (or as a prefix)
                out.append(w)
                continue
            fix = typo.correct(originals.get(w, w), by_letter.get(w[0], []))
            out.append(fix or w)
            changed |= bool(fix)
        return out if changed else None

    def search(self, query, limit=12, _as_names=False, prog_limit=4):
        """limit / prog_limit: rows shown for the user's files / for game and program files ("See
        the N others" raises them). Each row of a cut section carries "more": how many more
        rows can be shown."""
        self._counted = None   # a count is reused within one search only
        try:
            out = self._search(query, limit, _as_names)
            if _as_names:
                return out
            return out + self._programs(query, out, prog_limit)
        except sqlite3.OperationalError:
            return []   # passing: locked, or being replaced
        except sqlite3.DatabaseError:
            self._repair()   # damaged file (crash, full disk): rebuilt, never a dead search
            return []

    def _repair(self):
        if self.building:
            return
        print("files index: damaged, rebuilding", flush=True)
        with self.lock:
            for extra in ("", "-wal", "-shm"):
                Path(str(DB) + extra).unlink(missing_ok=True)
        self.refresh(max_age=0)

    def _programs(self, query, mine, show=4):
        """Files inside games and programs: a short section of its own, after the user's
        files, with the total ("4 of 1193"). Nothing hidden, nothing in the way."""
        conf = self.conf
        synonyms = {stem(norm(k)): [norm(v) for v in (vs if isinstance(vs, list) else [vs])]
                    for k, vs in conf.get("synonyms", {}).items()}
        words = [stem(w) for w in norm(query).split()]
        if any(w in FINAL_WORDS or w in RECENT_WORDS for w in words) or self.no_tier or not DB.exists():
            return []   # "final", "recent": about the user's own files
        words = [w for w in words if w not in FILLER_WORDS]
        hard = [w for w in words if w not in CONCEPT_STEMS]
        kinds = {CONCEPT_STEMS[w] for w in words if w in CONCEPT_STEMS}
        if not (hard or kinds) or (hard and max(len(w) for w in hard) < 2):
            return []
        # By name only: a game file that matches only by its folder or its date has nothing
        # to do in 4 lines, and ranking every program file was the slow part (2026: 250 ms).
        rows = self._query(hard, kinds, synonyms, "prog", cols="{name}", limit=100,
                           exact=glued_singles(query))
        match = self._last_match
        rows += self._inner(hard, {r[3] for r in rows}, "prog")
        if not rows:
            return []
        total = len(rows) if len(rows) < 100 else self._count(match)
        scored = sorted(((self._score(r, hard, kinds, synonyms), r) for r in rows),
                        key=lambda t: (-t[0], -t[1][5], len(t[1][3])))
        have = {m["path"] for m in mine}
        rest = [self._result(r, "", program=True) for _s, r in scored if r[3] not in have]
        shown = rest[:show]
        section = tr("In games and programs") + "|" + tr("{n} of {total}", n=len(shown), total=number(max(total, len(shown))))
        return [dict(x, section=section, more=len(rest) - len(shown), left=max(total, len(rest)) - len(shown))
                for x in shown]

    def _count(self, match):
        """How many index rows match (cheap: no ranking)."""
        counted = getattr(self, "_counted", None)
        if counted and counted[0] == match:
            return counted[1]
        with self.lock:
            db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
            try:
                return db.execute("SELECT count(*) FROM f WHERE f MATCH ?", (match,)).fetchone()[0]
            except sqlite3.OperationalError:
                return 0
            finally:
                db.close()

    def _result(self, r, section, guess=False, program=False):
        home = str(Path.home())
        kind, path, isdir = r[2], r[3], r[5]
        where = os.path.dirname(path).replace(home, "~", 1)
        for media in settings.MEDIA:
            where = where.removeprefix(media)
        return {
            "path": path,
            "name": os.path.basename(path),
            # Short, readable location: ~/Images, DISK/Projects/Website...
            "where": where,
            "dir": bool(isdir),
            "kind": kind,
            "section": section,
            "guess": guess,         # not what was typed: a typo read otherwise, a word left out
            "program": program,
        }

    def _search(self, query, limit=12, _as_names=False):
        """Returns result dicts; each carries a 'section' title, honest about what it is.
        _as_names: every word is looked for in names, none read as a file type or an intent."""
        conf = self.conf
        synonyms = {stem(norm(k)): [norm(v) for v in (vs if isinstance(vs, list) else [vs])]
                    for k, vs in conf.get("synonyms", {}).items()}
        words = [stem(w) for w in norm(query).split()]
        typed = list(words)
        intent = None
        # "final", or "last version": the one approved file. "recent" alone: a list.
        if any(w in FINAL_WORDS for w in words) or ("version" in words and any(w in RECENT_WORDS for w in words)):
            intent = "final"
        elif any(w in RECENT_WORDS for w in words):
            intent = "recent"
        words = [w for w in words if w not in FINAL_WORDS and w not in RECENT_WORDS and w not in FILLER_WORDS]
        if _as_names or not words:
            # Only intent words ("final", "new", "version"): look for them in names, they exist.
            words, intent = typed, None
        hard = [w for w in words if _as_names or w not in CONCEPT_STEMS]
        kinds = set() if _as_names else {CONCEPT_STEMS[w] for w in words if w in CONCEPT_STEMS}
        # Only type words ("music", "images"): what is *named* so comes first (~/Music),
        # then every file of that type, under its own title.
        by_name = self.search(query, 6, _as_names=True) if (not _as_names and not hard and kinds
                                                         and intent is None) else []
        if not (hard or kinds) or (hard and max(len(w) for w in hard) < 2) or not DB.exists():
            return []

        exact = glued_singles(query)
        rows = self._query(hard, kinds, synonyms, exact=exact)
        cut, main_match = len(rows) >= 400, self._last_match
        # Typed words found inside names: as exact as the rest, listed after word starts.
        inner = self._inner(hard, {r[3] for r in rows})
        inner_paths = {r[3] for r in inner}
        rows += inner
        partial = fixed = False
        if not rows and hard:
            # Nothing as typed: try with typos fixed, and say so.
            corrected = self._corrected(hard, norm(query).split())
            if corrected:
                rows = self._query(corrected, kinds, synonyms, exact=exact)
                if rows:
                    hard, fixed = corrected, True
        if not rows and len(hard) >= 2:
            # Nothing has every word: show what has all words but one, labelled as such.
            for skip in sorted(range(len(hard)), key=lambda i: len(hard[i])):
                rest = [w for i, w in enumerate(hard) if i != skip]
                if max(len(w) for w in rest) >= 3:
                    rows = self._query(rest, kinds, synonyms, exact=exact)
                    if rows:
                        hard, partial = rest, True
                        break
        if not rows:
            return by_name

        scored = [(self._score(r, hard, kinds, synonyms) - (1000 if r[3] in inner_paths else 0), r)
                  for r in rows]
        scored = self._personal(scored, hard)
        if self.choices:   # files the user picked before for this very query
            scored = [(sc + self.choices.boost(query, "file:" + r[3]), r) for sc, r in scored]
        section = (tr("Partial matches") if partial
                   else tr("Read as “{words}”", words=" ".join(hard)) if fixed else tr("Files and folders"))
        guess = partial or fixed

        if intent == "recent":
            # Most recently modified or opened first; relevance only breaks ties.
            opened = recently_opened()
            def touched(r):
                try:
                    return max(os.path.getmtime(r[3]), opened.get(r[3], 0))
                except OSError:
                    return 0
            scored.sort(key=lambda t: (-touched(t[1]), -t[0]))
            section = tr("Most recent")
        elif intent == "final":
            files = [t for t in scored if not t[1][5]]
            marked = [t for t in files if is_validated(t[1][3])]
            named = [t for t in files if FINAL_NAME.search(t[1][0])]
            if marked:
                pick, section = marked, tr("Approved version")
            elif named:
                pick, section = named, tr("Named as the final version")
            else:
                pick, section = files, tr("No version marked as approved: the most recent one")
            if not pick:
                return []
            pick.sort(key=lambda t: -os.path.getmtime(t[1][3]))
            best = pick[0][1][3]
            # One visual: the chosen file plus its twins in other formats (logo.svg + logo.png).
            stem_path = os.path.splitext(best)[0]
            scored = [t for t in files if os.path.splitext(t[1][3])[0] == stem_path]
            scored.sort(key=lambda t: t[1][3] != best)
        else:
            scored.sort(key=lambda t: (-t[0], -t[1][5], len(t[1][3])))

        cut_list = intent is None and not guess and len(scored) > limit and not by_name and not _as_names
        if cut_list:
            # "12 of 179" beside the title: more exists than is shown.
            total = len(scored) if not cut else self._count(main_match) + len(inner)
            section += "|" + tr("{n} of {total}", n=limit, total=number(max(total, len(scored))))
        out = [self._result(r, section, guess) for _score, r in scored[:limit]]
        if cut_list:
            # more: rows ready to show; left: how many exist beyond the shown ones.
            left = max(total, len(scored)) - limit
            out = [dict(r, more=len(scored) - limit, left=left) for r in out]
        if by_name:
            label = tr(" and ").join(tr(KIND_LABELS.get(k, k)) for k in sorted(kinds))
            seen = {r["path"] for r in by_name}
            out = by_name + [dict(r, section=tr("All: {kinds}", kinds=label)) for r in out if r["path"] not in seen]
        return out


KIND_LABELS = {"image": "images", "video": "videos", "audio": "sounds and music", "document": "documents",
               "archive": "archives", "folder": "folders"}


# ---------- intent helpers ----------

# Words that say *which* version, not *what*: never searched in names (stemmed forms).
RECENT_WORDS = mine({"fr": {"recent", "recente", "dernier", "derniere", "latest", "last", "nouveau", "nouvelle",
                            "new", "newest", "actuel", "actuelle"},
                     "en": {"recent", "latest", "last", "newest"}})      # not "new": New York
FINAL_WORDS = mine({"fr": {"final", "finale", "valide", "validee", "definitif", "definitive", "officiel",
                           "officielle", "approuve", "approuvee"},
                    "en": {"final", "approved", "validated", "definitive", "official"}})
FILLER_WORDS = mine({"fr": {"version", "la", "le", "les", "de", "du", "des", "mon", "ma", "mes", "the", "of", "my"},
                     "en": {"version", "the", "of", "my", "a", "an"}})
CONCEPT_STEMS = {stem(w): k for w, k in CONCEPTS.items()}
FINAL_NAME = re.compile(r"\b(final|finale|valide|validee|definitif|def|ok|officiel|approved|validated|official)\b")
# File types made for programs, not people (game engines, builds, caches).
TECH_EXT = set("meta mat prefab asset controller anim overrideController physicMaterial shader "
               "shadergraph cginc hlsl compute dll so o a pyc class lock import cache tmp bak "
               "unity3d assetbundle uasset umap pdb".lower().split())
TECH_DIRS = {"steamapps", "SteamLibrary", "Program Files", "Program Files (x86)", "Windows",
             "AppData", "ProgramData", "$WINDOWS.~BT"}
# Where games and programs keep their own files (not the user's work), by folder.
PROGRAM_DIRS = TECH_DIRS | {"node_modules", "site-packages", "dist-packages", "__pycache__", "Lutris",
                            "android-sdk", "android-ndk"}   # SDKs: thousands of tiny icons
PROGRAM_PREFIXES = tuple(str(Path.home()) + p for p in
                         ("/Unity/Hub/", "/Android/Sdk/", "/go/pkg/", "/.local/share/Steam/", "/.steam/"))
# Inside a Unity project (a folder holding ProjectSettings), these are Unity's, not the user's.
# Its Assets/ folder is the user's work and stays with the user's files.
UNITY_INTERNAL = {"Library", "Packages", "Temp", "Logs", "obj"}
_unity_project = {}


def tier_of(path):
    """ "prog" for a file inside a game or a program, "mine" for everything else."""
    if path.startswith(PROGRAM_PREFIXES):
        return "prog"
    parts = path.split("/")
    if PROGRAM_DIRS.intersection(parts):
        return "prog"
    for i, part in enumerate(parts):
        if part in UNITY_INTERNAL and i > 1:
            project = "/".join(parts[:i])
            if project not in _unity_project:
                _unity_project[project] = os.path.isdir(project + "/ProjectSettings")
            if _unity_project[project]:
                return "prog"
    return "mine"


TAG_ATTR = "user.xdg.tags"   # where Dolphin (KFileMetaData) keeps file tags


def is_validated(path):
    try:
        tags = os.getxattr(path, TAG_ATTR).decode("utf-8", "ignore")
    except OSError:
        return False
    return any(stem(norm(t)) in FINAL_WORDS for t in tags.split(","))


_opened_cache = (0.0, {})


def _gtk_recent():
    found = {}
    try:
        for mark in ElementTree.parse(Path.home() / ".local/share/recently-used.xbel").iter("bookmark"):
            href = mark.get("href", "")
            if href.startswith("file://"):
                found[unquote(href[7:])] = datetime.fromisoformat(mark.get("visited")).timestamp()
    except (OSError, ElementTree.ParseError, TypeError, ValueError):
        pass
    return found


def recently_opened():
    """path -> last time the desktop saw it opened: KDE's database, or the list GTK programs
    keep on the other desktops. Local files only."""
    global _opened_cache
    if time.time() - _opened_cache[0] < 30:
        return _opened_cache[1]
    found = {}
    dbfile = Path.home() / ".local/share/kactivitymanagerd/resources/database"
    try:
        if not dbfile.exists():
            found = _gtk_recent()
        db = sqlite3.connect(f"file:{dbfile}?mode=ro", uri=True)
        for res, when in db.execute("SELECT targettedResource, lastUpdate FROM ResourceScoreCache"):
            res = res[7:] if res.startswith("file://") else res
            found[res] = max(found.get(res, 0), when or 0)
        db.close()
    except sqlite3.Error:
        pass
    _opened_cache = (time.time(), found)
    return found
