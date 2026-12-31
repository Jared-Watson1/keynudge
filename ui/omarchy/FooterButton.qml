import QtQuick

Rectangle {
  id: button

  property string label: ""
  property var caps: []
  property string family: ""
  property bool strong: false
  signal clicked()

  implicitWidth: row.implicitWidth + 20
  implicitHeight: 36
  radius: 9
  color: Qt.rgba(1, 1, 1, mouse.containsMouse ? 0.06 : 0)

  Row {
    id: row
    anchors.centerIn: parent
    spacing: 4

    Text {
      anchors.verticalCenter: parent.verticalCenter
      rightPadding: 4
      textFormat: Text.PlainText
      text: button.label
      color: button.strong ? "#f5f5f7" : "#b9b9c0"
      font { family: button.family; pixelSize: 14; weight: button.strong ? Font.Medium : Font.Normal }
    }
    Repeater {
      model: button.caps
      Keycap {
        required property string modelData
        label: modelData
        family: button.family
      }
    }
  }

  MouseArea {
    id: mouse
    anchors.fill: parent
    hoverEnabled: true
    onClicked: button.clicked()
  }
}
