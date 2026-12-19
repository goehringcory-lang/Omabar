// The Agent box's drop-down: Gemini Agent (default) and Claude Duet switcher,
// a button to open/focus the floating agent window, an auto-focused text box
// ready for typing or native dictation, a voice response toggle, and a send
// button. Enter sends, Shift+Enter starts a new line, Ctrl+Tab switches agent,
// Up/Down recalls recent prompts, Escape closes.
import QtQuick
import QtQuick.Controls
import qs.Commons
import qs.Commons as Commons
import "OmabarAskModel.js" as Model

FocusScope {
  id: card

  property color ink: Commons.Color.popups.text
  property color accent: Commons.Color.accent
  property string fontName: "monospace"
  property var agents: Model.AGENTS
  property string agentId: Model.DEFAULT_AGENT
  property bool voice: true
  property var history: []

  readonly property var current: Model.agent(card.agentId)
  readonly property bool hasText: Model.clean(field.text) !== ""
  readonly property bool canSend: card.hasText
  readonly property bool typing: field.activeFocus
  property alias text: field.text
  // Ink that reads on the accent color, as on the Omarchy button's tile.
  readonly property bool lightAccent: (0.2126 * accent.r + 0.7152 * accent.g + 0.0722 * accent.b) > 0.5
  readonly property color onAccent: lightAccent ? Qt.rgba(0.06, 0.06, 0.08, 0.92) : Qt.rgba(1, 1, 1, 0.95)

  signal send(string agentId, string text)
  signal pickAgent(string agentId)
  signal openAgentWindow(string agentId)
  signal toggleVoice()
  signal closeRequested()

  property int recall: -1

  function focusField() {
    field.forceActiveFocus()
    field.cursorPosition = field.length
  }

  function clear() {
    field.text = ""
    card.recall = -1
  }

  function submit() {
    if (!card.canSend) return
    card.send(card.agentId, field.text)
  }

  function cycleAgent() {
    if (!card.agents || card.agents.length < 2) return
    var idx = 0
    for (var i = 0; i < card.agents.length; i++) {
      if (card.agents[i].id === card.agentId) { idx = i; break }
    }
    var next = card.agents[(idx + 1) % card.agents.length]
    card.pickAgent(next.id)
    card.focusField()
  }

  // Built on the first open, after the panel has asked for focus.
  Component.onCompleted: Qt.callLater(card.focusField)

  implicitWidth: Style.space(440)
  implicitHeight: body.implicitHeight

  Column {
    id: body
    width: card.width
    spacing: Style.space(10)

    // ── agent chips & open window ────────────────────────────────────
    Item {
      width: parent.width
      height: Style.space(26)

      Row {
        id: chips
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(6)
        Repeater {
          model: card.agents
          delegate: Rectangle {
            id: chip
            required property var modelData
            readonly property bool chosen: modelData.id === card.agentId
            height: Style.space(26)
            width: chipText.implicitWidth + Style.space(20)
            radius: height / 2
            color: chosen ? card.accent
              : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, chipTap.pressed ? 0.20 : chipHover.hovered ? 0.14 : 0.07)
            scale: chipTap.pressed ? 0.95 : 1
            Behavior on color { ColorAnimation { duration: Style.duration(140) } }
            Behavior on scale { NumberAnimation { duration: Style.duration(140); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
            Text {
              id: chipText
              anchors.centerIn: parent
              text: chip.modelData.name
              color: chip.chosen ? card.onAccent : card.ink
              font.family: card.fontName
              font.pixelSize: Style.font.bodySmall
              font.weight: chip.chosen ? Font.DemiBold : Font.Normal
            }
            HoverHandler { id: chipHover; cursorShape: Qt.PointingHandCursor }
            TapHandler {
              id: chipTap
              onTapped: { card.pickAgent(chip.modelData.id); card.focusField() }
            }
          }
        }
      }

      Rectangle {
        id: openBtn
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        height: Style.space(26)
        width: openLabel.implicitWidth + Style.space(18)
        radius: height / 2
        color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, openTap.pressed ? 0.20 : openHover.hovered ? 0.14 : 0.07)
        scale: openTap.pressed ? 0.95 : 1
        Behavior on color { ColorAnimation { duration: Style.duration(140) } }
        Behavior on scale { NumberAnimation { duration: Style.duration(140); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
        Text {
          id: openLabel
          anchors.centerIn: parent
          text: "\u{F03CC}  Open"
          color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, openHover.hovered ? 0.95 : 0.72)
          font.family: card.fontName
          font.pixelSize: Style.font.bodySmall
        }
        HoverHandler { id: openHover; cursorShape: Qt.PointingHandCursor }
        TapHandler {
          id: openTap
          onTapped: card.openAgentWindow(card.agentId)
        }
      }
    }

    // ── auto-focused prompt box (ready for typing or native dictation) ─
    Rectangle {
      id: box
      width: parent.width
      height: Math.min(Math.max(field.implicitHeight, Style.space(44)), Style.space(150))
      radius: Style.cornerRadius
      color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, field.activeFocus ? 0.10 : 0.06)
      border.width: Math.max(1, Style.space(1))
      border.color: field.activeFocus ? Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.75)
        : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.12)
      Behavior on color { ColorAnimation { duration: Style.duration(140) } }
      Behavior on border.color { ColorAnimation { duration: Style.duration(140) } }

      Flickable {
        id: scroller
        anchors.fill: parent
        contentWidth: width
        contentHeight: field.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        interactive: contentHeight > height
        onContentHeightChanged: if (contentHeight > height) contentY = contentHeight - height

        TextArea.flickable: TextArea {
          id: field
          focus: true
          wrapMode: TextEdit.Wrap
          color: card.ink
          selectionColor: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.35)
          selectedTextColor: card.ink
          placeholderText: "Dictate or ask " + card.current.full + "…"
          placeholderTextColor: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.45)
          font.family: card.fontName
          font.pixelSize: Style.font.body
          leftPadding: Style.space(12)
          rightPadding: Style.space(12)
          topPadding: Style.space(12)
          bottomPadding: Style.space(12)
          background: null

          Keys.onPressed: function(event) {
            if (event.key === Qt.Key_Escape) {
              card.closeRequested()
              event.accepted = true
            } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
              card.submit()
              event.accepted = true
            } else if ((event.key === Qt.Key_Tab || event.key === Qt.Key_Backtab) && (event.modifiers & Qt.ControlModifier)) {
              card.cycleAgent()
              event.accepted = true
            } else if (event.key === Qt.Key_Up && (field.text === "" || card.recall >= 0) && card.history.length > 0) {
              card.recall = Math.min(card.recall + 1, card.history.length - 1)
              field.text = card.history[card.recall]
              field.cursorPosition = field.length
              event.accepted = true
            } else if (event.key === Qt.Key_Down && card.recall >= 0) {
              card.recall -= 1
              field.text = card.recall >= 0 ? card.history[card.recall] : ""
              field.cursorPosition = field.length
              event.accepted = true
            }
          }
        }
      }
    }

    // ── voice toggle, hint, send ─────────────────────────────────────
    Item {
      width: parent.width
      height: Style.space(32)

      RoundButton {
        id: voiceBtn
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        glyph: card.voice ? "\u{F057E}" : "\u{F0581}"
        lit: card.voice
        onPicked: { card.toggleVoice(); card.focusField() }
      }

      Text {
        anchors.left: voiceBtn.right
        anchors.leftMargin: Style.space(10)
        anchors.right: sendBtn.left
        anchors.rightMargin: Style.space(10)
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight
        color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.5)
        font.family: card.fontName
        font.pixelSize: Style.font.bodySmall
        text: (card.voice ? "Voice on" : "Silent") + " · Enter to send"
      }

      RoundButton {
        id: sendBtn
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        glyph: "\u{F048A}"
        lit: card.canSend
        enabled: card.canSend
        opacity: card.canSend ? 1 : 0.45
        onPicked: card.submit()
      }
    }
  }

  component RoundButton: Rectangle {
    id: button
    property string glyph: ""
    property bool lit: false
    signal picked()
    width: Style.space(32)
    height: width
    radius: width / 2
    color: lit ? card.accent
      : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, tap.pressed ? 0.20 : hover.hovered ? 0.14 : 0.07)
    scale: tap.pressed ? 0.92 : 1
    Behavior on color { ColorAnimation { duration: Style.duration(140) } }
    Behavior on scale { NumberAnimation { duration: Style.duration(140); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
    Behavior on opacity { NumberAnimation { duration: Style.duration(140) } }
    Text {
      anchors.centerIn: parent
      text: button.glyph
      color: button.lit ? card.onAccent : card.ink
      font.family: card.fontName
      font.pixelSize: Style.font.body
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { id: tap; onTapped: button.picked() }
  }
}
