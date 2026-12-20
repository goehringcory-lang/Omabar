// Omabar Agent (bar module id: omabar-ask): a sparkle in the center of the
// bar. Hover or click it and a glass box drops down where you talk or type
// with Gemini. Nothing opens in a browser.
//
// Voice chat (the switch in the box, or right-click the sparkle) is Gemini
// Live: press the microphone and just talk. Gemini hears you, answers out
// loud in a natural voice, and both sides show up in the box as text. It
// keeps listening for your next question until you press the mic again,
// close the box, or go quiet for a while. Typing during a voice chat gets a
// spoken answer too. With Voice chat off the box is a quiet typed chat.
//
// First run: `omabar-ask setup` (the box offers it) takes a free Gemini key.
//
// Settings (inline on the shell.json entry):
//   voice  - voice chat on first run (default true); the switch is then
//            remembered in ~/.config/omabar/ask.json
//   hover  - false opens the box on click only (default true)
import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import "OmabarAskModel.js" as Model

Item {
  id: root

  property var bar
  property string moduleName
  property var settings: ({})

  function setting(name, fallback) {
    var v = settings ? settings[name] : undefined
    return v === undefined || v === null ? fallback : v
  }

  readonly property bool hoverOpens: setting("hover", true) !== false
  readonly property string fontName: bar && bar.fontFamily ? bar.fontFamily : Style.font.family
  readonly property string helper: String(Qt.resolvedUrl("../bin/omabar-ask")).replace(/^file:\/\//, "")
  readonly property string storeFile: (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/omabar/ask.json"

  property bool voice: setting("voice", true) !== false
  property var history: []

  // What `omabar-ask status` says is set up; null until it has answered.
  property var status: null
  // The conversation on screen, and what Gemini is doing with it.
  property var messages: []
  property bool answering: false
  // The voice chat: running while Gemini Live is connected, and its state
  // ("connecting", "listening", "thinking", "speaking").
  readonly property bool live: liveProc.running
  property string liveState: ""
  property real micLevel: 0
  readonly property bool speaking: root.live && root.liveState === "speaking"

  // ── open / close ────────────────────────────────────────────────────
  property bool open: false
  // Set once the pointer reaches the box, so leaving the icon on the way
  // there doesn't close it.
  property bool reached: false

  function show() {
    if (root.open) return
    root.reached = false
    root.open = true
  }

  function close() {
    openTimer.stop()
    leaveTimer.stop()
    root.open = false
    // The microphone is never left on behind a closed box.
    root.endLive()
  }

  // Stays open while there is text in the box, an answer on its way or a
  // voice exchange going, so a stray pointer never cuts a chat short.
  readonly property bool busy: answering || live || !!(panel.loadedContent && panel.loadedContent.hasText)

  Timer {
    id: openTimer
    interval: 160
    onTriggered: if (iconHover.hovered) root.show()
  }

  Timer {
    id: leaveTimer
    interval: root.reached ? 450 : 1600
    onTriggered: {
      if (!root.open) return
      // Checked again later, so the box still closes once a chat goes quiet.
      if (root.busy) { leaveTimer.restart(); return }
      if (panel.loadedContent && panel.loadedContent.hovered) return
      root.close()
    }
  }

  // ── remembered voice preference and recent prompts ──────────────────
  FileView {
    id: store
    path: root.storeFile
    printErrors: false
    onLoaded: {
      var data
      try { data = JSON.parse(text()) } catch (e) { return }
      if (!data || typeof data !== "object") return
      if (typeof data.voice === "boolean") root.voice = data.voice
      if (Array.isArray(data.history)) root.history = data.history.filter(function(q) { return typeof q === "string" })
    }
  }

  function save() {
    var data = { voice: root.voice, history: root.history }
    var json = JSON.stringify(data)
    // Made private (the prompts are yours), and moved into place whole.
    Quickshell.execDetached(["sh", "-c", 'umask 077; mkdir -p "$(dirname "$1")" && printf "%s" "$2" > "$1.tmp" && mv -f "$1.tmp" "$1"', "sh", root.storeFile, json])
  }

  // ── what is set up ──────────────────────────────────────────────────
  Process {
    id: statusProc
    command: [root.helper, "status"]
    stdout: StdioCollector {
      onStreamFinished: {
        try { root.status = JSON.parse(text) } catch (e) {}
      }
    }
  }

  function refreshStatus() {
    if (!statusProc.running) statusProc.running = true
  }

  function setup() {
    close()
    var command = "omarchy-launch-floating-terminal-with-presentation " + Util.shellQuote(Util.shellQuote(root.helper) + " setup")
    if (root.bar && root.bar.run) root.bar.run(command)
    else Quickshell.execDetached(["sh", "-c", command])
  }

  // ── typed questions with voice chat off ────────────────────────────
  Process {
    id: askProc
    stdout: SplitParser {
      onRead: function(line) {
        var next = Model.apply(root.messages, line)
        root.messages = next.messages
        if (next.done) root.answering = false
      }
    }
    onExited: {
      root.answering = false
      root.messages = Model.settle(root.messages)
      root.refreshStatus()
    }
  }

  // ── voice chat: Gemini Live ─────────────────────────────────────────
  Process {
    id: liveProc
    stdinEnabled: true
    stdout: SplitParser {
      onRead: function(line) {
        var next = Model.apply(root.messages, line)
        root.messages = next.messages
        if (next.state !== null) root.liveState = next.state === "ended" ? "" : next.state
        if (next.level !== null) root.micLevel = next.level
      }
    }
    onExited: {
      root.liveState = ""
      root.micLevel = 0
      root.messages = Model.settle(root.messages)
      root.refreshStatus()
    }
  }

  function startLive(firstText) {
    if (liveProc.running) return
    if (askProc.running) askProc.signal(15)
    root.liveState = "connecting"
    liveProc.command = [root.helper].concat(Model.liveCommand(firstText || ""))
    liveProc.running = true
  }

  function endLive() {
    if (liveProc.running) liveProc.write(Model.liveLine({ end: true }))
  }

  function send(text) {
    var question = Model.clean(text)
    if (!question || askProc.running) return
    root.history = Model.remember(root.history, question, 20)
    save()
    if (panel.loadedContent) panel.loadedContent.clear()
    if (root.voice) {
      // With voice chat on, a typed message is answered out loud as well.
      root.messages = Model.say(root.messages, question)
      if (liveProc.running) liveProc.write(Model.liveLine({ text: question }))
      else root.startLive(question)
      return
    }
    var command = Model.command(question)
    root.messages = Model.begin(root.messages, question)
    root.answering = true
    askProc.command = [root.helper].concat(command)
    askProc.running = true
  }

  // Stops the answer; what was said so far stays. In a voice chat Gemini
  // goes quiet and listens again.
  function stop() {
    if (liveProc.running) liveProc.write(Model.liveLine({ hush: true }))
    if (askProc.running) askProc.signal(15)
  }

  function newChat() {
    root.endLive()
    if (askProc.running) askProc.signal(15)
    root.messages = []
    Quickshell.execDetached([root.helper, "reset"])
  }

  function toggleVoice() {
    root.voice = !root.voice
    save()
    if (!root.voice) root.endLive()
  }

  function toggleLive() {
    if (liveProc.running) root.endLive()
    else {
      if (!root.voice) { root.voice = true; save() }
      root.startLive("")
    }
  }

  // ── on the bar ──────────────────────────────────────────────────────
  implicitWidth: icon.implicitWidth
  implicitHeight: icon.implicitHeight

  HoverHandler {
    id: iconHover
    enabled: root.hoverOpens
    onHoveredChanged: {
      if (hovered) openTimer.restart()
      else openTimer.stop()
    }
  }

  BarIconButton {
    id: icon
    anchors.fill: parent
    bar: root.bar
    text: "\u{F0674}"
    active: root.open
    activeColor: Commons.Color.accent
    tooltipText: root.open ? "" : "Gemini" + (root.voice ? " · Voice chat on" : " · Voice chat off") + "\nRight-click to switch voice chat"
    onPressed: function(button) {
      if (button === Qt.RightButton) {
        root.toggleVoice()
        return
      }
      if (root.open) root.close()
      else root.show()
    }
  }

  // ── the box ─────────────────────────────────────────────────────────
  // A KeyboardPanel, not a PopupCard: it takes keyboard focus the moment it
  // opens, so you can dictate or type straight away.
  KeyboardPanel {
    id: panel
    anchorItem: icon
    bar: root.bar
    owner: root
    open: root.open
    contentWidth: panel.fittedContentWidth(Style.space(440))
    contentHeight: panel.fittedContentHeight(panel.loadedContentHeight)
    focusTarget: panel.loadedContent

    content: Component {
      OmabarAskCard {
        id: card
        property alias hovered: cardHover.hovered
        ink: Commons.Color.popups.text
        fontName: root.fontName
        voice: root.voice
        history: root.history
        messages: root.messages
        answering: root.answering
        speaking: root.speaking
        live: root.live
        liveState: root.liveState
        micLevel: root.micLevel
        bargeIn: !!(root.status && root.status.barge_in)
        agentReady: Model.ready(root.status)
        voiceReady: !root.status || !!root.status.voice

        onSend: function(text) { root.send(text) }
        onStop: root.stop()
        onNewChat: root.newChat()
        onSetup: root.setup()
        onToggleVoice: root.toggleVoice()
        onListen: root.toggleLive()
        onCloseRequested: root.close()
        onActiveFocusChanged: if (activeFocus) card.focusField()

        HoverHandler {
          id: cardHover
          onHoveredChanged: {
            if (hovered) { root.reached = true; leaveTimer.stop() }
            else if (root.open) leaveTimer.restart()
          }
        }
      }
    }
  }

  onOpenChanged: {
    if (open) {
      leaveTimer.restart()
      refreshStatus()
      if (panel.loadedContent) Qt.callLater(function() { if (root.open && panel.loadedContent) panel.loadedContent.focusField() })
    }
  }
}
