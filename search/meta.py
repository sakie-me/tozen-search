# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""What a file says about itself, without reading its content: turned into plain search words.

Images: camera (EXIF Make/Model), software (EXIF Software, XMP CreatorTool, PNG text),
capture date, orientation, title/description/keywords (XMP), and the VRChat world name that
VRChat writes in its photos. Audio: title, artist, album, genre (tags). Every file: format
(extension), year and month of its date, the month in the user's language.

Results are cached in ~/.cache/tozen/meta.fr.db (one per language) by path + modification time, so each file is
read once; only new or changed files are read again."""
import re
import sqlite3
import time
from pathlib import Path

from lang import CODE, mine

CACHE = Path.home() / f".cache/tozen/meta.{CODE}.db"
MONTHS = mine({"fr": ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
                      "septembre", "octobre", "novembre", "decembre"],
               "en": ["january", "february", "march", "april", "may", "june", "july", "august",
                      "september", "october", "november", "december"]})
TALL, WIDE, SQUARE = mine({"fr": ("portrait", "paysage", "carre"), "en": ("portrait", "landscape", "square")})
XMP_FIELDS = re.compile(
    r"<(xmp:CreatorTool|vrc:WorldDisplayName|dc:title|dc:description|dc:subject|photoshop:Headline"
    r"|xmp:Label|Iptc4xmpCore:Location|photoshop:City|photoshop:Country)>(.*?)</\1>", re.S)
TAG_TEXT = re.compile(r"<[^>]+>")


def date_words(epoch):
    t = time.localtime(epoch)
    return f"{t.tm_year} {MONTHS[t.tm_mon - 1]}"


def image_words(path):
    from PIL import ExifTags, Image   # imported lazily: only the metadata worker needs it
    words = []
    taken = None
    with Image.open(path) as im:
        w, h = im.size
        words.append(TALL if h > w * 1.05 else WIDE if w > h * 1.05 else SQUARE)
        exif = im.getexif()
        tags = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
        for key in ("Make", "Model", "Software", "Artist", "ImageDescription"):
            if isinstance(tags.get(key), str):
                words.append(tags[key])
        sub = exif.get_ifd(0x8769)
        stamp = sub.get(0x9003) or tags.get("DateTime")          # DateTimeOriginal
        if isinstance(stamp, str) and len(stamp) >= 10:
            try:
                taken = time.mktime(time.strptime(stamp[:19], "%Y:%m:%d %H:%M:%S"))
            except ValueError:
                pass
        info = im.info or {}
        xmp = info.get("XML:com.adobe.xmp") or info.get("xmp") or ""
        if isinstance(xmp, bytes):
            xmp = xmp.decode("utf-8", "ignore")
        for _tag, value in XMP_FIELDS.findall(xmp):
            words.append(TAG_TEXT.sub(" ", value))
        m = re.search(r"<xmp:CreateDate>(\d{4})-(\d\d)-(\d\d)", xmp)
        if m and not taken:
            taken = time.mktime((int(m[1]), int(m[2]), int(m[3]), 12, 0, 0, 0, 0, -1))
        for key in ("Software", "Title", "Description", "Author", "Comment"):   # PNG text chunks
            if isinstance(info.get(key), str):
                words.append(info[key][:200])
    return words, taken


def audio_words(path):
    import mutagen
    f = mutagen.File(path, easy=True)
    if not f or not f.tags:
        return []
    out = []
    for key in ("title", "artist", "albumartist", "album", "genre"):
        for v in f.tags.get(key, [])[:2]:
            out.append(str(v)[:120])
    return out


def extract(path, kind, mtime):
    """Search words for one file. Never raises: a broken file simply says less."""
    words, taken = [], None
    ext = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    try:
        if kind == "image":
            words, taken = image_words(path)
        elif kind == "audio":
            words = audio_words(path)
    except Exception:
        pass
    words.append(ext)
    words.append(date_words(taken or mtime))
    return " ".join(w for w in words if w)


class MetaCache:
    def __init__(self):
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(CACHE)
        db.execute("CREATE TABLE IF NOT EXISTS meta (path TEXT PRIMARY KEY, mtime REAL, words TEXT)")
        db.commit()
        db.close()

    def load(self):
        db = sqlite3.connect(f"file:{CACHE}?mode=ro", uri=True)
        try:
            return {p: (m, w) for p, m, w in db.execute("SELECT path, mtime, words FROM meta")}
        finally:
            db.close()

    def forget(self, folder):
        db = sqlite3.connect(CACHE)
        db.execute("DELETE FROM meta WHERE path = ? OR substr(path, 1, ?) = ?",
                   (folder, len(folder) + 1, folder + "/"))
        db.commit()
        db.close()

    def save(self, rows):
        db = sqlite3.connect(CACHE)
        db.executemany("INSERT OR REPLACE INTO meta VALUES (?,?,?)", rows)
        db.commit()
        db.close()
