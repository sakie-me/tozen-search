#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Second way to cut a service off from the network, for systems where systemd may not.

    in_bubble.py SCRIPT [ARGUMENTS]

Ubuntu's AppArmor rules forbid programs to create their own network namespace, systemd's user
services included, but allow bubblewrap (bwrap, the tool behind Flatpak) with a rule of their
own. Same bubble as PrivateNetwork and InaccessiblePaths: only the loopback interface, and the
sockets of the programs that would go on the network for us are hidden. The script checks the
result itself before doing anything (content_index.network_blocked).
Standard library only: nothing here reads the user's files.
"""
import os
import sys

# Same list as InaccessiblePaths in the services.
HIDDEN = ["/run/systemd/resolve", "/run/dbus", "/run/avahi-daemon", "/run/nscd"]


def command(script, *args):
    hide = [x for path in HIDDEN if os.path.isdir(path) for x in ("--tmpfs", os.path.realpath(path))]
    return ["/usr/bin/bwrap", "--dev-bind", "/", "/", "--unshare-net", *hide, "--",
            "/usr/bin/python3", script, *args]


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    argv = command(*sys.argv[1:])
    os.execv(argv[0], argv)
