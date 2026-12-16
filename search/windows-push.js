// Copyright (C) 2026 SAKIΞ (https://sakie.me)
// SPDX-License-Identifier: GPL-3.0-only
// Additional terms (credits, name of modified versions): see NOTICE

// Sends the list of open windows to the Tozen search (local D-Bus), so it has it ready the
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
