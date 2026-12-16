# Tozen Search

![Tozen Search](social-preview.png)

**If it exists, we find it.**

If it's there and it doesn't come up, that's a bug. [Tell me](#something-does-not-work).

Press Meta, type, press Enter. Tozen Search finds your apps, open windows, files, the text inside your files, system settings, browser tabs and bookmarks. One window, one list, and two or three letters are usually enough. It runs on **KDE Plasma 6**.

**This is a beta (0.1.1).** It works every day on a real PC and it was tested on five distributions, but it hasn't met many different computers yet.

## It can't reach the Internet

It sees a lot. That's how it finds things. It just has no way to tell anyone: it runs cut off from the network, by the system itself. If your system can't cut it off, it refuses to start.

- The search sends nothing to the Internet. It helps you find what you already have, and each thing keeps its own destination: a bookmark opens in your browser, a document stays on your disk.
- Nothing leaves the search before you press Enter (or click).
- It's your index. It sits on your PC and nowhere else. Look inside, or delete it whenever you like.
- No account, no statistics, no web results, no ads.

Don't take my word for it. Once it is installed, this checks it on your own PC (in a terminal, from the `program` folder):

```
python3 tools/check_network.py
```

<img src="screenshots/network-check.png" width="700" alt="The check in a terminal: TCP, UDP, IPv6 and name lookup are all blocked. Tozen Search cannot reach the Internet.">

<details>
<summary>How it works, and the small print</summary>

- The search and the part that reads your files are two systemd user services. Each has its own empty network (`PrivateNetwork=yes`), may only open local sockets (`RestrictAddressFamilies=AF_UNIX`), and can't reach the system's name lookup. Both check it themselves at startup and stop if it isn't true. On Ubuntu, which forbids this to user services, the same thing is done with bubblewrap.
- **The settings window is not behind that wall**, because it has to restart the two services. There is no network code in it.
- The search talks to your desktop on your PC: KWin for the windows, Klipper for the clipboard, Plasma for "do not disturb", lock and log out. `search/desktop_rules.py` holds the full list of what it may ask. Everything else is refused.
- When you pick an open tab, the browser is asked to show it, through KDE's "Plasma Integration" browser extension if you have it. Your browser does have the network, and may load a site icon at that moment. While you type, nobody is asked anything.

</details>

## What it finds

You don't have to tidy up. We find it anyway.

| | |
|---|---|
| **Apps** | by name or by what they do ("photo", "music"). An app that is already open comes back to the front |
| **Open windows** | Ctrl+W closes one, Ctrl+Q quits its app |
| **Files and folders** | on all your disks, by name, from any part of a word. Photos also by camera or date, music by artist |
| **Text inside files** | notes, documents, PDFs, even scanned ones, and photos if you turn it on |
| **System settings** | type "network", get the network settings first |
| **Tabs and bookmarks** | Firefox, Chrome and their cousins. History too, but that one is off until you turn it on |
| **Quick answers** | `12*3+4`, `80 + 15%`, "date", "time tokyo" |
| **Actions** | lock, log out, restart, shut down, silence, clipboard history |

![Four searches: "network" finds settings, a file and a note that mentions it. "photo" finds the image viewer and the pictures. "boiler" finds a photo with the word on a label, a scanned invoice and two documents. "beahc" is read as "beach" and shows a preview of the picture.](screenshots.png)

It forgives typos, and says so when it guesses. It remembers what you pick: next time, it comes first.

**Enter** opens, **Shift+Enter** shows a file in its folder, **Ctrl+comma** opens the settings, **Escape** closes.

English and French. It follows the language of your PC, and shows English for all the others.

## Install

You need KDE Plasma 6 and systemd. Tested for real on **CachyOS (Arch), Debian 13, Kubuntu 26.04, Fedora 45 KDE and openSUSE Tumbleweed**, with Plasma 6.3 to 6.8.

1. Download [tozen-search-0.1.1-beta.zip](https://github.com/sakie-me/tozen-search/releases/download/v0.1.1-beta/tozen-search-0.1.1-beta.zip) and unpack it.
2. Double-click **Install Tozen Search**. KDE asks what to do with the file: choose **Launch** (or **Execute**).
3. Follow the window.

If something is missing on your PC, it tells you what, and offers to add it from your distribution. Your system then asks for your password.

Press Meta. The first time, it needs a moment to read your file names, and longer to read what is inside the files.

Tozen Search itself goes into your home folder, for you only. The Meta key stops opening the Plasma menu (a click on its icon still does), and you get it back if you remove Tozen Search.

### With a terminal

If you prefer, open one in the `program` folder and type `python3 install.py`. It does the same, except for missing tools: it changes nothing and gives you the one line to copy for your system.

### Update

Download the new version and double-click **Install Tozen Search** again, then **Update**. Your settings stay. The search can't check for updates by itself, since it has no Internet. On GitHub, **Watch > Custom > Releases** tells you when there is one.

### Remove

Double-click **Install Tozen Search** again, then **Remove**. If you no longer have the folder:

```
python3 ~/.local/share/tozen-search/uninstall.py
```

The Meta key goes back to what it did before, and the index is erased. Your settings stay; add `--all` to that line to erase them too.

## Good to know

- **Text in images is off.** If you turn it on, you choose which folders it reads. Reading a big folder of images for the first time can keep your PC busy for hours. It does it quietly, but you will hear the fans.
- **Keep private folders out.** In the settings, "Where to look", you can forbid any folder. The search never looks in there, and none of its files will come up. Password vaults and secret keys are never read, only their names can show up.
- **Private browsing windows are never shown**, unless you ask for it in the settings.
- **Chrome tabs:** they are found as long as Chrome keeps its session file readable. Google plans to encrypt it, so this may stop working one day. Firefox is not concerned.
- **Text inside files on openSUSE** needs Recoll, which isn't in its own repositories. Everything else works without it.
- **Not there yet:** emails, and other desktops. GNOME, Cinnamon and Xfce already work on my side and come next.

## Something does not work

[Tell me here](https://github.com/sakie-me/tozen-search/issues/new/choose). It's a short form, in English or French. You need a GitHub account; without one, find me on [Bluesky](https://bsky.app/profile/sakie.me).

"It's ugly on my screen" or "I typed X and got Y first" are good reports too.

**Found something it missed?** If you like, your name or nickname goes on the thank-you page. Never the name of your file, only what kind of thing it was. The page goes up with the first name on it.

## Why another search?

"Tozen" (当然) means "of course" in Japanese: it goes without saying. A tool should take you from A to B without a detour through Z. Plasma already has a search, and it does many things well. I wanted one that puts the right thing first, reads inside my files, and that I never have to wonder about when it comes to the Internet.

It has two siblings on Android, made in the same spirit: [Tozen Home](https://github.com/sakie-me/tozen-home) and [Tozen Phone](https://github.com/sakie-me/tozen-phone).

## License and credits

Imagined, directed and polished by [SAKIΞ](https://sakie.me). Thanks to Claude for its kind collaboration.

The code is free software: [GPL 3](LICENSE), with three extra terms written in [NOTICE](NOTICE). In short: keep the credits, and if you change the program, give it another name. The names and logos are mine.

Tozen Search relies on tools made by others, installed from your own distribution: [Recoll](https://www.recoll.org) (GPL), [Tesseract](https://github.com/tesseract-ocr/tesseract) (Apache 2.0), [Poppler](https://poppler.freedesktop.org) (GPL), [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) (GPL), [PyGObject](https://pygobject.gnome.org) (LGPL), [Pillow](https://python-pillow.org) (MIT-CMU), [Mutagen](https://github.com/quodlibet/mutagen) (GPL) and [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) (MIT). Thank you to the people behind them.
