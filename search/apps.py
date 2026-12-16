# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""App index for the Tozen search: matches the app name, its generic name and its
function words (app_words.json, by language). Deliberately ignores the hidden Keywords and
MimeType fields, which are what made "map" return CMake."""
import json
import unicodedata
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio  # noqa: E402

import bubble  # noqa: E402
import settings_index  # noqa: E402
import typo  # noqa: E402
from lang import mine  # noqa: E402

FUNCTIONS = Path(__file__).with_name("app_words.json")
# How often each app was launched from the search: frequent apps rank higher.
USAGE = Path.home() / ".local/share/tozen/usage.json"


def load_usage():
    try:
        return json.loads(USAGE.read_text())
    except (OSError, ValueError):
        return {}


def norm(text):
    """Lowercase, no accents: 'Éditeur' -> 'editeur'."""
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def words(text):
    return [w for w in "".join(c if c.isalnum() else " " for c in norm(text)).split() if w]


class AppIndex:
    def __init__(self):
        self.apps = []
        self.usage = {}
        self.choices = None

    def reload(self):
        conf = json.loads(FUNCTIONS.read_text())
        by_cat, by_app = mine(conf)["categories"], mine(conf)["apps"]
        hidden = set(conf.get("hidden", []))
        self.usage = load_usage()
        pages = settings_index.ids()        # some desktops list their settings pages as apps too
        apps = []
        for info in Gio.AppInfo.get_all():
            if not info.should_show():
                continue
            app_id = info.get_id() or ""
            if app_id in hidden or app_id.removesuffix(".desktop") in pages:
                continue
            cats = [c for c in (info.get_categories() or "").split(";") if c]
            tags = set()
            for c in cats:
                tags.update(words(by_cat.get(c, "")))
            tags.update(words(by_app.get(app_id, "")))
            icon = info.get_icon()
            apps.append({
                "id": app_id,
                "name": info.get_name() or app_id,
                "generic": info.get_generic_name() or "",
                "icon": icon.to_string() if icon else "application-x-executable",
                "nameWords": words(info.get_name()),
                "genericWords": words(info.get_generic_name()),
                "tags": sorted(tags),
            })
        self.apps = apps

    def search(self, query, limit=8):
        q = words(query)
        if not q:
            return []
        # Exact first; typo-tolerant only if nothing matches as typed.
        return self._search(query, q, limit, fuzzy=False) or self._search(query, q, limit, fuzzy=True)

    def _search(self, query, q, limit, fuzzy):
        """fuzzy: typo-tolerant pass. Its results carry "fixed", the words read instead of the
        typed ones ("graphisme" for "graphics"), so the search can label them as a guess."""
        def hit(w, candidates):
            for x in candidates:
                if (typo.close(w, x) is not None) if fuzzy else x.startswith(w):
                    fixes[w] = x
                    return True
            return False
        scored = []
        for a in self.apps:
            full = norm(a["name"])
            fixes = {}
            inner = False
            score = 0
            # Every query word must match somewhere, at the start of a word.
            for w in q:
                if not fuzzy and full.startswith(w):
                    s = 100
                elif hit(w, a["nameWords"]):
                    s = 80
                elif hit(w, a["genericWords"]):
                    s = 60
                elif hit(w, a["tags"]):
                    s = 50
                elif not fuzzy and len(w) >= 3 and w in full.replace(" ", ""):
                    s = 30      # inside the name ("torrent" in qBittorrent): after word starts
                    inner = True
                else:
                    s = 0
                if s == 0:
                    break
                score += s
            else:
                # Up to +60 for apps used often (enough to beat a mere name match).
                score += min(60, 30 * self.usage.get(a["id"], 0))
                if self.choices:   # what the user picked before for this very query
                    score += self.choices.boost(query, "app:" + a["id"])
                fixed = " ".join(fixes.get(w, w) for w in q) if fuzzy else ""
                scored.append((score, a["name"].lower(), a, fixed, inner))
        scored.sort(key=lambda t: (-t[0], t[1]))
        # inner: matched only inside a word; listed after the other exact results.
        return [{"id": a["id"], "name": a["name"], "generic": a["generic"], "icon": a["icon"],
                 "fixed": fixed, "inner": inner}
                for _, _, a, fixed, inner in scored[:limit]]

    def forget_launch(self, app_id):
        """Undo the launch count of a pick the user corrected right away."""
        if self.usage.get(app_id, 0) > 0:
            self.usage[app_id] -= 1
            if not self.usage[app_id]:
                del self.usage[app_id]
            USAGE.write_text(json.dumps(self.usage))

    def launch(self, app_id, run=True):
        self.usage[app_id] = self.usage.get(app_id, 0) + 1
        USAGE.parent.mkdir(parents=True, exist_ok=True)
        USAGE.write_text(json.dumps(self.usage))
        if not run:
            return
        bubble.launch("app", app_id)   # outside the network-less bubble, see bubble.py
