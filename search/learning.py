# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""What the user picks for what they type. If "kon" keeps ending on the 2nd result (Konsole)
and not the 1st (Konqueror), Konsole moves to the top for "kon", and for "ko" / "kons".
Stored locally in ~/.local/share/tozen/choices.json; nothing leaves the machine."""
import json
import time
import unicodedata
from pathlib import Path

PATH = Path.home() / ".local/share/tozen/choices.json"
PER_PICK = 45      # two picks beat a close rival; one stray Enter does not reorder everything
MAX_BOOST = 180
CORRECTION_WINDOW = 90   # seconds: a different pick for the same query this soon = the first was a mistake


def key(query):
    text = unicodedata.normalize("NFKD", query or "")
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return " ".join(text.split())


class Choices:
    def __init__(self):
        self.data = {}
        self.load()

    def load(self):
        try:
            self.data = json.loads(PATH.read_text())
        except (OSError, ValueError):
            self.data = {}

    def remember(self, query, target):
        q = key(query)
        if len(q) < 2 or not target:
            return []
        now = time.time()
        slips = []
        # Quick correction: "kon" + Enter opened Konqueror, then "kon" + arrow + Enter opened
        # Konsole a few seconds later. The first pick was a slip: take it back.
        for stored, picks in self.data.items():
            if not (stored.startswith(q) or q.startswith(stored)):
                continue
            for other, (count, when) in list(picks.items()):
                if other != target and now - when < CORRECTION_WINDOW:
                    slips.append(other)
                    if count <= 1:
                        del picks[other]
                    else:
                        picks[other] = (count - 1, when)
        self.data = {k: v for k, v in self.data.items() if v}
        picks = self.data.setdefault(q, {})
        count, _ = picks.get(target, (0, 0))
        picks[target] = (count + 1, now)
        PATH.parent.mkdir(parents=True, exist_ok=True)
        PATH.write_text(json.dumps(self.data, ensure_ascii=False))
        return slips

    def boost(self, query, target):
        """Bonus for `target` from picks made on this query or a close one ("ko", "kon", "kons")."""
        q = key(query)
        if len(q) < 2:
            return 0
        total = 0
        for stored, picks in self.data.items():
            if target in picks and (stored.startswith(q) or q.startswith(stored)):
                total += PER_PICK * picks[target][0]
        return min(total, MAX_BOOST)


class Shortcuts:
    """Keyboard shortcuts already used at least once. The search announces the others at its
    bottom until their first use, then never again."""
    PATH = PATH.with_name("shortcuts.json")
    ALL = ("reveal", "close", "quit")

    def __init__(self):
        try:
            used = json.loads(self.PATH.read_text())
        except (OSError, ValueError):
            used = []
        self.used = {k for k in used if k in self.ALL} if isinstance(used, list) else set()

    def unused(self):
        return [k for k in self.ALL if k not in self.used]

    def use(self, name):
        """True if this was its first use."""
        if name in self.used or name not in self.ALL:
            return False
        self.used.add(name)
        try:
            self.PATH.parent.mkdir(parents=True, exist_ok=True)
            self.PATH.write_text(json.dumps(sorted(self.used)))
        except OSError:
            pass   # announced again next session, nothing worse
        return True
