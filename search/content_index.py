# Copyright (C) 2026 SAKIΞ (https://sakie.me)
# SPDX-License-Identifier: GPL-3.0-only
# Additional terms (credits, name of modified versions): see NOTICE
"""Search inside files (notes, PDF, documents) with Recoll, inside the network-less bubble.

Indexing runs only in tozen-content-index.service (PrivateNetwork, AF_UNIX only, IPAddressDeny);
queries run in the search's own process, already without network. Recoll's own index lives in
CONFDIR (700, files 600), never in ~/.recoll: its desktop app, KRunner and KIO modules look there
and find nothing.
"""

import errno
import html
import os
import re
import socket
from pathlib import Path

import files_index
import settings

CONFDIR = Path.home() / ".cache" / "tozen" / "recoll"

# Never read the content of these, even when their name is indexed.
SECRET_NAMES = [".env", ".env.*", "*.key", "*.pem", "id_*", "*.kdbx", "*.kdb", "*.p12", "*.pfx",
                "*.gpg", "*.asc", "*.keystore", "*.jks", "credentials*", "secrets*", "*.ovpn"]
# Unity's internal folders: caches, not the user's work.
INTERNAL_NAMES = ["Library", "Temp", "Logs", "obj"]
# Content not worth reading as text: media, archives (their names stay in the file index).
# Our wrapper: skips images too small to hold text, then runs Recoll's rclocr.py.
OCR_SCRIPT = Path(__file__).resolve().parent / "tozen_ocr.py"
# Images Tesseract can read, when "Text in images" is on.
OCR_IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                   ".tif": "image/tiff", ".tiff": "image/tiff", ".webp": "image/webp", ".bmp": "image/bmp"}
MEDIA_SUFFIXES = (".jpg .jpeg .png .gif .webp .bmp .tif .tiff .heic .avif .svg .ico .psd .xcf .kra "
                  ".mp3 .flac .wav .ogg .opus .m4a .aac .mp4 .mkv .webm .mov .avi .wmv "
                  ".zip .7z .rar .tar .gz .xz .zst .iso .exe .dll .so .bin .pak .unity3d .bundle")


RESOLVER_SOCKETS = ["/run/systemd/resolve/io.systemd.Resolve", "/run/dbus/system_bus_socket",
                    "/run/avahi-daemon/socket", "/run/nscd/socket"]


def _only_loopback():
    """The process sees no network interface but "lo" (its own network namespace).
    Checked on its own: systemd may skip PrivateNetwork with only a log line."""
    try:
        with open("/proc/self/net/dev") as f:
            names = [line.split(":")[0].strip() for line in f.readlines()[2:]]
    except OSError:
        return False
    return names == ["lo"]


def _own_namespace():
    """This process runs in a namespace built for it. A PC that simply has no network card yet
    also shows only "lo": this tells them apart. (The number is the kernel's fixed one for the
    system's own user namespace, PROC_USER_INIT_INO.)"""
    try:
        return os.readlink("/proc/self/ns/user") != "user:[4026531837]"
    except OSError:
        return False


def network_blocked():
    """True only if this process provably cannot reach the network: it runs in its
    own namespace and sees only the loopback interface (PrivateNetwork), AND it cannot open an IP socket or route one out
    (RestrictAddressFamilies). Nothing is sent: connecting a UDP socket only picks a route."""
    if not _own_namespace() or not _only_loopback():
        return False
    # The system resolver would send DNS queries on our behalf: it must be out of reach.
    # (InaccessiblePaths leaves a mode-000 node behind: reachable means writable.)
    for sock in RESOLVER_SOCKETS:
        if os.access(sock, os.W_OK):
            return False
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    except OSError:
        return True
    try:
        s.connect(("9.9.9.9", 53))
    except OSError as e:
        return e.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EPERM, errno.EACCES)
    finally:
        s.close()
    return False


_db = {"conn": None, "opened": 0.0}


def _connect():
    """One read connection, reopened every 30 s to see what the indexer added."""
    import time
    from recoll import recoll
    now = time.monotonic()
    if _db["conn"] is None or now - _db["opened"] > 30:
        if _db["conn"] is not None:
            try:
                _db["conn"].close()
            except Exception:
                pass
        _db["conn"] = recoll.connect(confdir=str(CONFDIR))
        _db["opened"] = now
    return _db["conn"]


def _passage(marked, before=12):
    """Recoll's extract as plain text, starting just before the word found: the list only has
    room for the first 40 characters or so."""
    head, tag, rest = marked.partition("<span")      # Recoll marks the match in HTML
    def plain(t):
        return " ".join(html.unescape(re.sub(r"<[^>]+>", "", t)).split(" ")) if t else ""
    head, rest = plain(head), plain(tag + rest)
    if tag and len(head) > before:
        head = head[-before:].partition(" ")[2]      # whole words only
    return " ".join((head + rest).split()).lstrip(" -*#.,;:")


def search(query, limit=5):
    """[{path, name, snippet}] for files whose text holds every typed word, with the passage
    found. Plain words only: Recoll's query syntax (-, OR, field:) is not exposed here."""
    words = [w for w in re.findall(r"[\w']+", query) if len(w) >= 3]
    if not words or not (CONFDIR / "xapiandb").exists():
        return []
    try:
        q = _connect().query()
        q.execute(" ".join(words), stemming=1)
        out = []
        # Mail attachments and archives can fill the top of the list: look past them.
        for _ in range(min(q.rowcount, 300)):
            doc = q.fetchone()
            url = getattr(doc, "url", "") or ""
            if not url.startswith("file://") or getattr(doc, "ipath", ""):
                continue   # inside an archive or a mail folder: not a file that can be opened
            path = url[len("file://"):]
            snippet = ""
            try:
                parts = q.getsnippets(doc, maxoccs=1, ctxwords=6)
                if parts:
                    snippet = parts[0][2]
            except Exception:
                pass
            snippet = _passage(snippet)
            if not snippet:
                continue   # found only by its name: the file index already has it
            out.append({"path": path, "name": os.path.basename(path), "snippet": snippet})
            if len(out) >= limit:
                break
        return out
    except Exception:
        _db["conn"] = None
        return []


def _quote(items):
    return " ".join('"%s"' % i.replace('"', '') for i in items)


def _default_no_content():
    """Recoll's own default list of name-only endings (binaries, logs...), from its sample config."""
    try:
        text = Path("/usr/share/recoll/examples/recoll.conf").read_text(errors="replace")
        m = re.search(r"^noContentSuffixes\s*=\s*((?:.*\\\n)*.*)$", text, re.M)
        return " ".join(m.group(1).replace("\\\n", " ").split()) if m else ""
    except OSError:
        return ""


def _ocr_languages():
    """French and English, as far as installed: Tesseract reads nothing if one is missing.
    The language files are in a different folder on Arch, Debian and Fedora."""
    folders = [Path("/usr/share/tessdata"), Path("/usr/share/tesseract/tessdata"),
               *Path("/usr/share/tesseract-ocr").glob("*/tessdata")]
    return "+".join(l for l in ("fra", "eng") if any((d / f"{l}.traineddata").exists() for d in folders)) or "eng"


def write_config(conf=None):
    """recoll.conf from the search settings: same disks, same exclusions, plus secrets."""
    conf = conf or settings.load()
    src = conf["sources"]
    CONFDIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CONFDIR, 0o700)
    skipped_paths = conf["forbidden"] + [p.rstrip("/") for p in files_index.PROGRAM_PREFIXES]
    # Images are read only in the chosen folders: there, the list of name-only endings is
    # redefined without image types. Recoll applies a folder's list only if the main one is
    # written in full ("=", not "+="): the default list is copied in.
    ocr_folders = [f for f in conf.get("ocr_folders", []) if os.path.isdir(f)] \
        if src.get("content", True) and src.get("ocr_images", False) else []
    ocr_images = bool(ocr_folders)
    base = _default_no_content()
    media = MEDIA_SUFFIXES
    media_ocr = " ".join(x for x in MEDIA_SUFFIXES.split() if x not in OCR_IMAGE_TYPES)
    names = [".*"] + conf["ignored"] + sorted(files_index.PROGRAM_DIRS) + INTERNAL_NAMES + SECRET_NAMES
    lines = [
        "# Written by Tozen search (content_index.py): edit search.json instead.",
        "topdirs = " + _quote(conf["roots"]),
        "skippedPaths = " + _quote(skipped_paths + [str(CONFDIR)]),
        "skippedNames+ = " + _quote(names),
        "noContentSuffixes = " + base + " " + media,
        "indexallfilenames = 0",        # names alone: the file index already has them
        "followLinks = 0",
        "loglevel = 2",
        "logfilename = stderr",
        "idxflushmb = 50",
        "noaspell = 1",                 # no spelling suggestions (no dictionary to build)
    ]
    if src.get("ocr_pdf", True) or ocr_images:
        lines += ["ocrprogs = tesseract", "tesseractlang = " + _ocr_languages()]
    if src.get("ocr_pdf", True):        # text of scanned PDFs (pages made of images)
        lines += ["pdfocr = 1"]
    # Images: Recoll's own OCR script through tozen_ocr.py (results cached in ocrcache/), as plain text. Its image
    # handlers would need extra Perl/Python packages only for tags, which the file index
    # already reads.
    mimeconf = CONFDIR / "mimeconf"
    if ocr_images:
        types = sorted(set(OCR_IMAGE_TYPES.values()))
        mimeconf.write_text("# Written by Tozen search (content_index.py).\n[index]\n" + "".join(
            f"{t} = exec \"{OCR_SCRIPT}\";mimetype=text/plain;charset=utf-8\n" for t in types))
    else:
        mimeconf.unlink(missing_ok=True)
    for folder in ocr_folders:          # sections last: everything after one belongs to it
        lines += ["[%s]" % folder, "noContentSuffixes = " + base + " " + media_ocr]
    tmp = CONFDIR / "recoll.conf.new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, CONFDIR / "recoll.conf")


if __name__ == "__main__":
    # Started by tozen-content-index.service: refuse to read any content unless this
    # process provably has no network, then write recoll.conf and turn into recollindex
    # (-m: watch for changes, -D: foreground, -x: ignore X11 session end).
    import sys
    import time
    if sys.argv[1:] == ["--check"]:   # the installer asks: can this system build the bubble?
        sys.exit(0 if network_blocked() else 1)
    if not network_blocked():
        sys.exit("Network reachable: content indexing refused (it must run without network).")
    try:
        import recoll  # noqa: F401
    except ImportError:   # the search could not open what would be indexed
        sys.exit(print("Recoll's Python module is missing: file contents are not indexed.", file=sys.stderr))
    # Waits here, not in recollindex (-w): that one ignores the order to stop while it waits.
    time.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 60)
    # After the wait: a disk mounted a little after login is in the list, and keeps its index.
    write_config()
    # Become the indexer: one single process, so it stays in the service's own network
    # namespace (a separate ExecStartPre made systemd fail to share it with the indexer).
    os.execv("/usr/bin/recollindex", ["recollindex", "-m", "-D", "-x", "-w", "0", "-c", str(CONFDIR)])
