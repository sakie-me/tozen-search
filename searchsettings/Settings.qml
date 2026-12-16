// Copyright (C) 2026 SAKIΞ (https://sakie.me)
// SPDX-License-Identifier: GPL-3.0-only
// Additional terms (credits, name of modified versions): see NOTICE

import QtQuick
import QtQuick.Layouts

// Settings of the Tozen search. Changes apply at once.
Window {
    id: win
    width: 860; height: 620
    minimumWidth: 720; minimumHeight: 480
    visible: true
    title: tr("Tozen Search Settings")
    color: bg

    // A text in the user's language (search/langs/*.json), its {blanks} filled from values.
    function tr(text, values) {
        return (texts[text] || text).replace(/\{(\w+)\}/g, (all, name) => values && name in values ? values[name] : all)
    }

    readonly property color bg: "#0A0A0A"
    readonly property color raised: "#141212"
    readonly property color line: "#2A2727"
    readonly property color text: "#FBFAFA"
    readonly property color label: "#C9C4C4"
    readonly property color secondary: "#8A8585"
    readonly property color accent: "#E07A7A"
    // Not installed everywhere: the system's own fixed-width font stands in.
    readonly property string mono: ["JetBrainsMono Nerd Font Mono", "JetBrains Mono"]
        .find(f => Qt.fontFamilies().indexOf(f) >= 0) || "monospace"

    property string section: ["sources", "places", "synonyms", "index", "about"].indexOf(startSection) >= 0 ? startSection : "sources"

    readonly property var sections: [
        { key: "sources",   name: win.tr("What it shows") },
        { key: "places",     name: win.tr("Where to look") },
        { key: "synonyms", name: win.tr("Synonyms") },
        { key: "index",     name: win.tr("The index") },
        { key: "about",     name: win.tr("About") }
    ]

    Connections {
        target: cfg
        function onSectionAsked(s) {
            if (win.sections.some(x => x.key === s)) win.section = s
            win.show(); win.raise(); win.requestActivate()
        }
    }

    Shortcut { sequences: ["Escape", "Ctrl+W"]; onActivated: Qt.quit() }

    // Section history for the mouse's back / forward buttons (and Alt+Left / Alt+Right).
    property var past: []
    property var future: []
    property string shownSection: section
    property bool travelling: false
    onSectionChanged: {
        if (!travelling && shownSection !== section) { past = past.concat([shownSection]); future = [] }
        shownSection = section
    }
    function travel(to) { travelling = true; section = to; travelling = false }
    function goForward() {
        if (!future.length) return
        past = past.concat([section]); const to = future[future.length - 1]
        future = future.slice(0, -1); travel(to)
    }
    Shortcut { sequences: ["Alt+Left", "Back"]; onActivated: win.goBack() }
    Shortcut { sequences: ["Alt+Right", "Forward"]; onActivated: win.goForward() }
    // The folder chooser registers itself here: inside it, back = one folder up, then close it.
    property var chooserItem: null
    property bool pickOcr: false   // set by the "Text in images" switch
    function goBack() {
        const c = chooserItem
        if (c && c.visible) {
            if (c.here.path !== "") c.go(c.here.parent)
            else c.visible = false
            return
        }
        if (!past.length) return
        future = future.concat([section]); const to = past[past.length - 1]
        past = past.slice(0, -1); travel(to)
    }

    component Label: Text { color: win.label; font.family: win.mono; font.pixelSize: 14 }
    component Small: Text { color: win.secondary; font.family: win.mono; font.pixelSize: 12; wrapMode: Text.WordWrap }
    component Heading: Text { color: win.text; font.family: win.mono; font.pixelSize: 20; bottomPadding: 4 }

    // On/off switch.
    component Switch: Rectangle {
        id: sw
        property bool on
        width: 34; height: 18; radius: 9
        color: on ? win.accent : "transparent"
        border.color: on ? win.accent : win.secondary
        Rectangle {
            width: 12; height: 12; radius: 6
            anchors.verticalCenter: parent.verticalCenter
            x: sw.on ? parent.width - width - 3 : 3
            color: sw.on ? win.bg : win.secondary
        }
    }

    // A text button. danger = asks a second click before acting.
    component TextButton: Rectangle {
        id: tb
        property string caption
        property bool danger: false
        property bool armed: false
        signal clicked
        implicitWidth: t.implicitWidth + 28; height: 32
        color: ma.containsMouse ? win.raised : "transparent"
        border.color: armed ? win.accent : win.line
        Text {
            id: t; anchors.centerIn: parent
            text: tb.armed ? win.tr("Click again to confirm") : tb.caption
            color: tb.armed ? win.accent : win.label
            font.family: win.mono; font.pixelSize: 13
        }
        Timer { id: disarm; interval: 4000; onTriggered: tb.armed = false }
        MouseArea {
            id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: {
                if (tb.danger && !tb.armed) { tb.armed = true; disarm.restart(); return }
                tb.armed = false; tb.clicked()
            }
        }
    }

    // One-line text field.
    component Field: Rectangle {
        id: fld
        property alias value: inp.text
        property string placeholder
        signal accepted
        height: 32
        color: "transparent"
        border.color: inp.activeFocus ? win.accent : win.line
        TextInput {
            id: inp
            anchors { fill: parent; leftMargin: 10; rightMargin: 10 }
            verticalAlignment: TextInput.AlignVCenter
            color: win.text; font.family: win.mono; font.pixelSize: 13
            selectionColor: win.accent; clip: true
            onAccepted: fld.accepted()
            Text {
                anchors.verticalCenter: parent.verticalCenter
                text: fld.placeholder; visible: !inp.text && !inp.activeFocus
                color: "#5E5A5A"; font: inp.font
            }
        }
    }

    // A row of a list, with a "Remove" link on the right.
    component ListRow: Rectangle {
        id: lr
        property string main
        property string sub
        signal removed
        width: parent ? parent.width : 0; height: sub ? 50 : 40
        color: hov.hovered ? "#121010" : "transparent"
        border.color: win.line
        HoverHandler { id: hov }
        Column {
            anchors { left: parent.left; leftMargin: 16; right: rm.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
            Label { width: parent.width; text: lr.main; elide: Text.ElideMiddle; color: win.text }
            Small { width: parent.width; text: lr.sub; visible: text !== ""; elide: Text.ElideMiddle; wrapMode: Text.NoWrap }
        }
        Text {
            id: rm
            anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
            text: win.tr("Remove"); color: rmArea.containsMouse ? win.accent : win.secondary
            font.family: win.mono; font.pixelSize: 12
            MouseArea { id: rmArea; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: lr.removed() }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // Section list.
        Rectangle {
            Layout.fillHeight: true
            Layout.preferredWidth: 220
            color: win.bg
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: win.line }
            Column {
                anchors { fill: parent; topMargin: 28 }
                spacing: 2
                Text {
                    x: 24; bottomPadding: 18
                    text: win.tr("SEARCH"); color: win.secondary
                    font.family: win.mono; font.pixelSize: 11; font.letterSpacing: 1.8
                }
                Repeater {
                    model: win.sections
                    delegate: Rectangle {
                        required property var modelData
                        width: 219; height: 40
                        readonly property bool current: win.section === modelData.key
                        color: current ? "#1A1414" : (nav.containsMouse ? "#121010" : "transparent")
                        Rectangle { width: 2; height: parent.height; color: win.accent; visible: parent.current }
                        Text {
                            x: 24; anchors.verticalCenter: parent.verticalCenter
                            text: modelData.name
                            color: parent.current ? win.text : win.label
                            font.family: win.mono; font.pixelSize: 14
                        }
                        MouseArea { id: nav; anchors.fill: parent; hoverEnabled: true; onClicked: win.section = modelData.key }
                    }
                }
            }
            // Content indexer at work (first pass, or after "Text in images" is turned on):
            // shown only while it runs, a thin bar and a figure, nothing that moves for nothing.
            Column {
                id: progress
                property var st: ({ running: false })
                anchors { left: parent.left; leftMargin: 24; right: parent.right; rightMargin: 20; bottom: promise.top; bottomMargin: 28 }
                spacing: 6
                visible: st.running
                Timer { interval: 2000; running: win.visible; repeat: true; triggeredOnStart: true
                    onTriggered: progress.st = cfg.content_progress() }
                Item {
                    width: parent.width; height: what.height
                    Text { id: what; text: win.tr("Reading contents"); color: win.label; font.family: win.mono; font.pixelSize: 12 }
                    Text { anchors.right: parent.right; visible: progress.st.percent >= 0; text: win.tr("{n}%", { n: progress.st.percent })
                        color: win.text; font.family: win.mono; font.pixelSize: 12 }
                }
                Rectangle {
                    width: parent.width; height: 2; color: win.line
                    Rectangle { height: parent.height; color: win.accent
                        width: progress.st.percent >= 0 ? parent.width * progress.st.percent / 100 : 0 }
                }
                Small {
                    width: parent.width
                    text: progress.st.waiting ? win.tr("Starting in a moment.")
                        : progress.st.total ? win.tr("{n} of {total} files. You can keep searching.", { n: progress.st.done_text, total: progress.st.total_text })
                        : win.tr("Preparing the list of files.")
                }
            }
            // The promise, always in sight.
            Column {
                id: promise
                // Set when the search refuses to start: the command that removes it.
                property string blocked: ""
                Timer { interval: 5000; running: win.visible; repeat: true; triggeredOnStart: true
                    onTriggered: promise.blocked = cfg.blocked() }
                anchors { left: parent.left; leftMargin: 24; right: parent.right; rightMargin: 20; bottom: parent.bottom; bottomMargin: 24 }
                spacing: 6
                Rectangle { width: 24; height: 2; color: win.accent }
                Text {
                    width: parent.width; text: promise.blocked ? win.tr("The search is stopped.") : win.tr("Nothing leaves this PC.")
                    color: win.text; font.family: win.mono; font.pixelSize: 13; wrapMode: Text.WordWrap
                }
                Small { width: parent.width; text: promise.blocked
                    ? win.tr("This system no longer lets it block its own Internet access, and it refuses to run without that protection. To remove it and free its key:")
                    : win.tr("The search has no Internet access.") }
                TextEdit {
                    width: parent.width; visible: promise.blocked !== ""; text: promise.blocked
                    readOnly: true; selectByMouse: true; wrapMode: TextEdit.WrapAnywhere
                    color: win.text; selectionColor: win.accent; font.family: win.mono; font.pixelSize: 12
                }
            }
        }

        // Current section.
        Flickable {
            id: pages
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentHeight: page.implicitHeight + 64
            boundsBehavior: Flickable.StopAtBounds
            function reload() { loader.active = false; loader.active = true }
            Connections { target: win; function onSectionChanged() { pages.contentY = 0; pages.reload() } }

            Item {
                id: page
                x: 36; y: 32
                width: pages.width - 72
                implicitHeight: loader.item ? loader.item.implicitHeight : 0
                Loader {
                    id: loader
                    width: parent.width
                    sourceComponent: ({ sources: sourcesPage, places: placesPage, synonyms: synonymsPage, index: indexPage, about: aboutPage })[win.section]
                }
            }
        }
    }

    // --- What it shows -----------------------------------------------------------
    Component {
        id: sourcesPage
        Column {
            id: sp
            spacing: 6
            property var items: cfg.sources()
            function isOn(key) { const s = items.find(x => x.key === key); return s ? s.on : true }
            Heading { text: win.tr("What it shows") }
            Small { width: parent.width; bottomPadding: 12; text: win.tr("What is turned off is neither read nor shown. Takes effect the next time the search opens.") }
            Repeater {
                model: sp.items
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    readonly property bool child: modelData.parent !== ""
                    // A sub-option only counts while its parent is on.
                    readonly property bool usable: !modelData.missing && (!child || sp.isOn(modelData.parent))
                    property bool on: modelData.on
                    width: sp.width - (child ? 28 : 0); x: child ? 28 : 0
                    height: Math.max(54, col.implicitHeight + 20)
                    opacity: usable ? 1 : modelData.missing ? 0.7 : 0.4   // the reason must stay readable
                    color: row.containsMouse && usable ? "#121010" : "transparent"
                    border.color: win.line
                    Column {
                        id: col
                        anchors { left: parent.left; leftMargin: 16; right: sw.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
                        spacing: 2
                        Label { text: modelData.label; color: on ? win.text : win.label }
                        Small { width: parent.width; text: modelData.key === "ocr_images" && on
                            ? win.tr("In: {folders}", { folders: cfg.ocr_folders().map(f => f.where).join(", ") }) : modelData.hint }
                    }
                    Switch { id: sw; on: parent.on; anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter } }
                    MouseArea {
                        id: row; anchors.fill: parent; hoverEnabled: true; enabled: parent.usable
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (modelData.key === "ocr_images" && !parent.on && cfg.ocr_folders().length === 0) {
                                // On = pick the folders first: across a whole disk it would keep
                                // the PC busy for hours. "Where to look" opens with the chooser.
                                win.pickOcr = true; win.section = "places"; return
                            }
                            parent.on = !parent.on
                            cfg.set_source(modelData.key, parent.on)
                            const a = sp.items.slice(); a[index] = Object.assign({}, a[index], { on: parent.on }); sp.items = a
                        }
                    }
                }
            }
        }
    }

    // --- Where to look ----------------------------------------------------------------
    Component {
        id: placesPage
        Column {
            id: pp
            spacing: 6
            property var disks: cfg.disks()
            property var forbidden: cfg.forbidden()
            property var ocr: cfg.ocr_folders()
            // The page is built twice on a section change (binding, then reload): the flag is
            // cleared only once both are done.
            Component.onCompleted: if (win.pickOcr) { chooser.start("ocr"); Qt.callLater(() => win.pickOcr = false) }
            property var ignored: cfg.ignored()

            Heading { text: win.tr("Where to look") }
            Small { width: parent.width; bottomPadding: 12; text: win.tr("The disks where the search reads file names, and their text if “Text in files” is on.") }
            Repeater {
                model: pp.disks
                delegate: Rectangle {
                    required property var modelData
                    property bool on: modelData.on
                    width: pp.width; height: 50
                    color: dk.containsMouse ? "#121010" : "transparent"
                    border.color: win.line
                    Rectangle {
                        id: box
                        anchors { left: parent.left; leftMargin: 16; verticalCenter: parent.verticalCenter }
                        width: 16; height: 16; color: parent.on ? win.accent : "transparent"
                        border.color: parent.on ? win.accent : win.secondary
                        Text { anchors.centerIn: parent; text: "✓"; visible: parent.parent.on; color: win.bg; font.pixelSize: 12; font.bold: true }
                    }
                    Column {
                        anchors { left: box.right; leftMargin: 14; verticalCenter: parent.verticalCenter }
                        Label { text: modelData.label; color: on ? win.text : win.label }
                        Small { text: modelData.where }
                    }
                    MouseArea { id: dk; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: { parent.on = !parent.on; cfg.set_disk(modelData.path, parent.on) } }
                }
            }
            Small { width: parent.width; topPadding: 4; text: win.tr("All checked: a disk plugged in later will be read too.") }

            Item { width: 1; height: 22 }
            Heading { text: win.tr("Excluded folders") }
            Small { width: parent.width; bottomPadding: 12; text: win.tr("Never read, never kept. Their contents disappear from the results and the index.") }
            Repeater {
                model: pp.forbidden
                delegate: ListRow {
                    required property var modelData
                    main: modelData.where
                    onRemoved: { cfg.remove_forbidden(modelData.path); pp.forbidden = cfg.forbidden() }
                }
            }
            Small { visible: pp.forbidden.length === 0; text: win.tr("None yet."); bottomPadding: 4 }
            TextButton { caption: win.tr("Exclude folders…"); visible: !chooser.visible; onClicked: chooser.start("forbid") }

            // In-window chooser: several folders at once, from anywhere (the system's folder
            // dialog only takes one). Box or Ctrl+click = check; click on a name = go inside.
            Rectangle {
                id: chooser
                objectName: "chooser"
                Component.onCompleted: win.chooserItem = chooser
                Component.onDestruction: if (win.chooserItem === chooser) win.chooserItem = null
                visible: false
                width: pp.width; height: 420
                color: "transparent"; border.color: win.accent
                property var here: ({ path: "", where: "", parent: "", items: [] })
                property var picked: []          // paths
                property string mode: "forbid"   // or "ocr": folders where text in images is read
                readonly property bool ocr: mode === "ocr"
                function start(m) {
                    mode = m || "forbid"; picked = []; go(""); visible = true
                    // Bring the whole chooser into view.
                    reveal.restart()
                }
                // Once the page has grown to hold it (a frame later), scroll the chooser into view.
                Timer { id: reveal; interval: 60
                    onTriggered: pages.contentY = Math.max(0, Math.min(chooser.mapToItem(page, 0, 0).y - 12, pages.contentHeight - pages.height)) }
                function go(path) { here = cfg.folder(path); folders.positionViewAtBeginning() }
                function toggle(path) {
                    const i = picked.indexOf(path)
                    picked = i >= 0 ? picked.filter(p => p !== path) : picked.concat([path])
                }
                // Already forbidden: shown as such, not pickable again.
                function banned(path) { return pp.forbidden.some(f => path === f.abs || path.startsWith(f.abs + "/")) }
                function chosen(path) { return ocr && pp.ocr.some(f => path === f.abs || path.startsWith(f.abs + "/")) }

                Column {
                    anchors { fill: parent; margins: 1 }
                    // Where we are.
                    Rectangle {
                        width: parent.width; height: 44; color: win.raised
                        Text {
                            id: up
                            anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                            text: win.tr("‹ Up"); visible: chooser.here.path !== ""
                            color: upArea.containsMouse ? win.accent : win.label; font.family: win.mono; font.pixelSize: 13
                            MouseArea { id: upArea; anchors.fill: parent; anchors.margins: -8; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: chooser.go(chooser.here.parent) }
                        }
                        Text {
                            anchors { left: up.visible ? up.right : parent.left; leftMargin: up.visible ? 18 : 14; right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
                            text: chooser.here.where; elide: Text.ElideMiddle
                            color: win.text; font.family: win.mono; font.pixelSize: 13
                        }
                    }
                    ListView {
                        id: folders
                        width: parent.width; height: parent.height - 44 - 56
                        clip: true; boundsBehavior: Flickable.StopAtBounds
                        model: chooser.here.items
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool off: chooser.banned(modelData.path) || chooser.chosen(modelData.path)
                            readonly property bool on: chooser.picked.indexOf(modelData.path) >= 0
                            width: folders.width; height: modelData.sub ? 48 : 38
                            color: on ? "#1A1414" : (fa.containsMouse ? "#121010" : "transparent")
                            Rectangle {
                                id: fbox
                                anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                                width: 16; height: 16
                                color: parent.on ? win.accent : "transparent"
                                border.color: parent.off ? "#3A3737" : (parent.on ? win.accent : win.secondary)
                                Text { anchors.centerIn: parent; text: "✓"; visible: parent.parent.on; color: win.bg; font.pixelSize: 12; font.bold: true }
                                MouseArea { anchors.fill: parent; anchors.margins: -10; enabled: !parent.parent.off; cursorShape: Qt.PointingHandCursor
                                    onClicked: chooser.toggle(modelData.path) }
                            }
                            Column {
                                anchors { left: fbox.right; leftMargin: 14; right: arrow.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                                Label { width: parent.width; text: modelData.name; elide: Text.ElideRight
                                    color: parent.parent.off ? "#5E5A5A" : (parent.parent.on ? win.text : win.label) }
                                Small { width: parent.width; text: parent.parent.off ? (chooser.banned(modelData.path) ? win.tr("excluded") : win.tr("already chosen")) : modelData.sub; visible: text !== ""; wrapMode: Text.NoWrap; elide: Text.ElideMiddle }
                            }
                            Text { id: arrow; anchors.right: parent.right; anchors.rightMargin: 14; anchors.verticalCenter: parent.verticalCenter
                                text: "›"; color: win.secondary; font.family: win.mono; font.pixelSize: 16 }
                            MouseArea {
                                id: fa; anchors.fill: parent; anchors.leftMargin: 40; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: (ev) => {
                                    if (ev.modifiers & Qt.ControlModifier) { if (!parent.off) chooser.toggle(modelData.path) }
                                    else chooser.go(modelData.path)
                                }
                            }
                        }
                        Small { anchors.centerIn: parent; visible: folders.count === 0; text: win.tr("No subfolder here.") }
                    }
                    // What will happen.
                    Rectangle {
                        width: parent.width; height: 56; color: win.raised
                        Small {
                            anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                            text: chooser.picked.length ? (chooser.picked.length === 1 ? win.tr("1 folder checked") : win.tr("{n} folders checked", { n: chooser.picked.length }))
                                                         : chooser.ocr ? win.tr("Check the folders whose images should be read.")
                                                                       : win.tr("Check the folders to exclude, here or elsewhere.")
                        }
                        Row {
                            anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                            spacing: 8
                            TextButton { caption: win.tr("Cancel"); onClicked: chooser.visible = false }
                            TextButton {
                                visible: chooser.picked.length > 0
                                caption: chooser.ocr ? (chooser.picked.length === 1 ? win.tr("Read this folder") : win.tr("Read these {n} folders", { n: chooser.picked.length }))
                                       : chooser.picked.length === 1 ? win.tr("Exclude this folder") : win.tr("Exclude these {n} folders", { n: chooser.picked.length })
                                onClicked: {
                                    if (chooser.ocr) { cfg.add_ocr_folders(chooser.picked); pp.ocr = cfg.ocr_folders() }
                                    else { cfg.add_forbidden_many(chooser.picked); pp.forbidden = cfg.forbidden() }
                                    chooser.visible = false
                                }
                            }
                        }
                    }
                }
            }

            Item { width: 1; height: 22 }
            Heading { text: win.tr("Text in images") }
            Small { width: parent.width; bottomPadding: 12
                text: win.tr("Read only in these folders. The first pass can take a while.") }
            Repeater {
                model: pp.ocr
                delegate: ListRow {
                    required property var modelData
                    main: modelData.where
                    onRemoved: { cfg.remove_ocr_folder(modelData.path); pp.ocr = cfg.ocr_folders() }
                }
            }
            Small { visible: pp.ocr.length === 0; text: win.tr("None: the text in images is not read."); bottomPadding: 4 }
            TextButton { caption: win.tr("Choose folders…"); visible: !chooser.visible; onClicked: chooser.start("ocr") }

            Item { width: 1; height: 22 }
            Heading { text: win.tr("Ignored names") }
            Small { width: parent.width; bottomPadding: 12; text: win.tr("Folders and files ignored everywhere, by name. * matches anything (*.tmp). Names that start with a dot are always ignored.") }
            Flow {
                width: pp.width; spacing: 6
                Repeater {
                    model: pp.ignored
                    delegate: Rectangle {
                        required property string modelData
                        width: chip.implicitWidth + 40; height: 30
                        color: "transparent"; border.color: win.line
                        Text { id: chip; x: 12; anchors.verticalCenter: parent.verticalCenter; text: modelData; color: win.label; font.family: win.mono; font.pixelSize: 13 }
                        Text {
                            anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
                            text: "×"; color: x2.containsMouse ? win.accent : win.secondary; font.family: win.mono; font.pixelSize: 15
                            MouseArea { id: x2; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { cfg.remove_ignored(modelData); pp.ignored = cfg.ignored() } }
                        }
                    }
                }
            }
            Row {
                topPadding: 6; spacing: 8
                Field { id: newName; width: 260; placeholder: win.tr("name or *.extension"); onAccepted: addName.clicked() }
                TextButton { id: addName; caption: win.tr("Add")
                    onClicked: if (newName.value.trim()) { cfg.add_ignored(newName.value); newName.value = ""; pp.ignored = cfg.ignored() } }
            }
        }
    }

    // --- Synonyms ------------------------------------------------------------------
    Component {
        id: synonymsPage
        Column {
            id: sy
            spacing: 6
            property var items: cfg.synonyms()
            Heading { text: win.tr("Synonyms") }
            Small { width: parent.width; bottomPadding: 12; text: win.tr("Typing one word also searches for another. Example: “pic” also finds “photo”.") }
            Repeater {
                model: sy.items
                delegate: ListRow {
                    required property var modelData
                    main: modelData.word + "  →  " + modelData.means
                    onRemoved: { cfg.remove_synonym(modelData.word); sy.items = cfg.synonyms() }
                }
            }
            Small { visible: sy.items.length === 0; text: win.tr("None yet."); bottomPadding: 4 }
            Row {
                topPadding: 6; spacing: 8
                Field { id: word; width: 150; placeholder: win.tr("typed word"); onAccepted: means.forceActiveFocus() }
                Text { anchors.verticalCenter: parent.verticalCenter; text: "→"; color: win.secondary; font.family: win.mono; font.pixelSize: 14 }
                Field { id: means; width: 190; placeholder: win.tr("also search for"); onAccepted: addSyn.clicked() }
                TextButton { id: addSyn; caption: win.tr("Add")
                    onClicked: if (word.value.trim() && means.value.trim()) {
                        cfg.add_synonym(word.value, means.value); word.value = ""; means.value = ""; sy.items = cfg.synonyms() } }
            }
        }
    }

    // --- The index --------------------------------------------------------------------
    Component {
        id: indexPage
        Column {
            id: ix
            spacing: 6
            property var info: cfg.index_info()
            Timer { interval: 3000; running: true; repeat: true; onTriggered: ix.info = cfg.index_info() }
            Heading { text: win.tr("The index") }
            Small { width: parent.width; bottomPadding: 12; text: win.tr("What the search keeps so it can answer fast. Everything stays on this PC, and only your account can read it.") }
            Repeater {
                model: [
                    { label: win.tr("File names"), value: ix.info.names },
                    { label: win.tr("Text of the files"), value: ix.info.content },
                    { label: win.tr("What it has learned from your choices"), value: ix.info.learned },
                    { label: win.tr("Copies of the history (in memory)"), value: ix.info.memory }
                ]
                delegate: Rectangle {
                    required property var modelData
                    width: ix.width; height: 40; color: "transparent"; border.color: win.line
                    Label { anchors.left: parent.left; anchors.leftMargin: 16; anchors.verticalCenter: parent.verticalCenter; text: modelData.label }
                    Label { anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; text: modelData.value; color: win.text }
                }
            }
            Small { width: parent.width; topPadding: 4; text: win.tr("On the disk, in {folder}. The copies of the history stay in memory and are erased when the PC shuts down.", { folder: ix.info.where }) }

            Item { width: 1; height: 22 }
            Column {
                width: ix.width; spacing: 16
                Column {
                    width: parent.width; spacing: 6
                    TextButton { caption: win.tr("Rebuild the index"); onClicked: cfg.rebuild() }
                    Small { width: parent.width; text: win.tr("Reads the names of all files again. Takes a few minutes; you can keep searching.") }
                }
                Column {
                    width: parent.width; spacing: 6
                    TextButton { caption: win.tr("Forget what it has learned"); danger: true; onClicked: { cfg.forget_learned(); ix.info = cfg.index_info() } }
                    Small { width: parent.width; text: win.tr("It forgets which results you pick for which words, and which apps you open most often.") }
                }
                Column {
                    width: parent.width; spacing: 6
                    TextButton { caption: win.tr("Delete the index"); danger: true; onClicked: { cfg.delete_index(); ix.info = cfg.index_info() } }
                    Small { width: parent.width; text: win.tr("Deletes everything it keeps about your files, names and text. It then starts over from scratch: names in a few minutes, text in several hours.") }
                }
            }
        }
    }

    // --- About -------------------------------------------------------------------
    // Addresses are plain text to copy: nothing here opens the browser.
    component Copyable: TextEdit {
        readOnly: true; selectByMouse: true; color: win.label; selectionColor: win.accent
        font.family: win.mono; font.pixelSize: 13; wrapMode: TextEdit.WrapAnywhere
    }
    Component {
        id: aboutPage
        Column {
            id: ab
            spacing: 6
            readonly property var info: cfg.about()
            Heading { text: "Tozen Search" }
            Label { width: parent.width; wrapMode: Text.WordWrap; lineHeight: 1.25; text: win.tr("Imagined, directed and polished by SAKIΞ. With thanks to Claude for the kind collaboration.") }
            Copyable { width: parent.width; topPadding: 4; text: "sakie.me" }
            Copyable { width: parent.width; visible: text !== ""; text: ab.info.repository }

            Item { width: 1; height: 22 }
            Heading { text: win.tr("License") }
            Small { width: parent.width; text: win.tr("Free software, under the GNU GPL version 3: you may use it, share it and change it. It comes without any warranty.") }
            Small { width: parent.width; text: win.tr("The Tozen names and logos belong to SAKIΞ. A modified version takes another name and keeps these credits.") }
            Copyable { width: parent.width; topPadding: 4; font.pixelSize: 12; text: ab.info.license }

            Item { width: 1; height: 22 }
            Heading { text: win.tr("It relies on") }
            Repeater {
                model: [["PyQt6", "GPL 3"], ["Qt", "LGPL 3"], ["Recoll", "GPL 2+"], ["Tesseract", "Apache 2.0"],
                        ["Poppler", "GPL 2 / 3"], ["Mutagen", "GPL 2+"], ["PyGObject", "LGPL 2.1+"], ["Pillow", "MIT-CMU"], ["RapidFuzz", "MIT"], ["cbor2", "MIT"]]
                delegate: Item {
                    required property var modelData
                    width: ab.width; height: 22
                    Small { text: modelData[0]; color: win.label }
                    Small { anchors.right: parent.right; text: modelData[1] }
                }
            }
        }
    }
}
