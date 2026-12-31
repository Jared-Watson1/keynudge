import QtQuick
import QtQuick.Shapes

// A line icon per app, in a small tile.
Rectangle {
  id: tile

  property string app: ""

  readonly property var drawings: ({
    "hyprland": "M3.5 3h9a1.5 1.5 0 0 1 1.5 1.5v5.5a1.5 1.5 0 0 1 -1.5 1.5h-9a1.5 1.5 0 0 1 -1.5 -1.5v-5.5a1.5 1.5 0 0 1 1.5 -1.5zM6 14h4",
    "tmux": "M3.5 2.5h9a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1 -1.5 1.5h-9a1.5 1.5 0 0 1 -1.5 -1.5v-8a1.5 1.5 0 0 1 1.5 -1.5zM8 2.5v11M8 8h6",
    "ghostty": "M3 4.5l3.5 3.5L3 11.5M8.5 12H13"
  })

  implicitWidth: 26
  implicitHeight: 26
  radius: 7
  color: Qt.rgba(1, 1, 1, 0.1)

  Shape {
    width: 16
    height: 16
    anchors.centerIn: parent
    preferredRendererType: Shape.CurveRenderer

    ShapePath {
      strokeColor: "#f5f5f7"
      strokeWidth: 1.4
      fillColor: "transparent"
      capStyle: ShapePath.RoundCap
      joinStyle: ShapePath.RoundJoin
      PathSvg { path: tile.drawings[tile.app] || "" }
    }
  }
}
