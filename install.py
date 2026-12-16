#!/usr/bin/env python3
# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Installs Tozen Search for the current user. Run it again to update.

    python3 install.py           install or update
    python3 install.py --check   only say what is missing
    python3 uninstall.py         remove it

Everything goes into the home folder: no root, nothing in /usr or /etc, no download.
What it changes in the desktop (the Meta key) is written down in install-state.json, so that
uninstalling gives it back.
"""
import json
import os
import shutil
import sys
from pathlib import Path

import install_desktop as desktop
from install_tools import CODE, Stop, dbus, run, say, tr, wait

SOURCE = Path(__file__).resolve().parent
HOME = Path.home()
CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config")
DATA = Path(os.environ.get("XDG_DATA_HOME") or HOME / ".local/share")
RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")

APP = HOME / ".local/share/tozen-search"          # the services point here (%h/.local/share/...)
STATE = APP / "install-state.json"
REMOVE = f"python3 {APP / 'uninstall.py'}"
FRESH = APP.with_name("tozen-search.new")         # the new version, until it is complete
OLD = APP.with_name("tozen-search.old")           # the previous one, until the new one runs
UNITS_DIR = CONFIG / "systemd/user"
UNITS = ["tozen-search.service", "tozen-content-index.service"]
LAUNCHER = DATA / "applications/tozen-search-settings.desktop"
PARTS = ["LICENSE", "NOTICE", "search", "searchsettings", "packaging", "install.py", "install_tools.py",
         "install_desktop.py", "uninstall.py", *desktop.PARTS]
# Made by the search while it runs. The "tozen" folders are shared with other Tozen tools:
# only its own files are removed, by name, and the folder goes only if it is then empty.
INDEX = [(HOME / ".cache/tozen", ["files.*", "meta.*", "recoll", "kwin-close.js", "kwin-windows-once.js"]),
         (RUNTIME, ["tozen-browsers"]),
         # Qt's cache of the two windows, named after each program.
         (HOME / ".cache", ["tozen_search.py", "tozen-search", "tozen-search-settings"])]
PERSONAL = [(HOME / ".config/tozen", ["search.json", "search.tmp"]),
            (HOME / ".local/share/tozen", ["choices.json", "usage.json", "shortcuts.json"])]

# What it needs: test, what it is for, required, package on each family of distributions.
# Python modules are tested with the system's Python, the one the services run.
FAMILIES = {                                      # how to add packages, the package of each need
    "arch": "sudo pacman -S --needed",
    "debian": "sudo apt install",
    "fedora": "sudo dnf install",
    "suse": "sudo zypper install",
}
OCR = ["fra", "eng"] if CODE == "fr" else ["eng"]    # the languages Tesseract reads
# openSUSE names its Python packages after the version: python313-PyQt6.
PY = f"python3{sys.version_info.minor}"
NEEDS = [
    ("py:PyQt6.QtCore", "PyQt6", True,
     {"arch": "python-pyqt6", "debian": "python3-pyqt6", "fedora": "python3-pyqt6", "suse": f"{PY}-PyQt6"}),
    ("py:PyQt6.QtQuick", "PyQt6", True,
     {"arch": "python-pyqt6", "debian": "python3-pyqt6.qtquick", "fedora": "python3-pyqt6", "suse": f"{PY}-PyQt6"}),
    ("py:gi", "PyGObject", True,
     {"arch": "python-gobject", "debian": "python3-gi", "fedora": "python3-gobject", "suse": f"{PY}-gobject"}),
    ("bin:gtk-launch", "gtk-launch, to open apps", True,
     {"arch": "gtk3", "debian": "libgtk-3-bin", "fedora": "gtk3", "suse": "gtk3-tools"}),
    # Opens files. Every desktop brings it, minimal systems do not.
    ("bin:xdg-open", "xdg-utils", True,
     {"arch": "xdg-utils", "debian": "xdg-utils", "fedora": "xdg-utils", "suse": "xdg-utils"}),
    # Debian and Ubuntu cut Qt into small packages; KDE has these already, the others may not.
    ("qml:QtQuick/Window", "Qt Quick, to draw the windows", True,
     {"arch": "qt6-declarative", "debian": "qml6-module-qtquick-window", "fedora": "qt6-qtdeclarative",
      "suse": "qt6-declarative-imports"}),
    ("qml:QtQuick/Layouts", "Qt Quick, to draw the windows", True,
     {"arch": "qt6-declarative", "debian": "qml6-module-qtquick-layouts", "fedora": "qt6-qtdeclarative",
      "suse": "qt6-declarative-imports"}),
    # Not in openSUSE's own repositories.
    ("bin:recollindex", "Recoll, the text written in files", False,
     {"arch": "recoll", "debian": "recollcmd", "fedora": "recoll"}),
    ("py:recoll", "Recoll, the text written in files", False,
     {"arch": "recoll", "debian": "python3-recoll", "fedora": "recoll"}),
    ("bin:pdftotext", "Poppler, the text of PDFs", False,
     {"arch": "poppler", "debian": "poppler-utils", "fedora": "poppler-utils", "suse": "poppler-tools"}),
    ("bin:tesseract", "Tesseract, the text of scanned PDFs and images", False,
     {"arch": "tesseract", "debian": "tesseract-ocr", "fedora": "tesseract", "suse": "tesseract-ocr"}),
    *((f"ocr:{name}", "Tesseract, the text of scanned PDFs and images", False,
       {"arch": f"tesseract-data-{name}", "debian": f"tesseract-ocr-{name}", "fedora": f"tesseract-langpack-{name}",
        "suse": f"tesseract-ocr-traineddata-{name}"}) for name in OCR),
    ("py:PIL", "Pillow, what photos say about themselves", False,
     {"arch": "python-pillow", "debian": "python3-pil", "fedora": "python3-pillow", "suse": f"{PY}-Pillow"}),
    ("py:mutagen", "Mutagen, what music files say about themselves", False,
     {"arch": "python-mutagen", "debian": "python3-mutagen", "fedora": "python3-mutagen", "suse": f"{PY}-mutagen"}),
    ("py:rapidfuzz", "RapidFuzz, fast correction of typos", False,
     {"arch": "python-rapidfuzz", "debian": "python3-rapidfuzz", "fedora": "python3-rapidfuzz",
      "suse": f"{PY}-rapidfuzz"}),
    *desktop.NEEDS,
]


def service_answers():
    if run("systemctl", "--user", "is-active", UNITS[0], check=False).returncode:
        return False
    # Its window is loaded: the name alone is there from the first second, even if that fails.
    return "app.tozen.Search" in dbus("app.tozen.Search", "/Search", "org.freedesktop.DBus.Introspectable", "Introspect")[0]


# --- before touching anything ---

def present(test):
    kind, name = test.split(":", 1)
    if kind == "py":
        return run("/usr/bin/python3", "-c", f"import {name}", check=False).returncode == 0
    if kind == "bin":
        return shutil.which(name, path="/usr/bin:/bin") is not None
    if kind == "ocr":
        return name in run("tesseract", "--list-langs", check=False).stdout.split() if shutil.which("tesseract") else False
    if kind == "qml":
        folders = run("/usr/bin/python3", "-c", "from PyQt6.QtCore import QLibraryInfo as L; "
                      "print(*L.paths(L.LibraryPath.QmlImportsPath), sep='\\n')", check=False).stdout.split("\n")
        return any(f and Path(f, name, "qmldir").exists() for f in folders)
    raise ValueError(test)


def family():
    """Arch, Debian, Fedora or openSUSE and what derives from them; None for the others."""
    try:
        lines = Path("/etc/os-release").read_text().splitlines()
    except OSError:
        return None
    info = dict(l.split("=", 1) for l in lines if "=" in l)
    ids = f"{info.get('ID', '')} {info.get('ID_LIKE', '')}".replace('"', "").split()
    for word in ids:
        for name, aliases in (("arch", ["arch"]), ("debian", ["debian", "ubuntu"]),
                              ("fedora", ["fedora", "rhel"]), ("suse", ["suse", "opensuse"])):
            if word in aliases or word.startswith("opensuse") and name == "suse":
                return name
    return None


def find_missing():
    """What is missing, the family of this system, and the packages that bring it."""
    missing = [n for n in NEEDS if not present(n[0])]
    system = family()
    return missing, system, sorted({n[3][system] for n in missing if system in n[3]})


def check_needs():
    missing, system, packages = find_missing()
    # One line per thing missing, even when it comes in several packages.
    required = list(dict.fromkeys(n[1] for n in missing if n[2]))
    optional = list(dict.fromkeys(n[1] for n in missing if not n[2]))
    if required:
        say(tr("Tozen Search needs these to work, and they are missing:"))
        for need in required:
            say(f"  - {tr(need)}")
    if optional:
        say(tr("Optional (everything else works without it):"))
        for need in optional:
            say(f"  - {tr(need)}")
    if missing and system:
        command, after = FAMILIES[system], ""
        if Path("/run/ostree-booted").exists():     # Fedora Kinoite and the like
            command, after = "rpm-ostree install", tr("\nThen restart the PC, and run the installation again.")
        if packages:
            say(tr("To add them:") + f"\n  {command} " + " ".join(packages) + after)
        for need in dict.fromkeys(n[1] for n in missing if system not in n[3]):
            say(tr("Not in this distribution's own repositories: {need}", need=tr(need)))
    return not required


# Where systemd may not build the bubble, bwrap does (search/in_bubble.py). It needs a local
# kernel socket to set up the loopback interface; Internet sockets stay refused.
OTHER_BUBBLE = """# Written by install.py: this system does not let systemd cut a program off from the network.
[Service]
PrivateNetwork=no
InaccessiblePaths=
RestrictAddressFamilies=AF_NETLINK
# The first process is bwrap, not the search: both must stop together. (Apps opened from the
# search run in services of their own, they are not concerned.)
KillMode=control-group
ExecStart=
ExecStart=/usr/bin/python3 %h/.local/share/tozen-search/search/in_bubble.py {script}
"""


def check_bubble():
    """Tozen Search only runs cut off from the network. Some systems forbid programs to build
    such a bubble, and systemd then starts them without it: ask for one like the service's.
    Returns "systemd" or "bwrap", whichever way works here."""
    unit = (SOURCE / "packaging/systemd/tozen-search.service").read_text().splitlines()
    locks = [l for l in unit if l.startswith(("PrivateNetwork=", "RestrictAddressFamilies=", "InaccessiblePaths="))]
    done = run("systemd-run", "--user", "--quiet", "--collect", "--wait", "--pipe",
               *(x for l in locks for x in ("-p", l)),
               "/usr/bin/python3", str(SOURCE / "search/content_index.py"), "--check", check=False)
    if done.returncode == 0:
        return "systemd"
    if shutil.which("bwrap"):
        done = run("systemd-run", "--user", "--quiet", "--collect", "--wait", "--pipe",
                   "-p", "RestrictAddressFamilies=AF_UNIX AF_NETLINK", "/usr/bin/python3",
                   str(SOURCE / "search/in_bubble.py"), str(SOURCE / "search/content_index.py"), "--check", check=False)
        if done.returncode == 0:
            return "bwrap"
    text = tr("This system does not let Tozen Search block its own Internet access.\n"
              "It refuses to run without that protection: nothing was changed.")
    try:
        if Path("/proc/sys/kernel/apparmor_restrict_unprivileged_userns").read_text().strip() == "1":
            text += tr("\nHere, AppArmor (Ubuntu's protection) forbids it.")
    except OSError:
        pass
    raise Stop(text)


def check_system():
    if os.geteuid() == 0:
        raise Stop(tr("Run this with your regular account, without sudo: nothing is installed in the system."))
    if not Path("/usr/bin/python3").exists():       # NixOS, Guix
        raise Stop(tr("This distribution organizes its programs differently: Tozen Search cannot install itself there yet."))
    if not shutil.which("systemd-run"):             # Void, Artix, Devuan...
        raise Stop(tr("Tozen Search requires systemd, which this distribution does not use. Nothing was changed."))


def check_session():
    check_system()
    desktop.check_session()


def check_not_someone_elses():
    """A service of the same name that this script did not install is never overwritten."""
    if STATE.exists():
        return
    for path in [*(UNITS_DIR / u for u in UNITS), *desktop.FILES, APP]:
        if path.exists() or path.is_symlink():
            raise Stop(tr("There is already another installation here: {path}\n"
                          "It is not overwritten. Remove it first, then run this again.", path=path))


# --- install ---

def save_state(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, STATE)


def load_state():
    """What was changed on this desktop. None if it was written down but cannot be read."""
    try:
        state = json.loads(STATE.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) else None


def recover():
    """A cut in the middle of an update can leave only the previous version, set aside."""
    if OLD.exists() and not APP.exists():
        OLD.rename(APP)


def copy_files(state):
    """The whole new version is ready next to the old one before it takes its place. The old
    one stays aside until the new one is known to run."""
    for leftover in (FRESH, OLD):
        shutil.rmtree(leftover, ignore_errors=True)
    for part in PARTS:
        src, dst = SOURCE / part, FRESH / part
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copy2(src, dst)
    (FRESH / STATE.name).write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    if APP.exists():
        APP.rename(OLD)
    FRESH.rename(APP)


def install_units(bubble):
    UNITS_DIR.mkdir(parents=True, exist_ok=True)
    for unit in UNITS:
        shutil.copy2(APP / "packaging/systemd" / unit, UNITS_DIR / unit)
        extra = UNITS_DIR / f"{unit}.d/tozen-bubble.conf"
        extra.unlink(missing_ok=True)
        if bubble == "bwrap":
            start = next(l for l in (UNITS_DIR / unit).read_text().splitlines() if l.startswith("ExecStart="))
            extra.parent.mkdir(exist_ok=True)
            extra.write_text(OTHER_BUBBLE.format(script=start.split("/usr/bin/python3 ", 1)[1]))
        elif extra.parent.is_dir() and not any(extra.parent.iterdir()):
            extra.parent.rmdir()
    run("systemctl", "--user", "daemon-reload")
    run("systemctl", "--user", "enable", *UNITS)
    run("systemctl", "--user", "restart", *UNITS)
    if not wait(service_answers, 20):
        raise RuntimeError(tr("the search does not start (journalctl --user -u tozen-search)"))


def install_launcher():
    LAUNCHER.parent.mkdir(parents=True, exist_ok=True)
    text = (APP / "searchsettings/tozen-search-settings.desktop").read_text()
    program = str(APP / "searchsettings/tozen_search_settings.py")
    for c in '\\"`$':                               # quoting rules of desktop files
        program = program.replace(c, "\\" + c)
    program = program.replace("\\", "\\\\").replace("%", "%%")
    lines = [f'Exec=/usr/bin/python3 "{program}"' if l.startswith("Exec=") else l for l in text.splitlines()]
    LAUNCHER.write_text("\n".join(lines) + "\n")


def put_back_old(bubble):
    """The update failed: the previous version returns, with its own services."""
    if not OLD.exists():                            # stopped before it was replaced
        return
    try:
        shutil.rmtree(APP)
        OLD.rename(APP)
        install_units(bubble)
        install_launcher()
        desktop.connect(APP)
    except Exception as e:
        raise Stop(tr("The previous version will not start either: {error}\n"
                      "To remove everything and restore the {key} key: {command}",
                      error=e, key=desktop.KEY, command=f"python3 {SOURCE / 'uninstall.py'}"))


def install():
    check_session()
    if SOURCE == APP:
        raise Stop(tr("This is the copy that is already installed. To update, run install.py from the new version."))
    recover()
    check_not_someone_elses()
    if not check_needs():
        raise Stop(tr("Nothing was changed."))
    bubble = check_bubble()
    update = STATE.exists()
    state = load_state()
    if state is None:
        raise Stop(tr("What was changed here can no longer be read: {file}\n"
                      "Remove Tozen Search, then run this again: {command}", file=STATE, command=REMOVE))
    say(tr("Updating Tozen Search…") if update else tr("Installing Tozen Search…"))
    try:
        copy_files(state)
        install_units(bubble)
        install_launcher()
        if not state.get("installed"):
            desktop.take_key(state, lambda: save_state(state))
            desktop.connect(APP, first=True)
        else:
            desktop.connect(APP)
        state["installed"] = True
        save_state(state)
        opens = desktop.opens()
    except (Exception, KeyboardInterrupt) as e:
        say(tr("The installation stopped: {error}\nPutting everything back as it was.", error=str(e) or tr("interrupted")))
        shutil.rmtree(FRESH, ignore_errors=True)
        if update:
            put_back_old(bubble)
            raise Stop(tr("The previous version is back in place."))
        if STATE.exists():
            uninstall(quiet=True)
        raise Stop(tr("Nothing was left installed."))
    shutil.rmtree(OLD, ignore_errors=True)
    say(desktop.READY if opens else                 # else changed by the user since: their choice stays
        tr("All set. The shortcut you chose stays in place."))
    say(tr("Files appear as they are read for the first time.\nTo remove it: {command}", command=REMOVE))


# --- uninstall ---

def remove(files):
    for folder, names in files:
        for path in [p for name in names for p in folder.glob(name)]:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        if folder.name == "tozen" or folder.suffix == ".d":
            try:
                folder.rmdir()                      # only if nothing else is in there
            except OSError:
                pass


def uninstall(everything=False, quiet=False):
    recover()
    state = load_state()
    if not STATE.exists():
        raise Stop(tr("Tozen Search was not installed by this script. Nothing was touched."))
    desktop.check_uninstall()
    problems = []

    def step(what, action):
        # One failing step must not keep the others from cleaning up.
        try:
            action()
        except Exception as e:
            problems.append(f"{what}: {e}")

    def stop_units():
        run("systemctl", "--user", "disable", "--now", *UNITS, check=False)
        run("systemctl", "--user", "stop", "tozen-search-warning", check=False)   # "does not start", if it is shown
        for unit in UNITS:
            (UNITS_DIR / unit).unlink(missing_ok=True)
            remove([(UNITS_DIR / f"{unit}.d", ["tozen-bubble.conf"])])
        run("systemctl", "--user", "daemon-reload")
        run("systemctl", "--user", "reset-failed", *UNITS, check=False)

    step("services", stop_units)
    for what, action in desktop.disconnect(state):
        step(what, action)
    step(tr("launcher"), lambda: LAUNCHER.unlink(missing_ok=True))
    step("index", lambda: remove(INDEX))
    if everything:
        step(tr("settings"), lambda: remove(PERSONAL))
    if problems:                                    # keep the state: it can be run again
        raise Stop(tr("Almost everything has been removed, except:") + "\n  - " + "\n  - ".join(problems) + "\n"
                   + tr("You can run it again: {command}", command=REMOVE))
    for folder in (OLD, FRESH, APP):
        shutil.rmtree(folder, ignore_errors=True)
    if not quiet:
        say(tr("Tozen Search has been removed and its index erased."))
        if not everything and any(any(folder.glob(n)) for folder, names in PERSONAL for n in names):
            say(tr("Your settings are kept. To erase them too:") + "\n"
                "  rm -f ~/.config/tozen/search.json ~/.local/share/tozen/{choices,usage,shortcuts}.json")


def main(action):
    try:
        action()
    except Stop as e:
        say(str(e))
        return 1
    except Exception as e:                          # every change is made under its own guard
        say(tr("Unexpected error: {error}", error=f"{type(e).__name__}, {e}") + "\n" + tr("Nothing was changed."))
        return 1
    return 0


def check():
    check_system()
    if not check_needs():
        raise Stop(tr("Nothing was changed."))
    check_bubble()
    say(tr("Everything needed is there."))


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        sys.exit(main(check))
    if sys.argv[1:]:
        sys.exit(__doc__)
    sys.exit(main(install))
