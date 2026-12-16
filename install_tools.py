# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Small helpers shared by install.py and install_desktop.py."""
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent / "search"))      # the texts, shared with the search
try:
    from lang import CODE, tr  # noqa: E402,F401
except ImportError:                                # no PyQt6 yet: the installer says so, in English
    CODE = "en"

    def tr(text, **values):
        for name, value in values.items():
            text = text.replace("{" + name + "}", str(value))
        return text


class Stop(Exception):
    """Something the user must know about; nothing was left half done."""


def say(text):
    print(text, flush=True)


def run(*cmd, check=True, env=None):
    done = subprocess.run(cmd, capture_output=True, text=True, env=os.environ | env if env else None)
    if check and done.returncode:
        raise RuntimeError(f"{' '.join(cmd)} : {(done.stderr or done.stdout).strip()}")
    return done


# --- D-Bus (PyGObject is only imported once it is known to be there) ---

def dbus(dest, path, iface, method, signature=None, args=(), timeout=5000):
    from gi.repository import Gio, GLib
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    return bus.call_sync(dest, path, iface, method, GLib.Variant(signature, args) if signature else None,
                         None, Gio.DBusCallFlags.NONE, timeout, None).unpack()


def wait(test, seconds=10):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            if test():
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False
