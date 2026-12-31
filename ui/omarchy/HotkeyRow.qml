import QtQuick

Rectangle {
  id: row

  property var hotkey: ({})
  property bool selected: false
  property bool hovered: false
  property string family: ""
  property string overlapLabel: ""
  property string thenLabel: ""

  implicitHeight: 46
  radius: 10
  color: Qt.rgba(1, 1, 1, selected ? 0.12 : hovered ? 0.05 : 0)

  AppIcon {
    id: icon
    app: row.hotkey.app || ""
    anchors { left: parent.left; leftMargin: 12; verticalCenter: parent.verticalCenter }
  }

  Text {
    id: action
    anchors { left: icon.right; leftMargin: 12; verticalCenter: parent.verticalCenter }
    width: Math.min(implicitWidth, row.width - icon.width - side.width - app.width - 74)
    textFormat: Text.PlainText
    text: row.hotkey.action || ""
    elide: Text.ElideRight
    color: "#f5f5f7"
    font { family: row.family; pixelSize: 15; weight: Font.Medium }
  }

  Text {
    id: app
    anchors { left: action.right; leftMargin: 12; verticalCenter: parent.verticalCenter }
    textFormat: Text.PlainText
    text: row.hotkey.where || ""
    color: "#b0b0b8"
    font { family: row.family; pixelSize: 15 }
  }

  Row {
    id: side
    anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter }
    spacing: 12

    Text {
      anchors.verticalCenter: parent.verticalCenter
      visible: (row.hotkey.overlap || []).length > 0
      textFormat: Text.PlainText
      text: row.overlapLabel
      color: "#ffc27a"
      font { family: row.family; pixelSize: 13 }
    }

    Row {
      anchors.verticalCenter: parent.verticalCenter
      spacing: 6

      Repeater {
        model: row.hotkey.caps || []

        Row {
          id: step
          required property int index
          required property var modelData
          spacing: 4

          Text {
            anchors.verticalCenter: parent.verticalCenter
            visible: step.index > 0
            rightPadding: 2
            textFormat: Text.PlainText
            text: row.thenLabel
            color: "#b0b0b8"
            font { family: row.family; pixelSize: 12 }
          }

          Repeater {
            model: step.modelData
            Keycap {
              required property string modelData
              label: modelData
              family: row.family
            }
          }
        }
      }
    }
  }
}
