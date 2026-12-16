# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Going back to an open tab, AFTER Enter only. Searching tabs and history never
calls the browser: browsers.py reads its files inside the bubble. Here, once a tab is picked,
Plasma Browser Integration (the extension and its local host, over D-Bus) is asked for that one
tab and brings it to the front. Without the extension, the address opens in a new tab."""

from PyQt6.QtDBus import QDBusConnection, QDBusInterface

import browsers
import bubble

PREFIX = "org.kde.plasma.browser_integration"   # one bus name per browser (Firefox, Chrome...)
TIMEOUT_MS = 800


def _services():
    bus = QDBusConnection.sessionBus()
    names = bus.interface().registeredServiceNames().value() or []
    return [n for n in names if n.startswith(PREFIX)]


def _browser_of(name):
    """The local host is started by its browser: its parent process tells which one. None when
    it was started by something else (a sandboxed browser goes through the desktop portal)."""
    pid = QDBusConnection.sessionBus().interface().servicePid(name).value()
    try:
        with open(f"/proc/{pid}/stat") as f:
            parent = f.read().rsplit(")", 1)[1].split()[1]
        with open(f"/proc/{parent}/comm") as f:
            comm = f.read().strip().lower()
    except (OSError, IndexError):
        return None
    return next((b for b, process in browsers.PROCESS.items() if comm.startswith(process)), None)


def activate(url, browser):
    """Bring the tab showing `url` in `browser` to the front; open the address in a new tab if
    that browser does not have it. Only the chosen tab's address is sent, to that browser's own
    local host, or to one whose browser cannot be told. Never to another known browser."""
    bus = QDBusConnection.sessionBus()
    owners = {name: _browser_of(name) for name in _services()}
    for name in [n for n in owners if owners[n] == browser] + [n for n in owners if owners[n] is None]:
        bubble.check_call(name, "org.kde.krunner1", "Match")
        iface = QDBusInterface(name, "/TabsRunner", "org.kde.krunner1", bus)
        iface.setTimeout(TIMEOUT_MS)
        reply = iface.call("Match", url)   # not the title: the one we read may be 15 s old
        if reply.errorName() or not reply.arguments():
            continue
        for match_id, _title, _icon, _type, _relevance, props in reply.arguments()[0]:
            if (props or {}).get("subtext", "") == url:
                bubble.check_call(name, "org.kde.krunner1", "Run")
                iface.call("Run", match_id, "")
                return True
    bubble.launch("url", url)
    return False
