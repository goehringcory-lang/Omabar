// What the Agent box knows without the shell: which agents it offers, how a
// line from bin/omabar-ask changes the conversation on screen, and the recent
// prompts. Kept apart from the QML so tests/test_ask_model.py can run it
// under node.

// Supported agents, in default order. Gemini is the default.
//   id   - setting key ("claude", "gemini"), also bin/omabar-ask's --agent
//   name - label on the chip
//   full - name used in the placeholder and notices
var AGENTS = [
  { id: "gemini", name: "Gemini", full: "Gemini" },
  { id: "claude", name: "Claude", full: "Claude" }
]

var DEFAULT_AGENT = "gemini"

// Ids from before the box answered in place ("duet" was Claude Duet's page).
var OLD_IDS = { duet: "claude" }

function agentId(id) {
  var wanted = String(id === undefined || id === null ? "" : id).toLowerCase()
  return OLD_IDS[wanted] || wanted
}

function agent(id) {
  var wanted = agentId(id)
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
    var id = agentId(only[i])
    for (var j = 0; j < AGENTS.length; j++) {
      if (AGENTS[j].id === id && out.indexOf(AGENTS[j]) === -1) out.push(AGENTS[j])
    }
  }
  return out.length ? out : AGENTS.slice()
}

// The agent to start on: the wanted one when it is offered and set up, else
// the first offered one that is set up, else the wanted one. `status` is
// `omabar-ask status` (null before it has answered).
function pick(wanted, offered, status) {
  var list = Array.isArray(offered) && offered.length ? offered : AGENTS
  var id = agentId(wanted)
  var known = false
  for (var i = 0; i < list.length; i++) if (list[i].id === id) known = true
  if (!known) id = list[0].id
  if (!status || !status.agents) return id
  if (status.agents[id] && status.agents[id].ready) return id
  for (var j = 0; j < list.length; j++) {
    var other = status.agents[list[j].id]
    if (other && other.ready) return list[j].id
  }
  return id
}

function ready(id, status) {
  if (!status || !status.agents) return true
  var entry = status.agents[agentId(id)]
  return !!(entry && entry.ready)
}

function clean(text) {
  return String(text === undefined || text === null ? "" : text).replace(/\r\n?/g, "\n").trim()
}

// The command line for a question, after the helper's path.
function command(id, text, voice) {
  var question = clean(text)
  if (!question) return null
  var args = ["ask", "--agent", agent(id).id]
  if (voice) args.push("--voice")
  args.push("--", question)
  return args
}

// A conversation is a list of { role: "user" | "agent" | "error", text, setup }.
// Starts a turn: the question, then an empty answer to fill in.
function begin(messages, text) {
  var list = Array.isArray(messages) ? messages.slice() : []
  list.push({ role: "user", text: clean(text) })
  list.push({ role: "agent", text: "" })
  return list
}

// One line of `omabar-ask ask` output applied to the conversation. Returns
// { messages, speaking, done } where speaking is true/false when the line
// changes it and null otherwise.
function apply(messages, line) {
  var out = { messages: messages, speaking: null, done: false }
  var event
  try { event = JSON.parse(line) } catch (e) { return out }
  if (!event || typeof event !== "object") return out
  var list
  if (event.t === "delta" && typeof event.text === "string") {
    list = messages.slice()
    var last = list.length ? list[list.length - 1] : null
    if (last && last.role === "agent") list[list.length - 1] = { role: "agent", text: last.text + event.text }
    else list.push({ role: "agent", text: event.text })
    out.messages = list
  } else if (event.t === "speak") {
    out.speaking = !!event.on
  } else if (event.t === "done") {
    out.done = true
  } else if (event.t === "error") {
    list = settle(messages)
    list.push({ role: "error", text: String(event.text || "Something went wrong."), setup: !!event.setup })
    out.messages = list
    out.done = true
  }
  return out
}

// Drops an answer that never got any text (a stopped or failed turn).
function settle(messages) {
  var list = Array.isArray(messages) ? messages.slice() : []
  var last = list.length ? list[list.length - 1] : null
  if (last && last.role === "agent" && clean(last.text) === "") list.pop()
  return list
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
    agentId: agentId,
    agentIds: agentIds,
    shown: shown,
    pick: pick,
    ready: ready,
    clean: clean,
    command: command,
    begin: begin,
    apply: apply,
    settle: settle,
    remember: remember
  }
}
