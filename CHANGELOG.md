# Changes

## 0.1.1-beta (December 2026)

- Install with a double-click: no terminal, no command to type. The same file updates and removes Tozen Search.
- If a tool is missing, it offers to add it from your distribution.
- The zip now shows only two things: the installer and a folder with everything else.

## 0.1.0-beta (December 2026)

First public version, for KDE Plasma 6.

**What it does**
- The Meta key opens a search for apps, windows, files, text inside files, system settings, browser tabs, bookmarks and system actions.
- It answers calculations, dates and times by itself.
- It runs cut off from the Internet, and refuses to start if your system can't do that. `python3 tools/check_network.py` checks it on your PC.
- English and French.

**What is missing or not perfect**
- Installing takes a terminal. Real packages come with the stable version.
- KDE Plasma only. GNOME, Cinnamon and Xfce come next.
- No email search yet.
- Text inside files on openSUSE needs Recoll from another source.
- Tabs were tested with Firefox and Chrome. Chromium, Brave, Vivaldi and Edge should work the same way, nobody has checked yet.
- It was tested on virtual machines and one real PC. Yours may hold surprises: tell me about them in the [issues](https://github.com/sakie-me/tozen-search/issues).
