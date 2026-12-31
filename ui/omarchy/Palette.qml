import QtQuick
import QtQuick.Effects
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Wayland
import qs.Commons as Commons
import qs.Ui
import "Command.js" as Command
import "Search.js" as Search

// Shows what `keynudge palette --json` says, and calls keynudge for everything else.
// It never reads or writes a config file itself.
Item {
  id: root

  // Given by Omarchy's shell.
  property var shell: null
  property var manifest: null
  property bool opened: false

  property var content: ({ hotkeys: [], apps: [], messages: [], watch: [], look: {}, spelling: { modifiers: {}, keys: {}, shifted: {} } })
  property string raw: ""
  property bool loaded: false
  property bool failed: false
  property double readAt: 0

  property string filter: ""  // an app, "overlaps", or everything
  property string popup: ""  // "filter" or "actions"
  property string notice: ""
  property int selected: 0
  property var found: []

  readonly property var hotkey: found[selected] || null
  readonly property var look: content.look
  readonly property string family: look.font || "Inter"
  readonly property int corners: look.corners === undefined ? 16 : look.corners
  readonly property bool glassy: look.background === "glassy" && look.blur === true
  readonly property color panelColor: glassy ? Qt.rgba(20 / 255, 20 / 255, 22 / 255, 0.6)
    : look.background === "transparent" || look.background === "glassy" ? Qt.rgba(16 / 255, 16 / 255, 18 / 255, 0.86)
    : "#161618"

  // --- opening and closing

  function open(payload) {
    query.text = ""
    filter = ""
    popup = ""
    notice = ""
    search()
    opened = true
    Qt.callLater(function() { query.forceActiveFocus() })
    // A change made inside a running app is not announced, so read again now and then.
    if (Date.now() - readAt > 60000) refresh()
  }

  function close() {
    opened = false
    popup = ""
  }

  function dismiss() {
    close()
    if (shell && typeof shell.hide === "function") shell.hide(manifest ? manifest.id : "keynudge.palette")
  }

  function toggleOpen() {
    if (opened) dismiss()
    // With nothing to show, stay away. Omarchy's own list then opens, see hyprland.lua.
    else if (failed) refresh()
    else open("{}")
  }

  // For a hotkey of the user's own. Super + K comes as an event, see hyprland.lua.
  GlobalShortcut {
    appid: "keynudge"
    name: "palette"
    description: "Open Keynudge"
    onPressed: root.toggleOpen()
  }

  // --- the list, read ahead of time

  function refresh() {
    if (reader.running) again.restart()
    else reader.running = true
  }

  function show(text) {
    readAt = Date.now()
    if (text === raw) return
    try {
      var data = JSON.parse(text)
      if (data.version !== 1) throw new Error("unknown version " + data.version)
      raw = text
      var id = hotkey ? hotkey.id : ""
      content = data
      loaded = true
      failed = false
      search(id)
    } catch (error) {
      console.warn("keynudge:", error)
      failed = !loaded
    }
  }

  Process {
    id: reader
    command: Command.command.concat(["palette", "--json"])
    stdout: StdioCollector { id: output }
    onExited: function(code) {
      if (code === 0) root.show(output.text)
    }
    // Also when the command could not be started at all.
    onRunningChanged: if (!running) Qt.callLater(function() { root.failed = !root.loaded })
  }

  Timer {
    id: again
    interval: 150
    onTriggered: root.refresh()
  }

  Connections {
    target: Hyprland
    function onRawEvent(event) {
      if (event.name === "custom" && event.data === "keynudge-palette") root.toggleOpen()
      else if (event.name === "configreloaded" || event.name === "activelayout") again.restart()
    }
  }

  Instantiator {
    model: root.content.watch
    delegate: FileView {
      required property string modelData
      path: modelData
      preload: false
      printErrors: false
      watchChanges: true
      onFileChanged: {
        reload()
        again.restart()
      }
    }
  }

  Component.onCompleted: refresh()

  // --- searching

  function inFilter() {
    if (filter === "overlaps") return content.hotkeys.filter(function(h) { return h.overlap.length > 0 })
    if (filter) return content.hotkeys.filter(function(h) { return h.app === filter })
    return content.hotkeys
  }

  function search(keep) {
    found = Search.find(inFilter(), query.text, content.spelling)
    var index = keep ? found.findIndex(function(h) { return h.id === keep }) : 0
    select(Math.max(0, index))
    if (!keep) list.positionViewAtBeginning()
  }

  function select(index) {
    gate.reset()
    selected = Math.max(0, Math.min(found.length - 1, index))
    list.positionViewAtIndex(selected, ListView.Contain)
    if (selected === 0) list.positionViewAtBeginning()
  }

  // --- what can be done

  function run(arguments_) {
    Quickshell.execDetached(Command.command.concat(arguments_))
  }

  function runSelected() {
    if (!hotkey) return
    if (!hotkey.run) {
      notice = strings.t("status.cannotRun")
      return
    }
    var id = hotkey.id
    dismiss()
    run(["run", id])
  }

  readonly property var filters: {
    var count = function(test) { return Commons.I18n.formatNumber(content.hotkeys.filter(test).length) }
    var items = [{ value: "", label: strings.t("filter.all"), detail: count(function() { return true }) }]
    content.apps.forEach(function(app) {
      items.push({ value: app.app, label: app.title, detail: count(function(h) { return h.app === app.app }) })
    })
    items.push({ value: "overlaps", label: strings.t("filter.overlaps"), detail: count(function(h) { return h.overlap.length > 0 }) })
    return items
  }
  readonly property int filterIndex: Math.max(0, filters.findIndex(function(f) { return f.value === filter }))

  readonly property var actions: {
    var items = []
    if (hotkey && hotkey.run) items.push({ value: "run", label: strings.t("action.run"), detail: "Ctrl ↵" })
    items.push({ value: "background", label: strings.t("action.background").arg(strings.t("background." + (look.choice || "follow"))) })
    items.push({ value: "config", label: strings.t("action.config") })
    return items
  }

  function toggle(name) {
    popup = popup === name ? "" : name
    filterPopup.index = filterIndex
    actionPopup.index = 0
  }

  function chooseFilter(index) {
    filter = filters[index].value
    popup = ""
    search()
  }

  function chooseAction(index) {
    var action = actions[index].value
    if (action === "run") {
      runSelected()
    } else if (action === "background") {
      var order = ["follow", "opaque", "transparent", "glassy"]
      background.command = Command.command.concat(["background", order[(order.indexOf(look.choice) + 1) % order.length]])
      background.running = true
    } else {
      dismiss()
      run(["config"])
    }
  }

  Process {
    id: background
    onExited: root.refresh()
  }

  function back() {
    if (popup) popup = ""
    else if (query.text) query.text = ""
    else if (filter) chooseFilter(0)
    else dismiss()
  }

  function pressed(event) {
    var control = event.modifiers & Qt.ControlModifier
    var enter = event.key === Qt.Key_Return || event.key === Qt.Key_Enter
    var tab = event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab
    var list_ = popup === "filter" ? filterPopup : popup === "actions" ? actionPopup : null
    notice = ""
    if (event.key === Qt.Key_Escape) back()
    else if (control && event.key === Qt.Key_K) toggle("actions")
    else if (control && enter) runSelected()
    else if (list_ && (event.key === Qt.Key_Down || event.key === Qt.Key_Tab)) list_.move(1)
    else if (list_ && (event.key === Qt.Key_Up || event.key === Qt.Key_Backtab)) list_.move(-1)
    else if (list_ && enter) list_.chosen(list_.index)
    else if (tab) toggle("filter")
    else if (event.key === Qt.Key_Down) select(selected + 1)
    else if (event.key === Qt.Key_Up) select(selected - 1)
    else if (event.key === Qt.Key_PageDown) select(selected + 8)
    else if (event.key === Qt.Key_PageUp) select(selected - 8)
    else if (enter) notice = strings.t("status.change")
    else return
    event.accepted = true
  }

  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  PointerMoveGate { id: gate; referenceItem: card }

  OverlayWindow {
    id: window
    shown: root.opened
    WlrLayershell.namespace: "keynudge"
    BackgroundEffect.blurRegion: root.glassy ? blurred : null

    Region { id: blurred; item: card; radius: root.corners }

    MouseArea {
      anchors.fill: parent
      onClicked: root.dismiss()
    }

    RectangularShadow {
      anchors.fill: card
      visible: root.look.background === "opaque"
      radius: root.corners
      blur: 80
      offset.y: 30
      color: Qt.rgba(0, 0, 0, 0.55)
    }

    Rectangle {
      id: card
      width: Math.min(800, window.width - 24)
      height: Math.min(536, window.height - 24)
      x: Math.round((window.width - width) / 2)
      y: Math.round(Math.min((window.height - height) / 2, window.height * 0.1475))
      radius: root.corners
      color: root.panelColor
      border { width: 1; color: Qt.rgba(1, 1, 1, 0.22) }

      MouseArea {
        anchors.fill: parent
        onClicked: root.popup = ""
      }

      // --- search field and filter

      Item {
        id: header
        width: parent.width
        height: 68

        TextInput {
          id: query
          anchors { left: parent.left; leftMargin: 24; right: filterButton.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
          focus: true
          clip: true
          color: "#f5f5f7"
          selectionColor: Qt.rgba(1, 1, 1, 0.25)
          font { family: root.family; pixelSize: 21 }
          Keys.priority: Keys.BeforeItem
          Keys.onPressed: function(event) { root.pressed(event) }
          onTextChanged: if (root.opened) {
            root.popup = ""
            root.search()
          }

          Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: !query.text && !query.preeditText
            textFormat: Text.PlainText
            text: strings.t("search")
            color: "#a9a9b0"
            font: query.font
          }
        }

        Rectangle {
          id: filterButton
          anchors { right: parent.right; rightMargin: 16; verticalCenter: parent.verticalCenter }
          width: filterRow.implicitWidth + 20
          height: 44
          radius: 10
          color: Qt.rgba(1, 1, 1, filterMouse.containsMouse || root.popup === "filter" ? 0.06 : 0)

          Row {
            id: filterRow
            anchors.centerIn: parent
            spacing: 8
            Text {
              anchors.verticalCenter: parent.verticalCenter
              textFormat: Text.PlainText
              text: root.filters[root.filterIndex].label
              color: "#b9b9c0"
              font { family: root.family; pixelSize: 15 }
            }
            Keycap { label: "Tab"; family: root.family }
          }
          MouseArea {
            id: filterMouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: root.toggle("filter")
          }
        }

        Rectangle {
          anchors.bottom: parent.bottom
          width: parent.width
          height: 1
          color: Qt.rgba(1, 1, 1, 0.09)
        }
      }

      // --- the hotkeys

      ListView {
        id: list
        anchors { top: header.bottom; bottom: footer.top; left: parent.left; right: parent.right; leftMargin: 10; rightMargin: 10 }
        clip: true
        reuseItems: true
        boundsBehavior: Flickable.StopAtBounds
        model: root.found
        bottomMargin: 10

        header: Text {
          topPadding: 16
          bottomPadding: 6
          leftPadding: 14
          visible: root.found.length > 0
          textFormat: Text.PlainText
          text: query.text || root.filter
            ? strings.tn("heading.found", root.found.length).arg(Commons.I18n.formatNumber(root.found.length))
            : strings.t("heading.all")
          color: "#b9b9c0"
          font { family: root.family; pixelSize: 13 }
        }

        delegate: HotkeyRow {
          id: row
          required property int index
          required property var modelData
          width: ListView.view.width
          hotkey: modelData
          family: root.family
          overlapLabel: strings.t("overlap")
          thenLabel: strings.t("then")
          selected: index === root.selected
          hovered: mouse.containsMouse

          MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onPositionChanged: function(event) {
              if (gate.moved(mouse, event) && !root.popup) root.selected = row.index
            }
            onClicked: function(event) {
              if (root.popup) root.popup = ""
              root.notice = ""
              root.selected = row.index
              if (event.button === Qt.RightButton) root.toggle("actions")
            }
          }
        }

        WheelHandler {
          acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
          target: null
          onWheel: function(event) {
            gate.reset()
            Commons.Util.wheelScroll(list, event, 46 * 3)
          }
        }
      }

      Text {
        anchors.centerIn: list
        width: list.width - 60
        visible: root.found.length === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        textFormat: Text.PlainText
        text: root.failed ? strings.t("failed") : root.loaded ? strings.t("none") : strings.t("loading")
        color: "#b9b9c0"
        font { family: root.family; pixelSize: 15 }
      }

      // --- what the selected one is about, and what can be done

      Item {
        id: footer
        anchors.bottom: parent.bottom
        width: parent.width
        height: 50

        Rectangle {
          width: parent.width
          height: 1
          color: Qt.rgba(1, 1, 1, 0.09)
        }

        Text {
          anchors { left: parent.left; leftMargin: 24; right: buttons.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
          textFormat: Text.PlainText
          elide: Text.ElideRight
          text: root.notice
            || (root.hotkey && root.hotkey.overlap[0])
            || root.content.messages[0]
            || strings.tn("status.count", root.content.hotkeys.length).arg(Commons.I18n.formatNumber(root.content.hotkeys.length))
          color: "#b9b9c0"
          font { family: root.family; pixelSize: 14 }
        }

        Row {
          id: buttons
          anchors { right: parent.right; rightMargin: 10; verticalCenter: parent.verticalCenter }
          spacing: 4

          FooterButton {
            visible: !!root.hotkey && root.hotkey.run
            label: strings.t("action.run")
            caps: ["Ctrl", "Enter"]
            family: root.family
            strong: true
            onClicked: root.runSelected()
          }
          FooterButton {
            label: strings.t("actions")
            caps: ["Ctrl", "K"]
            family: root.family
            onClicked: root.toggle("actions")
          }
        }
      }

      // --- popups

      PopupList {
        id: filterPopup
        visible: root.popup === "filter"
        anchors { right: parent.right; rightMargin: 16; top: header.bottom; topMargin: -6 }
        width: 212
        family: root.family
        items: root.filters
        onChosen: function(index) { root.chooseFilter(index) }
      }

      PopupList {
        id: actionPopup
        visible: root.popup === "actions"
        anchors { right: parent.right; rightMargin: 16; bottom: footer.top; bottomMargin: 6 }
        width: 300
        family: root.family
        items: root.actions
        onChosen: function(index) { root.chooseAction(index) }
      }
    }
  }
}
