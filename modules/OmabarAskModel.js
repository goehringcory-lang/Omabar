// What the Agent box does with a prompt: which agent page it opens in a
// compact floating webapp window and how that window is matched. Kept apart
// from the QML so tests/test_ask_model.py can run it under node.

// Supported agents, in default order. Gemini Agent is the default.
//   id    - setting key ("gemini", "duet")
//   name  - short label on the chip
//   full  - product name, for placeholders and notices
//   home  - agent webpage opened as a floating webapp window
//   title - word in the window's title once the site is open, used as a
//           fallback match and to identify its audio stream
var AGENTS = [
  { id: "gemini", name: "Gemini", full: "Gemini Agent", home: "https://gemini.google.com/agent", title: "Gemini" },
  { id: "duet",   name: "Duet",   full: "Claude Duet",  home: "https://claude.ai/duet",          title: "Claude" }
]

var DEFAULT_AGENT = "gemini"

function agent(id) {
  var wanted = String(id === undefined || id === null ? "" : id).toLowerCase()
  for (var i = 0; i < AGENTS.length; i++) if (AGENTS[i].id === wanted) return AGENTS[i]
  return AGENTS[0]
}

function agentIds() {
  var out = []
  for (var i = 0; i < AGENTS.length; i++) out.push(AGENTS[i].id)
  return out
}

// The order the chips show in: the ones named in `only` (a list of ids, from
// the bar setting), else all of them.
function shown(only) {
  if (!Array.isArray(only) || only.length === 0) return AGENTS.slice()
  var out = []
  for (var i = 0; i < only.length; i++) {
    var id = String(only[i]).toLowerCase()
    for (var j = 0; j < AGENTS.length; j++) {
      if (AGENTS[j].id === id && out.indexOf(AGENTS[j]) === -1) out.push(AGENTS[j])
    }
  }
  return out.length ? out : AGENTS.slice()
}

function clean(text) {
  return String(text === undefined || text === null ? "" : text).replace(/\r\n?/g, "\n").trim()
}

// Substring of the WM_CLASS Chromium-family browsers assign to --app=<url>
// windows (e.g. "chrome-gemini.google.com__agent-Default"), so bin/omabar-ask
// can reuse and float only the agent's own webapp window without touching a
// regular browser window.
function classMatch(url) {
  var match = /^https:\/\/([^\/?#]+)([^?#]*)/i.exec(String(url || "").trim())
  if (!match) return ""
  var host = match[1].toLowerCase().replace(/:\d+$/, "")
  var path = (match[2] || "").replace(/^\/+|\/+$/g, "")
  if (!path) return host + "__"
  return host + "__" + path.replace(/[^a-zA-Z0-9]+/g, "_").toLowerCase()
}

function resolveUrl(entry, links) {
  if (links && typeof links === "object" && typeof links[entry.id] === "string" && /^https:\/\//.test(links[entry.id])) {
    return links[entry.id]
  }
  return entry.home
}

// Plan for sending a prompt to the floating agent webapp window.
// Returns null when the prompt is empty.
function plan(id, text, links, voice) {
  var question = clean(text)
  if (!question) return null
  var target = openPlan(id, links, voice)
  target.question = question
  return target
}

// Plan for opening or focusing the floating agent webapp window without
// sending a prompt.
function openPlan(id, links, voice) {
  var entry = agent(id)
  var url = resolveUrl(entry, links)
  return {
    id: entry.id,
    url: url,
    classMatch: classMatch(url),
    title: entry.title,
    name: entry.full,
    voice: voice !== false
  }
}

// Keeps the last few prompts, newest first, without repeats.
function remember(history, text, keep) {
  var question = clean(text)
  var list = Array.isArray(history) ? history.slice() : []
  if (!question) return list
  var at = list.indexOf(question)
  if (at !== -1) list.splice(at, 1)
  list.unshift(question)
  return list.slice(0, keep || 20)
}

if (typeof module !== "undefined") {
  module.exports = {
    AGENTS: AGENTS,
    DEFAULT_AGENT: DEFAULT_AGENT,
    agent: agent,
    agentIds: agentIds,
    shown: shown,
    clean: clean,
    classMatch: classMatch,
    plan: plan,
    openPlan: openPlan,
    remember: remember
  }
}
