// Omabar Agent (bar module id: omabar-ask): a sparkle in the center of the
// bar. Hover or click it and a glass box drops down with an auto-focused text
// input ready immediately for typing or your machine's native dictation.
//
// Enter sends your prompt to Gemini Agent (default, https://gemini.google.com/agent)
// or Claude Duet (https://claude.ai/duet), opened as a compact floating webapp
// window anchored right under the bar using your existing browser sign-in. The
// live agent webpage displays the response and plays its native voice output;
// the speaker button toggles voice mode on or off. Right-click the sparkle (or
// click Open in the box) to show or focus the floating agent window directly.
//
// Settings (inline on the shell.json entry):
//   agents       - which agents to offer, in order (default ["gemini", "duet"])
//   agent        - default agent on first run (default "gemini"); your last
//                  choice and voice setting are remembered in
//                  ~/.config/omabar/ask.json
//   links        - custom https URLs per agent, e.g.
//                  {"gemini": "https://gemini.google.com/agent"}
//   voice        - initial voice mode on first run (default true)
//   windowWidth  - floating agent window width in logical px (default 460)
//   windowHeight - floating agent window height in logical px (default 640)
//   typeDelay    - ms a newly opened agent page gets to load before pasting
//                  the prompt (default 2500); raise if a slow page misses it
//   hover        - false opens the box on click only (default true)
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

  readonly property var agents: Model.shown(setting("agents", setting("providers", ["gemini", "duet"])))
  readonly property bool hoverOpens: setting("hover", true) !== false
  readonly property string fontName: bar && bar.fontFamily ? bar.fontFamily : Style.font.family
  readonly property string barPosition: bar && bar.position ? String(bar.position) : "top"
  readonly property string helper: String(Qt.resolvedUrl("../bin/omabar-ask")).replace(/^file:\/\//, "")
  // How long a newly opened agent page gets to load before the prompt is pasted, in ms.
  readonly property int typeDelay: Math.max(500, Number(setting("typeDelay", 2500)) || 2500)
  // Floating webapp window dimensions in logical pixels.
  readonly property int windowWidth: Math.max(340, Number(setting("windowWidth", 460)) || 460)
  readonly property int windowHeight: Math.max(360, Number(setting("windowHeight", 640)) || 640)
  readonly property string storeFile: (Quickshell.env("XDG_CONFIG_HOME") || Quickshell.env("HOME") + "/.config") + "/omabar/ask.json"

  property string agentId: {
    var first = String(setting("agent", setting("provider", Model.DEFAULT_AGENT))).toLowerCase()
    for (var i = 0; i < agents.length; i++) if (agents[i].id === first) return first
    return agents.length ? agents[0].id : Model.DEFAULT_AGENT
  }
  property bool voice: setting("voice", true) !== false
  property var history: []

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

  // Stays open while there is text in the box so a stray pointer never
  // discards what you typed or dictated.
  readonly property bool busy: !!(panel.loadedContent && panel.loadedContent.hasText)

  Timer {
    id: openTimer
    interval: 160
    onTriggered: if (iconHover.hovered) root.show()
  }

  Timer {
    id: leaveTimer
    interval: root.reached ? 450 : 1600
    onTriggered: {
      if (!root.open || root.busy) return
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
      var id = String(data.agent || data.provider || "").toLowerCase()
      for (var i = 0; i < root.agents.length; i++) if (root.agents[i].id === id) root.agentId = id
      if (typeof data.voice === "boolean") root.voice = data.voice
      if (Array.isArray(data.history)) root.history = data.history.filter(function(q) { return typeof q === "string" })
    }
  }

  function save() {
    var json = JSON.stringify({ agent: root.agentId, voice: root.voice, history: root.history })
    // Made private (the prompts are yours), and moved into place whole.
    Quickshell.execDetached(["sh", "-c", 'umask 077; mkdir -p "$(dirname "$1")" && printf "%s" "$2" > "$1.tmp" && mv -f "$1.tmp" "$1"', "sh", root.storeFile, json])
  }

  // ── sending and opening the floating agent window ───────────────────
  function send(id, text) {
    var plan = Model.plan(id, text, root.setting("links", null), root.voice)
    if (!plan) return
    root.agentId = plan.id
    root.history = Model.remember(root.history, plan.question, 20)
    save()
    if (panel.loadedContent) panel.loadedContent.clear()
    close()
    Quickshell.execDetached([
      root.helper,
      "send",
      plan.url,
      plan.classMatch,
      plan.title,
      plan.name,
      plan.question,
      String(root.typeDelay),
      String(root.windowWidth),
      String(root.windowHeight),
      plan.voice ? "on" : "off",
      root.barPosition
    ])
  }

  function openWindow(id) {
    var plan = Model.openPlan(id || root.agentId, root.setting("links", null), root.voice)
    root.agentId = plan.id
    save()
    close()
    Quickshell.execDetached([
      root.helper,
      "open",
      plan.url,
      plan.classMatch,
      plan.title,
      plan.name,
      String(root.windowWidth),
      String(root.windowHeight),
      plan.voice ? "on" : "off",
      root.barPosition
    ])
  }

  function toggleVoice() {
    root.voice = !root.voice
    save()
    var current = Model.agent(root.agentId)
    Quickshell.execDetached([root.helper, "audio", current.title, root.voice ? "on" : "off"])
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
    tooltipText: root.open ? "" : "Agent\n" + Model.agent(root.agentId).full + (root.voice ? " · Voice on" : " · Silent") + "\nRight-click to open window"
    onPressed: function(button) {
      if (button === Qt.RightButton) {
        root.openWindow(root.agentId)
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

        onSend: function(id, text) { root.send(id, text) }
        onPickAgent: function(id) { root.agentId = id; root.save() }
        onOpenAgentWindow: function(id) { root.openWindow(id) }
        onToggleVoice: root.toggleVoice()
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
      if (panel.loadedContent) Qt.callLater(function() { if (root.open && panel.loadedContent) panel.loadedContent.focusField() })
    }
  }
}
