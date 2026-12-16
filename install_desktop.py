# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""KDE Plasma's side of the installer: the KWin script and the Meta key. Each desktop has its
own version of this file, with the same names."""
import os
import shutil
import sys
from pathlib import Path

from install_tools import Stop, dbus, run, tr, wait

HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
KEY = "Meta"
READY = tr("All set. The {key} key opens Tozen Search.", key="Meta")
KWIN_ID = "tozen-search"
KWIN_DIR = DATA / "kwin/scripts" / KWIN_ID
PARTS = ["kwin/tozen-search"]
FILES = [KWIN_DIR]                                # never overwritten if they were there before

META = 0x01000022                                 # Qt::Key_Meta, pressed alone
META_ACTION = ["kwin", "Tozen search", "KWin", "Tozen Search"]
KDE_MENU = ["plasmashell", "activate application launcher", "", ""]   # what Meta opens by default

# Needed on top of what install.py lists: same columns.
PY = f"python3{sys.version_info.minor}"
NEEDS = [
    ("py:cbor2", "cbor2, the settings pages", True,
     {"arch": "python-cbor2", "debian": "python3-cbor2", "fedora": "python3-cbor2", "suse": f"{PY}-cbor2"}),
    ("bin:kwriteconfig6", "kwriteconfig6, a KDE tool", True,
     {"arch": "kconfig", "debian": "libkf6config-bin", "fedora": "kf6-kconfig", "suse": "kf6-kconfig"}),
]


def check_session():
    if os.environ.get("KDE_SESSION_VERSION") != "6":
        raise Stop(tr("Tozen Search requires KDE Plasma 6. Run this from a Plasma 6 session."))
    if os.environ.get("XDG_SESSION_TYPE") != "wayland" and not os.environ.get("WAYLAND_DISPLAY"):
        raise Stop(tr("Tozen Search requires a Wayland session. This one is not."))


# --- the Meta key ---

def shortcuts(method, signature, args):
    return dbus("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", method, signature, args)


def meta_owners():
    """[(action id, its keys)] of what the Meta key opens now, as KDE's shortcut service sees it."""
    rows = shortcuts("getGlobalShortcutsByKey", "(i)", (META,))[0]
    # One row: action, its label, component, its label, context, its label, keys, default keys.
    return [([r[2], r[0], r[3], r[1]], list(r[6])) for r in rows]


def keys_of(action):
    return [list(k[0]) for k in shortcuts("shortcutKeys", "(as)", (action,))[0]]


def set_keys(action, keys):
    """keys: lists of up to 4 key codes, one per key sequence."""
    padded = [(list(k) + [0, 0, 0, 0])[:4] for k in keys]
    shortcuts("setForeignShortcutKeys", "(asa(ai))", (action, [(k,) for k in padded]))


def is_meta(sequence):
    return [k for k in sequence if k] == [META]


def opens():
    return any(is_meta(k) for k in keys_of(META_ACTION))


# --- the KWin script ---

def kwin(path, iface, method, signature=None, args=()):
    return dbus("org.kde.KWin", path, iface, method, signature, args)


def connect(app, first=False):
    """Load the KWin script now. KWin finds a script added while it runs only at the next login, so it is
    given the file directly; when updating, the old text is unloaded first."""
    kwin("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "(s)", (KWIN_ID,))
    shutil.rmtree(KWIN_DIR, ignore_errors=True)
    shutil.copytree(app / "kwin/tozen-search", KWIN_DIR)
    run("kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "true")
    kwin("/Scripting", "org.kde.kwin.Scripting", "loadScript", "(ss)",
         (str(KWIN_DIR / "contents/code/main.js"), KWIN_ID))
    kwin("/Scripting", "org.kde.kwin.Scripting", "start")
    if not wait(lambda: kwin("/Scripting", "org.kde.kwin.Scripting", "isScriptLoaded", "(s)", (KWIN_ID,))[0]):
        raise RuntimeError(tr("KWin did not load the tozen-search script"))
    if first and not wait(opens, 5):
        set_keys(META_ACTION, [[META]])


def take_key(state, save):
    """Free Meta from what it opened (its other keys stay), and write down what that was."""
    for action, _keys in meta_owners():
        if action[:2] == META_ACTION[:2]:
            continue
        keys = keys_of(action)
        state.setdefault("meta", []).append({"action": action, "keys": keys})
        save()                           # before the change, so it can always be undone
        set_keys(action, [k for k in keys if not is_meta(k)])


# --- uninstall ---

def _plasma():
    return run("busctl", "--user", "status", "org.kde.KWin", check=False).returncode == 0


def check_uninstall():
    if not _plasma() and shutil.which("plasmashell"):
        raise Stop(tr("Run this again from your {desktop} session: the {key} key cannot be restored from elsewhere.\n"
                      "Nothing was removed.", desktop="Plasma", key="Meta"))


def give_meta_back(state):
    """Meta returns to what it opened before, unless the user gave it to something else since."""
    shortcuts("unregister", "(ss)", tuple(META_ACTION[:2]))
    if meta_owners():
        return
    if state is None:                               # unreadable: KDE's own default
        set_keys(KDE_MENU, keys_of(KDE_MENU) + [[META]])
        return
    for was in state.get("meta", []):
        now = keys_of(was["action"])
        left = [k for k in was["keys"] if not is_meta(k)]
        # Exactly as before, unless the user changed this shortcut meanwhile.
        set_keys(was["action"], was["keys"] if now == left else now + [[META]])


def drop_kwin_script():
    shutil.rmtree(KWIN_DIR, ignore_errors=True)
    if shutil.which("kwriteconfig6"):
        run("kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", f"{KWIN_ID}Enabled", "--delete")
    if not _plasma():                              # removed from this PC: nothing left to tell
        return
    kwin("/Scripting", "org.kde.kwin.Scripting", "unloadScript", "(s)", (KWIN_ID,))
    kwin("/KWin", "org.kde.KWin", "reconfigure")


def disconnect(state):
    """[(what, action)] in order. state is None if it could not be read."""
    steps = [(tr("KWin script"), drop_kwin_script)]
    if _plasma():
        steps.append((tr("{key} key", key="Meta"), lambda: give_meta_back(state)))
    return steps
