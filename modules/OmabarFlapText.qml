// A line of split-flap tiles, like an old departures board. Each character
// sits on its own tile in the accent color; when it changes, the top flap
// falls to show the new one, left to right in a short cascade. ":" draws a
// colon and " " a gap. Used by the Omabar clock and the world clock.
//
// The tiles are frosted glass by default: a faint wash of the text color with
// a hairline edge, so they sit in the bar's glass instead of on top of it.
// Set `solid` for the older dark, opaque tiles.
import QtQuick
import qs.Commons
import qs.Commons as Commons

Item {
  id: root

  property string text: ""
  property int tileHeight: 22
  property color accent: Commons.Color.accent
  property color base: Commons.Color.background
  property color ink: Commons.Color.foreground
  property bool solid: false
  property string fontName: "monospace"
  property int stagger: 70

  readonly property var slots: text.split("")
  readonly property int tileWidth: Math.round(tileHeight * 0.68)
  readonly property int tileRadius: Math.max(2, Math.round(tileHeight * 0.12))
  // Solid: a recess a shade darker than what it sits on, like hardware.
  // Glass: a thin wash of the text color that lets the bar show through.
  readonly property color tileFace: solid
    ? Qt.rgba(base.r * 0.55, base.g * 0.55, base.b * 0.55, 1)
    : Qt.rgba(ink.r, ink.g, ink.b, 0.075)
  readonly property color tileEdge: solid ? "transparent" : Qt.rgba(ink.r, ink.g, ink.b, 0.09)
  readonly property color hingeColor: solid ? Qt.rgba(0, 0, 0, 0.55) : Qt.rgba(base.r, base.g, base.b, 0.32)

  implicitWidth: board.implicitWidth
  implicitHeight: tileHeight
  baselineOffset: Math.round(tileHeight * 0.82)

  Row {
    id: board
    anchors.verticalCenter: parent.verticalCenter
    spacing: Style.space(2)

    Repeater {
      model: root.slots.length

      Item {
        id: slot
        required property int index
        readonly property string ch: root.slots[index] || " "
        readonly property bool separator: ch === ":" || ch === " "

        width: separator ? Math.round(root.tileWidth * 0.42) : root.tileWidth
        height: root.tileHeight

        // The colon between hours and minutes.
        Column {
          visible: slot.ch === ":"
          anchors.centerIn: parent
          spacing: Math.round(root.tileHeight * 0.2)
          Repeater {
            model: 2
            Rectangle {
              width: Math.max(3, Math.round(root.tileHeight * 0.12)); height: width; radius: width / 2
              color: root.accent
              opacity: root.solid ? 0.9 : 0.75
            }
          }
        }

        Flap {
          visible: !slot.separator
          anchors.fill: parent
          value: slot.ch
          delay: slot.index * root.stagger
        }
      }
    }
  }


  component Half: Item {
    id: halfItem
    property bool upper: true
    property string text: " "
    property real shade: 0
    // How much of this half a moving flap is covering, from the hinge out.
    // That part isn't drawn: glass tiles are see-through, so anything left
    // underneath a moving flap would show as a second, ghost character.
    property real cover: 0
    width: root.tileWidth
    height: root.tileHeight / 2

    Item {
      id: pane
      readonly property real hidden: halfItem.height * Math.max(0, Math.min(1, halfItem.cover))
      y: halfItem.upper ? 0 : hidden
      width: parent.width
      height: halfItem.height - hidden
      clip: true

      Rectangle {
        width: parent.width
        height: root.tileHeight
        y: halfItem.upper ? 0 : -root.tileHeight / 2 - pane.y
        radius: root.tileRadius
        color: root.tileFace
        border.width: root.solid ? 0 : 1
        border.color: root.tileEdge
        // Light from above: the top flap a touch brighter than the bottom.
        Rectangle {
          anchors.fill: parent
          radius: parent.radius
          gradient: Gradient {
            GradientStop { position: 0.0; color: Qt.rgba(1, 1, 1, root.solid ? 0.10 : 0.05) }
            GradientStop { position: 0.5; color: Qt.rgba(1, 1, 1, root.solid ? 0.03 : 0.015) }
            GradientStop { position: 0.5001; color: Qt.rgba(0, 0, 0, root.solid ? 0.10 : 0.0) }
            GradientStop { position: 1.0; color: Qt.rgba(0, 0, 0, root.solid ? 0.04 : 0.0) }
          }
        }
        Text {
          anchors.centerIn: parent
          text: halfItem.text
          color: root.accent
          font.family: root.fontName
          font.pixelSize: Math.round(root.tileHeight * 0.74)
          font.weight: root.solid ? Font.Bold : Font.DemiBold
        }
        // Darkens a flap as it turns away from the light.
        Rectangle {
          anchors.fill: parent
          radius: parent.radius
          color: "black"
          opacity: halfItem.shade * (root.solid ? 1 : 0.6)
        }
      }
    }
  }

  // ── one split-flap tile ────────────────────────────────────────────────
  component Flap: Item {
    id: flap
    property string value: " "
    property int delay: 0
    // What the halves show: the old character until the flip passes them.
    property string shownTop: value
    property string shownBottom: value
    property string oldValue: value
    property bool ready: false

    Component.onCompleted: ready = true

    onValueChanged: {
      if (!ready || Style.reduceMotion || !visible) {
        flip.stop()
        shownTop = shownBottom = oldValue = value
        return
      }
      // Interrupted mid-flip: carry on from the character that was landing,
      // not the one from two changes ago.
      var from = flip.running ? shownTop : oldValue
      flip.stop()
      shownBottom = from
      fallingTop.text = from
      risingBottom.text = value
      shownTop = value
      oldValue = value
      flip.start()
    }

    readonly property real half: height / 2

    // Still halves: the new top, and the old bottom until the flip lands.
    Half { upper: true; text: flap.shownTop; cover: flip.running ? fallScale.yScale : 0 }
    Half { upper: false; y: flap.half; text: flap.shownBottom; cover: flip.running ? riseScale.yScale : 0 }

    // The old top flap falls away…
    Half {
      id: fallingTop
      upper: true
      visible: flip.running && fallScale.yScale > 0.01
      shade: (1 - fallScale.yScale) * 0.5
      transform: Scale { id: fallScale; origin.y: flap.half; yScale: 1 }
    }
    // …and the new bottom flap swings down over the old one.
    Half {
      id: risingBottom
      upper: false
      y: flap.half
      visible: flip.running && riseScale.yScale > 0.01
      shade: (1 - riseScale.yScale) * 0.35
      transform: Scale { id: riseScale; origin.y: 0; yScale: 0 }
    }

    // The hinge line across the middle of the tile.
    Rectangle {
      width: parent.width
      height: 1
      y: Math.round(flap.half)
      color: root.hingeColor
    }

    SequentialAnimation {
      id: flip
      PropertyAction { target: fallScale; property: "yScale"; value: 1 }
      PropertyAction { target: riseScale; property: "yScale"; value: 0 }
      PauseAnimation { duration: flap.delay }
      NumberAnimation { target: fallScale; property: "yScale"; to: 0; duration: 120; easing.type: Easing.InQuad }
      NumberAnimation { target: riseScale; property: "yScale"; to: 1; duration: 140; easing.type: Easing.OutBounce }
      ScriptAction { script: { flap.shownBottom = flap.value } }
    }
  }
}
