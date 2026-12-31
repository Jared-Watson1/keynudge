import QtQuick

Rectangle {
  id: cap

  property string label: ""
  property string family: ""

  readonly property var symbols: ({ "Enter": "↵" })

  implicitWidth: Math.max(24, name.implicitWidth + 14)
  implicitHeight: 24
  radius: 6
  color: Qt.rgba(1, 1, 1, 0.07)
  border.width: 1
  border.color: Qt.rgba(1, 1, 1, 0.26)

  Text {
    id: name
    anchors.centerIn: parent
    textFormat: Text.PlainText
    text: cap.symbols[cap.label] || cap.label
    color: "#e4e4e8"
    font.family: cap.family
    font.pixelSize: 12
  }
}
