// Copyright (C) 2026 SAKIΞ (https://sakie.me)
// SPDX-License-Identifier: GPL-3.0-only
// Additional terms (credits, name of modified versions): see NOTICE

.pragma library

// Tozen's own icons for search results: 24 x 24, straight strokes, sharp corners, one red
// detail each. Every drawing is a list of [how, path]:
//   line = stroke, fill = solid, both in the row's text colour;
//   accent / accentFill = the same in the accent colour.
var page = "M5 2.75H14.5L19.25 7.5V21.25H5z"
var frame = "M2.75 4.75H21.25V19.25H2.75z"
var bell = "M6.75 17.25V9.5L9.5 5H14.5L17.25 9.5V17.25"

var drawings = {
    // files
    folder:    [["line", "M2.75 19.25V4.75H9.5L12 7.75H21.25V19.25z"], ["accent", "M6 15.5h5"]],
    image:     [["line", frame], ["line", "M3 17.5L9.5 11.5L13 15L16 12.25L21 17"], ["accentFill", "M15.5 7.2h2.6v2.6h-2.6z"]],
    video:     [["line", frame], ["accentFill", "M9.8 8.6V15.4L15.6 12z"]],
    audio:     [["line", "M8.75 18V4.75H19.25V16"], ["line", "M8.75 8.25H19.25"], ["fill", "M4 16.2h5.5v4.6H4z"],
                ["accentFill", "M14.5 14.2H20v4.6h-5.5z"]],
    document:  [["line", page], ["line", "M8.5 14h7M8.5 17.5h7"], ["accent", "M8.5 10.2h4"]],
    archive:   [["line", "M2.75 3.75H21.25V8.25H2.75z"], ["line", "M4.25 8.25V20.25H19.75V8.25"], ["accent", "M9.5 12.5h5"]],
    file:      [["line", page], ["accent", "M8.5 17.5h4"]],
    // answers, pages and the web
    setting:   [["line", "M3 7h18M3 17h18"], ["fill", "M13.4 4h3.2v6h-3.2z"], ["accentFill", "M7.4 14h3.2v6H7.4z"]],
    calc:      [["line", "M4.75 2.75H19.25V21.25H4.75z"], ["line", "M8 7h8"], ["fill", "M8 11h2.4v2.4H8zM13.6 11H16v2.4h-2.4zM8 15.6h2.4V18H8z"],
                ["accentFill", "M13.6 15.6H16V18h-2.4z"]],
    date:      [["line", "M3.75 5.25H20.25V20.25H3.75z"], ["line", "M4 9.75H20M8 2.5V7M16 2.5V7"], ["accentFill", "M13.6 13H16.8v3.2h-3.2z"]],
    bookmark:  [["line", "M6 2.75H18V20.5L12 16L6 20.5z"], ["accent", "M9.5 7.5h5"]],
    clipboard: [["line", "M8.5 4.75H4.75V21.25H19.25V4.75H15.5"], ["line", "M8.5 2.75H15.5V6.75H8.5z"], ["accent", "M8.5 12h7"]],
    // system actions
    lock:      [["line", "M4.75 10.75H19.25V21.25H4.75z"], ["line", "M7.75 10.75V3.75H16.25V10.75"], ["accent", "M12 14v4"]],
    suspend:   [["line", "M20 14.2A8.6 8.6 0 1 1 9.8 4A7 7 0 0 0 20 14.2z"], ["accentFill", "M16 4h2.6v2.6H16z"]],
    reboot:    [["line", "M19.6 13.4A8 8 0 1 1 17.6 6.4"], ["accentFill", "M20.8 2.8V9.4H14.2z"]],
    shutdown:  [["line", "M17.6 6.4a8 8 0 1 1-11.2 0"], ["accent", "M12 2.5v9"]],
    logout:    [["line", "M11 3.75H3.75V20.25H11"], ["accent", "M9 12h11M16 7.5L20.5 12L16 16.5"]],
    silence:   [["line", "M4.5 17.25H19.5"], ["line", bell], ["line", "M10 20.5h4"], ["accent", "M3.5 3.5L20.5 20.5"]],
    notify:    [["line", "M4.5 17.25H19.5"], ["line", bell], ["accent", "M10 20.5h4"]]
}

// Theme icon names used by the search -> our drawing.
var byTheme = {
    "folder": "folder", "image-x-generic": "image", "video-x-generic": "video", "audio-x-generic": "audio",
    "x-office-document": "document", "package-x-generic": "archive", "text-x-generic": "file",
    "edit-paste": "clipboard", "system-lock-screen": "lock", "system-suspend": "suspend", "system-reboot": "reboot",
    "system-shutdown": "shutdown", "system-log-out": "logout", "notifications-disabled": "silence", "notifications": "notify"
}

// Our drawing for a result, or "" when it keeps its own icon (apps, windows, browsers).
function nameFor(kind, icon, ref) {
    if (kind === "app" || kind === "window" || kind === "tab" || kind === "visit" || kind === "more") return ""
    if (kind === "setting") return "setting"
    if (kind === "calc" || kind === "date" || kind === "bookmark") return kind
    return byTheme[icon] || ""
}

function url(name, color, accent) {
    const parts = drawings[name].map(([how, d]) => {
        const tint = how.startsWith("accent") ? accent : color
        return how === "fill" || how === "accentFill"
            ? "<path fill='" + tint + "' d='" + d + "'/>"
            : "<path fill='none' stroke='" + tint + "' stroke-width='" + (how === "accent" ? 2 : 1.5) + "' d='" + d + "'/>"
    })
    return "data:image/svg+xml;utf8," + encodeURIComponent(
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'>" + parts.join("") + "</svg>")
}
