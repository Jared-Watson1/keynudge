import QtQuick
import QtQuick.Effects

// A small list over the palette: the app filter and the actions.
Rectangle {
  id: popup

  property var items: []  // { label, detail, act }
  property int index: 0
  property string family: ""
  signal chosen(int index)

  function move(by) {
    if (items.length) index = (index + by + items.length) % items.length
  }

  implicitHeight: column.implicitHeight + 12
  radius: 14
  color: "#1b1b1e"
  border { width: 1; color: Qt.rgba(1, 1, 1, 0.24) }

  RectangularShadow {
    anchors.fill: parent
    z: -1
    radius: parent.radius
    blur: 60
    offset.y: 20
    color: Qt.rgba(0, 0, 0, 0.6)
  }

  MouseArea { anchors.fill: parent }

  Column {
    id: column
    anchors { left: parent.left; right: parent.right; top: parent.top; margins: 6 }
    spacing: 2

    Repeater {
      model: popup.items

      Rectangle {
        id: entry
        required property int index
        required property var modelData

        width: column.width
        height: 40
        radius: 9
        color: Qt.rgba(1, 1, 1, index === popup.index ? 0.12 : 0)

        Text {
          anchors { left: parent.left; leftMargin: 12; right: detail.left; rightMargin: 8; verticalCenter: parent.verticalCenter }
          textFormat: Text.PlainText
          text: entry.modelData.label
          elide: Text.ElideRight
          color: "#f5f5f7"
          font { family: popup.family; pixelSize: 15 }
        }

        Text {
          id: detail
          anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
          textFormat: Text.PlainText
          text: entry.modelData.detail || ""
          color: "#b9b9c0"
          font { family: popup.family; pixelSize: 13 }
        }

        MouseArea {
          anchors.fill: parent
          hoverEnabled: true
          onPositionChanged: popup.index = entry.index
          onClicked: popup.chosen(entry.index)
        }
      }
    }
  }
}
