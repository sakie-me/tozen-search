# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""The language of the interface. Texts are in English in the code; langs/fr.json holds their
French ("English text": "texte français"). Another language = one more file named after its
code. Without a file for the user's language, English shows.

What people type is in their language too: each module picks its words with CODE.
"""
import json
import os
from pathlib import Path

LANGS = Path(__file__).resolve().with_name("langs")


def _pick():
    """The user's languages, best first, as the desktop gives them to programs (LANGUAGE is a
    list, LANG a single one): ["fr_BE", "fr"]. What comes after English is left out."""
    env = os.environ
    main = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    wanted = [main] if main.split(".")[0] in ("C", "POSIX") else [*env.get("LANGUAGE", "").split(":"), main]
    tags = []
    for tag in (w.split(".")[0].split("@")[0] for w in wanted):
        code = tag.split("_")[0]
        if code == "en":
            break
        if code.isalpha() and code not in ("C", "POSIX"):
            tags += [t for t in dict.fromkeys((tag, code)) if t not in tags]
    return tags


TAGS = _pick()      # for what others have translated: the desktop's own settings pages
CODE = next((t for t in TAGS if (LANGS / f"{t}.json").exists()), "en")
try:
    TEXTS = json.loads((LANGS / f"{CODE}.json").read_text()) if CODE != "en" else {}
except (OSError, ValueError):
    CODE, TEXTS = "en", {}


def tr(text, **values):
    """The text in the user's language, its {blanks} filled."""
    text = TEXTS.get(text, text)
    for name, value in values.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def local(texts, key):
    """The value of key in a desktop file or a KDE description: "Name[fr]", else "Name"."""
    return next((texts[f"{key}[{t}]"] for t in TAGS if texts.get(f"{key}[{t}]")), texts.get(key, ""))


def mine(by_language):
    """The part of {"en": ..., "fr": ...} made for the user's language, else the English one."""
    return by_language.get(CODE, by_language["en"])


def number(n):
    """168358 -> "168 358" or "168,358", as the user's country writes it."""
    from PyQt6.QtCore import QLocale       # here: the installer uses the texts before PyQt6 is there
    return QLocale.system().toString(int(n))


def decimal_mark():
    from PyQt6.QtCore import QLocale
    return QLocale.system().decimalPoint()
