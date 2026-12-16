# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""User settings of the Tozen search: ~/.config/tozen/search.json, written by the
settings window. Sources can be switched off; forbidden folders are never read."""
import json
import os
from pathlib import Path

PATH = Path.home() / ".config/tozen/search.json"
# Where removable disks appear: /run/media/<user> on most systems, /media/<user> on Debian and Ubuntu.
MEDIA = tuple(f"{base}/{os.environ.get('USER', '')}/" for base in ("/run/media", "/media"))
DEFAULT_SOURCES = {"apps": True, "windows": True, "settings": True, "files": True,
                   "tabs": True, "bookmarks": True,
                   "content": True,   # text inside files (Recoll), see content_index.py
                   # Off by default: for most people, their browsing history is too personal to
                   # show up in a search box. Can be turned on in the settings.
                   "history": False,
                   # Private browsing windows: never shown by default, a hidden option for those
                   # who want them. (Private tabs are not in the files the search reads.)
                   "private": False,
                   # Text inside scanned PDFs (no text layer): a worked document, its text matters.
                   "ocr_pdf": True,
                   # Text inside images: off, screenshots full of text would flood every search.
                   # On, only in the folders the user picks (ocr_images_folders).
                   "ocr_images": False}


def load():
    try:
        conf = json.loads(PATH.read_text())
    except (OSError, ValueError):
        conf = {}
    sources = {**DEFAULT_SOURCES, **conf.get("sources", {})}
    return {
        "sources": sources,
        "roots": roots(conf.get("disks", "all")),
        "forbidden": [os.path.realpath(os.path.expanduser(p)) for p in conf.get("forbidden", [])],
        "ignored": list(conf.get("ignored_names", [])),
        "synonyms": dict(conf.get("synonyms", {})),
        # Text inside images is read only in these folders, chosen when the option is turned
        # on: a whole disk of images can keep the PC busy for hours.
        "ocr_folders": [os.path.realpath(os.path.expanduser(p)) for p in conf.get("ocr_images_folders", [])],
    }


def roots(value):
    """'all' = home + every disk mounted for this user (MEDIA folders, /mnt)."""
    if isinstance(value, list):
        return [os.path.realpath(os.path.expanduser(p)) for p in value]
    found = [str(Path.home())]
    bases = (*MEDIA, "/mnt/")
    # Read the mount table instead of touching the folders: an auto-mount point of an
    # unplugged disk (autofs) blocks ~15 s when listed.
    mounted = {}
    try:
        with open("/proc/self/mounts") as table:
            for line in table:
                _dev, target, fstype = line.split()[:3]
                target = target.replace("\\040", " ")
                mounted.setdefault(target, set()).add(fstype)
    except OSError:
        pass
    for target, types in sorted(mounted.items()):
        # Direct children of these folders that hold a real (not autofs) mount.
        if os.path.dirname(target) + "/" in bases and types - {"autofs"} and os.access(target, os.R_OK):
            found.append(target)
    return found
