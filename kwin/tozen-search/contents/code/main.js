// Copyright (C) 2026 SAKIΞ (https://sakie.me)
// SPDX-License-Identifier: GPL-3.0-only
// Additional terms (credits, name of modified versions): see NOTICE

// Sends the list of open windows to Tozen Search (local D-Bus), so it has it ready the
// moment it opens: asking KWin's window runner takes ~0.8 s. Shared by the KWin script
// (kwin/tozen-search, on every change) and the search itself (one shot at start).
function tozenWindows(gone) {
    // Stacking order: bottom to top, so an app's last window is the one used last.
    return workspace.stackingOrder
        .filter(w => w !== gone && (w.normalWindow || w.dialog) && !w.skipTaskbar && !w.skipSwitcher
                     && w.desktopFileName !== "tozen-search")
        .map(w => ({ id: "0_" + w.internalId.toString(), title: w.caption,
                     desktop: w.desktopFileName || "", cls: w.resourceClass || "", name: w.resourceName || "" }));
}
function tozenPush(gone) {
    callDBus("app.tozen.Search", "/Search", "app.tozen.Search", "SetWindows", JSON.stringify(tozenWindows(gone)));
}

// The search covers the screen for a moment: it is not one more window. Left in the task list,
// it also counts as a full screen app, and Plasma then holds back the notifications.
function hideSearch(w) {
    if (w.desktopFileName === "tozen-search") w.skipTaskbar = w.skipSwitcher = w.skipPager = true;
}

function watch(w) {
    if (!w) return;
    hideSearch(w);
    w.desktopFileNameChanged.connect(() => hideSearch(w));
    w.captionChanged.connect(() => tozenPush());
    w.desktopFileNameChanged.connect(() => tozenPush());
    w.skipTaskbarChanged.connect(() => tozenPush());
}
workspace.windowList().forEach(watch);
workspace.windowAdded.connect(w => { watch(w); tozenPush(); });
workspace.windowRemoved.connect(w => tozenPush(w));
// Focus changes the stacking order: the search raises an app's last used window.
workspace.windowActivated.connect(() => tozenPush());
tozenPush();

// Meta alone opens the window. The installer frees the key from whatever held it before.
registerShortcut("Tozen search", "Tozen Search", "Meta",
                 () => callDBus("app.tozen.Search", "/Search", "app.tozen.Search", "Toggle"));
