#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Says that the search refuses to start, and opens its settings when the notification is clicked.

Started by the search just before it stops (bubble.warn_cannot_start): someone has to stay and
wait for the click. Ends with the notification, which also goes away once the search runs again.
"""
import signal
import subprocess
import sys
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "search"))
from lang import tr  # noqa: E402

NAME, PATH = "org.freedesktop.Notifications", "/org/freedesktop/Notifications"
bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
loop = GLib.MainLoop()
state = {"id": 0, "token": "", "clicked": False, "stopped": False}


def call(method, args):
    return bus.call_sync(NAME, PATH, NAME, method, args, None, Gio.DBusCallFlags.NONE, 5000, None)


def heard(_bus, _sender, _path, _iface, event, args):
    number, what = args.unpack()
    if number != state["id"]:
        return
    if event == "ActivationToken":     # lets the settings window come to the front (Wayland)
        state["token"] = what
    elif event == "ActionInvoked":
        state["clicked"] = True
        loop.quit()
    elif event == "NotificationClosed":
        loop.quit()


def take_back(*_):
    try:
        call("CloseNotification", GLib.Variant("(u)", (state["id"],)))
    except GLib.Error:
        pass
    loop.quit()


def stopped(*_):
    state["stopped"] = True


def runs_again(*_):
    if state["stopped"]:     # not the one that is about to stop
        take_back()


def main():
    bus.signal_subscribe(NAME, NAME, None, PATH, None, Gio.DBusSignalFlags.NONE, heard)
    # "default" is the click on the notification itself. 0: it stays until then.
    state["id"] = call("Notify", GLib.Variant("(susssasa{sv}i)", (
        "Tozen Search", 0, "system-search", tr("Tozen Search does not start"),
        tr("This system no longer lets it block its own Internet access. Its settings say what to do."),
        ["default", tr("Settings")], {"desktop-entry": GLib.Variant("s", "tozen-search-settings")}, 0))).unpack()[0]
    Gio.bus_watch_name_on_connection(bus, "app.tozen.Search", Gio.BusNameWatcherFlags.NONE, runs_again, stopped)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, take_back)
    loop.run()
    if state["clicked"]:
        # On its own: this program ends here, so it can warn again while the window is open.
        subprocess.run(["systemd-run", "--user", "--collect", "--quiet", f"--setenv=XDG_ACTIVATION_TOKEN={state['token']}",
                        "/usr/bin/python3", str(HERE / "tozen_search_settings.py")])


if __name__ == "__main__":
    main()
