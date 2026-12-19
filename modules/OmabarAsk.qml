// Omabar Agent (bar module id: omabar-ask): a sparkle in the center of the
// bar. Hover or click it and a glass box drops down with a text box that is
// ready at once for typing or your machine's dictation.
//
// The whole chat stays in the box: Enter asks Claude or Gemini through
// bin/omabar-ask, the answer streams in under your question, and follow-ups
// continue the same conversation. Nothing opens in a browser.
//
// Voice chat (the switch in the box, or right-click the sparkle) reads every
// answer aloud with a voice on this machine, and the microphone button takes
// your reply through Omarchy dictation and sends it when you stop talking.
// Switch it off and the box is a quiet text chat.
//
// First run: `omabar-ask setup` (the box offers it) picks up Claude Code's
// sign-in or takes a Gemini key, and installs a voice.
//
// Settings (inline on the shell.json entry):
//   agents - which agents to offer, in order (default ["gemini", "claude"])
//   agent  - agent to start on (default "gemini"); the chip you click last
//            and the voice switch are remembered in ~/.config/omabar/ask.json
//   voice  - voice chat on first run (default true)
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

  readonly property var agents: Model.shown(setting("agents", ["gemini", "claude"]))
  readonly property bool hoverOpens: setting("hover", true) !== false
  readonly property string fontName: bar && bar.fontFamily ? bar.fontFamily : Style.font.family
  readonly property string helper: String(Qt.resolvedUrl("../bin/omabar-ask")).replace(/^file:\/\//, "")
  readonly property string storeFile: (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/omabar/ask.json"

  // The agent you chose, and the one in use (the first offered when yours
  // isn't on the list).
  property string chosenId: String(setting("agent", Model.DEFAULT_AGENT))
  // True once you have clicked an agent's chip. Only then is the agent kept
  // in ask.json, so a default saved by an older version never sticks.
  property bool picked: false
  readonly property string agentId: Model.pick(chosenId, agents)
  property bool voice: setting("voice", true) !== false
  property var history: []

  // What `omabar-ask status` says is set up; null until it has answered.
  property var status: null
  // The conversation on screen, and what the agent is doing with it.
  property var messages: []
  property bool answering: false
  property bool speaking: false
  // True while Omarchy dictation is recording for the box.
  property bool listening: false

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
  }

  // Stays open while there is text in the box, an answer on its way or a
  // voice exchange going, so a stray pointer never cuts a chat short.
  readonly property bool busy: answering || speaking || listening || !!(panel.loadedContent && panel.loadedContent.hasText)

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

  // ── remembered choice, voice preference and recent prompts ──────────
  FileView {
    id: store
    path: root.storeFile
    printErrors: false
    onLoaded: {
      var data
      try { data = JSON.parse(text()) } catch (e) { return }
      if (!data || typeof data !== "object") return
      if (data.picked === true && data.agent) {
        root.chosenId = String(data.agent)
        root.picked = true
      }
      if (typeof data.voice === "boolean") root.voice = data.voice
      if (Array.isArray(data.history)) root.history = data.history.filter(function(q) { return typeof q === "string" })
    }
  }

  function save() {
    var data = { voice: root.voice, history: root.history }
    if (root.picked) { data.agent = root.chosenId; data.picked = true }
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

  // ── asking, and the answer streaming back ───────────────────────────
  Process {
    id: askProc
    stdout: SplitParser {
      onRead: function(line) {
        var next = Model.apply(root.messages, line)
        root.messages = next.messages
        if (next.speaking !== null) root.speaking = next.speaking
        if (next.done) root.answering = false
      }
    }
    onExited: {
      root.answering = false
      root.speaking = false
      root.messages = Model.settle(root.messages)
      root.refreshStatus()
    }
  }

  function send(text) {
    var command = Model.command(root.agentId, text, root.voice)
    if (!command || askProc.running) return
    root.stopListening()
    root.history = Model.remember(root.history, text, 20)
    save()
    root.messages = Model.begin(root.messages, text)
    root.answering = true
    root.speaking = false
    if (panel.loadedContent) panel.loadedContent.clear()
    askProc.command = [root.helper].concat(command)
    askProc.running = true
  }

  // Stops the answer and the voice; what was said so far stays.
  function stop() {
    if (askProc.running) askProc.signal(15)
  }

  function pickAgent(id) {
    if (id === root.agentId) return
    root.stop()
    root.chosenId = id
    root.picked = true
    save()
  }

  function newChat() {
    root.stop()
    root.messages = []
    Quickshell.execDetached([root.helper, "reset"])
  }

  function toggleVoice() {
    root.voice = !root.voice
    save()
    if (!root.voice) {
      // The answer keeps coming as text; only the reading stops.
      root.speaking = false
      root.stopListening()
      Quickshell.execDetached([root.helper, "hush"])
    }
  }

  // ── talking back, through Omarchy dictation ─────────────────────────
  readonly property bool canListen: !root.status || root.status.dictation !== false

  function startListening() {
    if (root.listening) return
    // You talk over a silent room, not over the answer.
    if (root.speaking) Quickshell.execDetached([root.helper, "hush"])
    root.speaking = false
    root.listening = true
    Quickshell.execDetached(["omarchy-dictation", "start"])
  }

  function stopListening() {
    if (!root.listening) return
    root.listening = false
    Quickshell.execDetached(["omarchy-dictation", "stop"])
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
    tooltipText: root.open ? "" : "Agent\n" + Model.agent(root.agentId).full + (root.voice ? " · Voice chat on" : " · Voice chat off") + "\nRight-click to switch voice chat"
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
        agents: root.agents
        agentId: root.agentId
        voice: root.voice
        history: root.history
        messages: root.messages
        answering: root.answering
        speaking: root.speaking
        listening: root.listening
        canListen: root.canListen
        agentReady: Model.ready(root.agentId, root.status)
        voiceReady: !root.status || !!root.status.voice

        onSend: function(text) { root.send(text) }
        onStop: root.stop()
        onPickAgent: function(id) { root.pickAgent(id) }
        onNewChat: root.newChat()
        onSetup: root.setup()
        onToggleVoice: root.toggleVoice()
        onListen: function(on) { if (on) root.startListening(); else root.stopListening() }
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
