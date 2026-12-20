// The Agent box's drop-down, a whole chat with Gemini in one glass card: a
// voice chat switch and a new-chat button; the conversation, with both sides
// of a voice chat written out as you talk; then a text box, a microphone
// button that starts or ends a voice chat (Gemini Live), and send (or stop
// while Gemini is answering). Enter sends, Shift+Enter starts a new line,
// Ctrl+N starts a new chat, Up/Down recalls recent prompts, Escape cuts an
// answer short, then ends the voice chat, then closes the box.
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
  property bool voice: true
  property var history: []
  property var messages: []
  property bool answering: false
  property bool speaking: false
  property bool live: false
  property string liveState: ""
  property real micLevel: 0
  property bool bargeIn: false
  property bool agentReady: true
  property bool voiceReady: true

  readonly property bool hasText: Model.clean(field.text) !== ""
  readonly property bool active: card.answering || card.speaking || (card.live && card.liveState === "thinking")
  readonly property bool canSend: card.hasText && !card.answering && card.agentReady
  property alias text: field.text
  // Ink that reads on the accent color, as on the Omarchy button's tile.
  readonly property bool lightAccent: (0.2126 * accent.r + 0.7152 * accent.g + 0.0722 * accent.b) > 0.5
  readonly property color onAccent: lightAccent ? Qt.rgba(0.06, 0.06, 0.08, 0.92) : Qt.rgba(1, 1, 1, 0.95)

  signal send(string text)
  signal stop()
  signal newChat()
  signal setup()
  signal toggleVoice()
  signal listen()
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
    card.send(field.text)
  }

  readonly property string hint: Model.hint(card.live ? card.liveState : "", {
    answering: card.answering, ready: card.agentReady, voice: card.voice, voiceReady: card.voiceReady, bargeIn: card.bargeIn
  })

  // Built on the first open, after the panel has asked for focus.
  Component.onCompleted: Qt.callLater(card.focusField)

  implicitWidth: Style.space(440)
  implicitHeight: body.implicitHeight

  Column {
    id: body
    width: card.width
    spacing: Style.space(10)

    // ── Gemini, voice chat switch, new chat ──────────────────────────
    Item {
      width: parent.width
      height: Style.space(26)

      Row {
        id: who
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(8)
        Text {
          anchors.verticalCenter: parent.verticalCenter
          text: "\u{F0674}  Gemini"
          color: card.ink
          font.family: card.fontName
          font.pixelSize: Style.font.bodySmall
          font.weight: Font.DemiBold
        }
        // A small "Live" tag with a breathing dot while a voice chat is on.
        Rectangle {
          anchors.verticalCenter: parent.verticalCenter
          visible: card.live
          height: Style.space(18)
          width: liveText.implicitWidth + Style.space(22)
          radius: height / 2
          color: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.22)
          Rectangle {
            id: liveDot
            anchors.left: parent.left
            anchors.leftMargin: Style.space(7)
            anchors.verticalCenter: parent.verticalCenter
            width: Style.space(6)
            height: width
            radius: width / 2
            color: card.accent
            SequentialAnimation on opacity {
              running: card.live
              loops: Animation.Infinite
              NumberAnimation { to: 0.35; duration: 700; easing.type: Easing.InOutSine }
              NumberAnimation { to: 1; duration: 700; easing.type: Easing.InOutSine }
            }
          }
          Text {
            id: liveText
            anchors.left: liveDot.right
            anchors.leftMargin: Style.space(5)
            anchors.verticalCenter: parent.verticalCenter
            text: "Live"
            color: card.ink
            font.family: card.fontName
            font.pixelSize: Style.font.bodySmall
          }
        }
      }

      Row {
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: Style.space(6)

        Pill {
          visible: card.messages.length > 0
          label: "\u{F0415}  New"
          onPicked: { card.newChat(); card.focusField() }
        }

        // Voice chat on/off: on, the mic starts a spoken conversation with
        // Gemini Live and typed messages are answered aloud; off, a quiet
        // text chat.
        Rectangle {
          id: voiceSwitch
          height: Style.space(26)
          width: voiceLabel.implicitWidth + track.width + Style.space(26)
          radius: height / 2
          color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, voiceTap.pressed ? 0.20 : voiceHover.hovered ? 0.14 : 0.07)
          Behavior on color { ColorAnimation { duration: Style.duration(140) } }
          Text {
            id: voiceLabel
            anchors.left: parent.left
            anchors.leftMargin: Style.space(10)
            anchors.verticalCenter: parent.verticalCenter
            text: (card.voice ? "\u{F057E}" : "\u{F0581}") + "  Voice chat"
            color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, card.voice ? 0.95 : 0.6)
            font.family: card.fontName
            font.pixelSize: Style.font.bodySmall
          }
          Rectangle {
            id: track
            anchors.right: parent.right
            anchors.rightMargin: Style.space(6)
            anchors.verticalCenter: parent.verticalCenter
            width: Style.space(28)
            height: Style.space(16)
            radius: height / 2
            color: card.voice ? card.accent : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.22)
            Behavior on color { ColorAnimation { duration: Style.duration(160) } }
            Rectangle {
              width: parent.height - Style.space(4)
              height: width
              radius: width / 2
              y: Style.space(2)
              x: card.voice ? parent.width - width - Style.space(2) : Style.space(2)
              color: card.voice ? card.onAccent : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.85)
              Behavior on x { NumberAnimation { duration: Style.duration(160); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
            }
          }
          HoverHandler { id: voiceHover; cursorShape: Qt.PointingHandCursor }
          TapHandler { id: voiceTap; onTapped: { card.toggleVoice(); card.focusField() } }
        }
      }
    }

    // ── the conversation ─────────────────────────────────────────────
    Flickable {
      id: talk
      width: parent.width
      height: Math.min(thread.implicitHeight, Style.space(340))
      visible: card.messages.length > 0
      contentWidth: width
      contentHeight: thread.implicitHeight
      clip: true
      boundsBehavior: Flickable.StopAtBounds
      // Follows the answer as it grows, unless you have scrolled back up.
      property bool follow: true
      onMovementEnded: follow = atYEnd
      onContentHeightChanged: if (follow) contentY = Math.max(0, contentHeight - height)
      onHeightChanged: if (follow) contentY = Math.max(0, contentHeight - height)

      Column {
        id: thread
        width: talk.width
        spacing: Style.space(8)

        Repeater {
          model: card.messages
          delegate: Item {
            id: turn
            required property var modelData
            required property int index
            readonly property bool mine: modelData.role === "user"
            readonly property bool failed: modelData.role === "error"
            readonly property bool waiting: !mine && !failed && modelData.text === ""
            width: thread.width
            height: bubble.height

            Rectangle {
              id: bubble
              anchors.right: turn.mine ? parent.right : undefined
              anchors.left: turn.mine ? undefined : parent.left
              width: turn.mine ? Math.min(words.implicitWidth + Style.space(24), turn.width * 0.86) : turn.width
              height: content.implicitHeight + (turn.mine || turn.failed ? Style.space(16) : Style.space(4))
              radius: Style.cornerRadius
              color: turn.mine ? Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.22)
                : turn.failed ? Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.07)
                : "transparent"

              Column {
                id: content
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: turn.mine || turn.failed ? Style.space(12) : Style.space(2)
                anchors.rightMargin: turn.mine || turn.failed ? Style.space(12) : Style.space(2)
                spacing: Style.space(8)

                TextEdit {
                  id: words
                  width: parent.width
                  readOnly: true
                  selectByMouse: true
                  activeFocusOnPress: false
                  wrapMode: TextEdit.Wrap
                  textFormat: turn.mine || turn.failed ? TextEdit.PlainText : TextEdit.MarkdownText
                  text: turn.waiting ? "…" : turn.modelData.text
                  color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, turn.failed ? 0.75 : turn.waiting ? 0.5 : 0.95)
                  selectionColor: Qt.rgba(card.accent.r, card.accent.g, card.accent.b, 0.35)
                  selectedTextColor: card.ink
                  font.family: card.fontName
                  font.pixelSize: Style.font.body
                  onLinkActivated: function(link) { Qt.openUrlExternally(link) }
                }

                Pill {
                  visible: turn.failed && turn.modelData.setup === true
                  label: "\u{F0493}  Set up"
                  lit: true
                  onPicked: card.setup()
                }
              }
            }
          }
        }
      }
    }

    // ── first run: nothing is set up to answer yet ───────────────────
    Rectangle {
      width: parent.width
      height: setupRow.implicitHeight + Style.space(16)
      visible: !card.agentReady && card.messages.length === 0
      radius: Style.cornerRadius
      color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.07)
      Row {
        id: setupRow
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: Style.space(12)
        anchors.rightMargin: Style.space(8)
        spacing: Style.space(10)
        Text {
          width: parent.width - setupPill.width - parent.spacing
          anchors.verticalCenter: parent.verticalCenter
          wrapMode: Text.Wrap
          text: "Gemini needs a free API key before it can answer here."
          color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, 0.8)
          font.family: card.fontName
          font.pixelSize: Style.font.bodySmall
        }
        Pill {
          id: setupPill
          anchors.verticalCenter: parent.verticalCenter
          label: "\u{F0493}  Set up"
          lit: true
          onPicked: card.setup()
        }
      }
    }

    // ── auto-focused prompt box (ready for typing at once) ─────────────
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
          placeholderText: card.live ? "Just talk, or type to Gemini…" : card.messages.length > 0 ? "Reply to Gemini…" : "Ask Gemini anything…"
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
              if (card.active) card.stop()
              else if (card.live) card.listen()
              else card.closeRequested()
              event.accepted = true
            } else if (event.key === Qt.Key_N && (event.modifiers & Qt.ControlModifier)) {
              card.newChat()
              event.accepted = true
            } else if ((event.key === Qt.Key_Return || event.key === Qt.Key_Enter) && !(event.modifiers & Qt.ShiftModifier)) {
              card.submit()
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

    // ── microphone, what is going on, send or stop ───────────────────
    Item {
      width: parent.width
      height: Style.space(32)

      RoundButton {
        id: micBtn
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        visible: card.voiceReady && card.agentReady
        glyph: card.live ? "\u{F036C}" : "\u{F036D}"
        lit: card.live
        // Swells a little with your voice while Gemini is listening.
        pulse: card.live && card.liveState === "listening" ? card.micLevel : 0
        onPicked: { card.listen(); card.focusField() }
      }

      Text {
        anchors.left: micBtn.visible ? micBtn.right : parent.left
        anchors.leftMargin: micBtn.visible ? Style.space(10) : 0
        anchors.right: sendBtn.left
        anchors.rightMargin: Style.space(10)
        anchors.verticalCenter: parent.verticalCenter
        elide: Text.ElideRight
        color: Qt.rgba(card.ink.r, card.ink.g, card.ink.b, card.live ? 0.9 : 0.5)
        font.family: card.fontName
        font.pixelSize: Style.font.bodySmall
        text: card.hint
      }

      RoundButton {
        id: sendBtn
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        // A stop square while Gemini is answering or talking.
        glyph: card.active ? "\u{F04DB}" : "\u{F048A}"
        lit: card.active || card.canSend
        enabled: card.active || card.canSend
        opacity: enabled ? 1 : 0.45
        onPicked: { if (card.active) card.stop(); else card.submit(); card.focusField() }
      }
    }
  }

  component Pill: Rectangle {
    id: pill
    property string label: ""
    property bool lit: false
    signal picked()
    height: Style.space(26)
    width: pillText.implicitWidth + Style.space(20)
    radius: height / 2
    color: lit ? card.accent
      : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, pillTap.pressed ? 0.20 : pillHover.hovered ? 0.14 : 0.07)
    scale: pillTap.pressed ? 0.95 : 1
    Behavior on color { ColorAnimation { duration: Style.duration(140) } }
    Behavior on scale { NumberAnimation { duration: Style.duration(140); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
    Text {
      id: pillText
      anchors.centerIn: parent
      text: pill.label
      color: pill.lit ? card.onAccent : card.ink
      font.family: card.fontName
      font.pixelSize: Style.font.bodySmall
      font.weight: pill.lit ? Font.DemiBold : Font.Normal
    }
    HoverHandler { id: pillHover; cursorShape: Qt.PointingHandCursor }
    TapHandler { id: pillTap; onTapped: pill.picked() }
  }

  component RoundButton: Rectangle {
    id: button
    property string glyph: ""
    property bool lit: false
    property real pulse: 0
    signal picked()
    width: Style.space(32)
    height: width
    radius: width / 2
    color: lit ? card.accent
      : Qt.rgba(card.ink.r, card.ink.g, card.ink.b, tap.pressed ? 0.20 : hover.hovered ? 0.14 : 0.07)
    scale: tap.pressed ? 0.92 : 1 + 0.18 * pulse
    Behavior on color { ColorAnimation { duration: Style.duration(140) } }
    Behavior on scale { NumberAnimation { duration: Style.duration(120); easing.type: Easing.Bezier; easing.bezierCurve: Style.easeOut } }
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
