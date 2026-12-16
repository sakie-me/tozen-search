#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Checks on this PC that Tozen Search cannot reach the Internet. Every line must say OK.

1. Looks at the two running services: what the system really applied, not what their files ask for.
2. Starts a small program behind the same locks and lets it try to get out: it must fail, at once.
   (It knocks on 1.1.1.1 and 9.9.9.9 and looks up example.org. If it ever got through, that is all
   it would have sent.)
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

UNITS = ["tozen-search", "tozen-content-index"]
# The system looks up names for other programs through these: they must be out of reach too.
RESOLVERS = ["/run/systemd/resolve/io.systemd.Resolve", "/run/dbus/system_bus_socket", "/run/avahi-daemon/socket"]
LOCKS = ("PrivateNetwork", "RestrictAddressFamilies", "InaccessiblePaths")
PROBE = r'''
import socket, time
def udp():
    socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("9.9.9.9", 53))
for name, attempt in (("TCP", lambda: socket.create_connection(("1.1.1.1", 443), timeout=3)), ("UDP", udp),
                      ("IPv6", lambda: socket.create_connection(("2606:4700:4700::1111", 443), timeout=3)),
                      ("name lookup", lambda: socket.getaddrinfo("example.org", 443))):
    start = time.time()
    try:
        attempt(); print("OUT", name, sep="|")
    except OSError:
        print("blocked" if time.time() - start < 1 else "slow", name, sep="|")
'''
failures = 0


def report(ok, text):
    global failures
    failures += not ok
    print(("  OK    " if ok else "  FAILED ") + text)


def sh(*command):
    return subprocess.run(command, capture_output=True, text=True).stdout.strip()


def processes(unit):
    group = sh("systemctl", "--user", "show", "-p", "ControlGroup", "--value", unit)
    try:
        return [int(p) for p in Path(f"/sys/fs/cgroup{group}/cgroup.procs").read_text().split()] if group else []
    except OSError:
        return []


def running():
    print("1. The services that run now")
    outside = os.readlink("/proc/self/ns/net")
    for unit in UNITS:
        pids = processes(unit)
        if unit == "tozen-content-index" and not pids and not shutil.which("recollindex"):
            print(f"  --    {unit} is off: Recoll is not installed")
            continue
        report(bool(pids), f"{unit} runs")
        for pid in pids:
            try:
                name, space = Path(f"/proc/{pid}/comm").read_text().strip(), os.readlink(f"/proc/{pid}/ns/net")
                if name == "bwrap" and os.readlink(f"/proc/{pid}/exe") == "/usr/bin/bwrap":
                    continue          # it built the bubble (search/in_bubble.py) and only waits for its end
                cards = [l.split(":")[0].strip() for l in Path(f"/proc/{pid}/net/dev").read_text().splitlines()[2:]]
            except OSError:
                continue              # ended meanwhile
            who = f"{unit}, {name} ({pid})"
            report(space != outside and cards == ["lo"], f"{who}: no network card in sight")
            report(not any(os.access(f"/proc/{pid}/root{s}", os.W_OK) for s in RESOLVERS), f"{who}: no name lookup through the system")


def attempts():
    print("2. Trying to get out, behind the same locks")
    unit = sh("systemctl", "--user", "cat", "tozen-search")
    locks = [x for l in unit.splitlines() if l.split("=")[0].strip() in LOCKS for x in ("-p", l.strip())]
    bubble = [str(Path.home() / ".local/share/tozen-search/search/in_bubble.py")] if "in_bubble.py" in unit else []
    out = sh("systemd-run", "--user", "--quiet", "--wait", "--pipe", *locks, "/usr/bin/python3", *bubble, "-c", PROBE)
    lines = [l.split("|") for l in out.splitlines() if "|" in l]
    report(len(lines) == 4, "the four attempts were made")
    for result, name in lines:
        report(result == "blocked", f"{name}: {'blocked' if result == 'blocked' else 'NOT blocked as it should be'}")


running()
attempts()
print("\nTozen Search cannot reach the Internet." if not failures else f"\n{failures} problem(s): please report this.")
sys.exit(bool(failures))
