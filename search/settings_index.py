# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Pages of the desktop's settings for the search (desktop.py lists them).

Rules:
1. Technical pages (KDE's Info Center: Vulkan, OpenGL, network interfaces...) are found by their
   name only, typed from its start or inside a word ("vulkan", "gl").
2. A name or description can be typed half-way ("blue" -> Bluetooth); a hidden keyword must
   be typed whole ("logo" no longer reaches "logout"). Keyword-only matches come after name
   matches ("weak").
3. Everyday words (settings_words.json, by language) lead to the right page ("wallpaper", "ecran").
4. An everyday word, or whole words of the name ("reseau" -> "Wifi & Réseaux"), puts the page
   before the files ("front"), FRONT pages at most. Technical pages never.
"""
import json
import re
import unicodedata
from pathlib import Path

import desktop
from lang import mine

FRONT = 3
SMALL = mine({"fr": {"de", "des", "du", "la", "le", "les", "et", "en", "par", "un", "une"},
              "en": {"the", "and", "for", "with", "your"}})     # never enough alone
DAILY = Path(__file__).resolve().with_name("settings_words.json")


def norm(text):
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", text))


def _load():
    return [p | {"n_name": norm(p["name"]), "n_desc": norm(p["desc"]),
                 "n_keys": set(norm(p["keys"].replace(",", " ").replace(";", " ")).split())}
            for p in desktop.settings_pages()]


_pages = None


def ids():
    """Every page's id."""
    global _pages
    if _pages is None:
        _pages = _load()
    return {p["id"] for p in _pages}


def _daily():
    try:
        data = json.loads(DAILY.read_text())
    except (OSError, ValueError):
        return {}
    return {norm(k): v for k, v in mine({"en": {}} | data).items()}


def _whole(word, name_words):
    """Typed whole, or nearly (a plural): "reseau" for "reseaux"."""
    return any(x.startswith(word) and len(word) >= 0.75 * len(x) or word == x + "s" for x in name_words)


def search(query, limit=6):
    """[{id, name, desc, icon, strong, front}] ; strong = found by name, description or everyday
    word; front = shown before the files."""
    ids()           # reads the pages the first time
    q = norm(query)
    words = q.split()
    if not words:
        return []
    daily = _daily()
    picked = set(daily.get(q, []))   # the whole text: "fond d'écran" is not "écran"
    out = []
    for p in _pages:
        name_words = p["n_name"].split()
        if p["technical"]:
            # Rule 1: technical pages by their name only, from its start or inside a word.
            squeezed = p["n_name"].replace(" ", "")
            if all(w in squeezed for w in words):
                out.append((0, p, True))
            continue
        if p["id"] in picked:
            out.append((0, p, True))
        elif all(any(x.startswith(w) for x in name_words) for w in words):
            out.append((1, p, True))
        elif all(any(x.startswith(w) for x in p["n_desc"].split()) for w in words):
            out.append((2, p, True))
        elif all(w in p["n_keys"] for w in words):
            out.append((3, p, False))   # rule 2: whole hidden keyword only, listed later
    telling = any(len(w) > 2 and w not in SMALL for w in words)
    front = {p["id"] for _, p, _ in out if not p["technical"]
             and (p["id"] in picked or telling and all(_whole(w, p["n_name"].split()) for w in words))}
    out.sort(key=lambda t: (t[1]["id"] not in front, t[0], t[1]["name"]))
    return [{"id": p["id"], "name": p["name"], "desc": p["desc"], "icon": p["icon"], "strong": strong,
             "front": i < FRONT and p["id"] in front}
            for i, (_, p, strong) in enumerate(out[:limit])]
