// What the Agent box knows without the shell: how a line from bin/omabar-ask
// changes the conversation on screen, what the voice chat is doing, and the
// recent prompts. Kept apart from the QML so tests/test_ask_model.py can run
// it under node.

// The box talks with Gemini only: Gemini Live for voice chat, the Gemini API
// for typed questions when voice chat is off.
var AGENT = { id: "gemini", name: "Gemini", full: "Gemini" }

function ready(status) {
  if (!status || !status.agents) return true
  var entry = status.agents.gemini
  return !!(entry && entry.ready)
}

function clean(text) {
  return String(text === undefined || text === null ? "" : text).replace(/\r\n?/g, "\n").trim()
}

// The command line for a typed question with voice chat off, after the
// helper's path.
function command(text) {
  var question = clean(text)
  if (!question) return null
  return ["ask", "--", question]
}

// The command line that starts a voice chat, with an optional first message.
function liveCommand(text) {
  var first = clean(text)
  return first ? ["live", "--", first] : ["live"]
}

// A line for the voice chat's stdin.
function liveLine(fields) {
  return JSON.stringify(fields) + "\n"
}

// A conversation is a list of { role: "user" | "agent" | "error", text,
// setup, open }. `open` is true while more words can still join a bubble
// (what you are saying, or an answer still coming).
// Starts a typed turn: the question, then an empty answer to fill in.
function begin(messages, text) {
  var list = Array.isArray(messages) ? messages.slice() : []
  list.push({ role: "user", text: clean(text) })
  list.push({ role: "agent", text: "", open: true })
  return list
}

// Adds what you typed during a voice chat; the answer arrives as you hear it.
function say(messages, text) {
  var list = close(messages)
  list.push({ role: "user", text: clean(text) })
  return list
}

// Closes the last bubble, so the next words start a new one.
function close(messages) {
  var list = Array.isArray(messages) ? messages.slice() : []
  var last = list.length ? list[list.length - 1] : null
  if (last && last.open) {
    if (last.role === "agent" && clean(last.text) === "") list.pop()
    else list[list.length - 1] = { role: last.role, text: last.text }
  }
  return list
}

function append(messages, role, text) {
  var list = messages.slice()
  var last = list.length ? list[list.length - 1] : null
  if (last && last.role === role && last.open) {
    list[list.length - 1] = { role: role, text: last.text + text, open: true }
    return list
  }
  if (role === "user") list = close(list)
  else if (last && last.role === "user" && last.open) list[list.length - 1] = { role: "user", text: last.text }
  list.push({ role: role, text: text, open: true })
  return list
}

// One line of `omabar-ask ask` or `omabar-ask live` output applied to the
// box. Returns { messages, state, level, done } where state is the voice
// chat's new state ("connecting", "listening", "thinking", "speaking",
// "ended") or null, and level the microphone's loudness or null.
function apply(messages, line) {
  var out = { messages: messages, state: null, level: null, done: false }
  var event
  try { event = JSON.parse(line) } catch (e) { return out }
  if (!event || typeof event !== "object") return out
  if (event.t === "delta" && typeof event.text === "string") {
    out.messages = append(messages, "agent", event.text)
  } else if (event.t === "heard" && typeof event.text === "string") {
    out.messages = append(messages, "user", event.text)
  } else if (event.t === "turn" || event.t === "interrupted") {
    out.messages = close(messages)
  } else if (event.t === "live" && typeof event.state === "string") {
    out.state = event.state
    if (event.state === "ended") out.messages = close(messages)
  } else if (event.t === "level" && typeof event.v === "number") {
    out.level = Math.max(0, Math.min(1, event.v))
  } else if (event.t === "done") {
    out.messages = close(messages)
    out.done = true
  } else if (event.t === "error") {
    var list = close(messages)
    list.push({ role: "error", text: String(event.text || "Something went wrong."), setup: !!event.setup })
    out.messages = list
    out.done = true
  }
  return out
}

// Drops an answer that never got any text (a stopped or failed turn).
function settle(messages) {
  return close(messages)
}

// What the line under the text box says.
function hint(state, opts) {
  var o = opts || {}
  if (state === "connecting") return "Connecting to Gemini Live…"
  if (state === "listening") return "Listening… just talk · mic to end"
  if (state === "thinking") return "Thinking…"
  if (state === "speaking") return o.bargeIn ? "Speaking… talk over it anytime" : "Speaking… Esc to cut in"
  if (o.answering) return "Gemini is answering… Esc to stop"
  if (o.ready === false) return "Add a Gemini key to start"
  if (o.voice && !o.voiceReady) return "No microphone or speaker found · typed answers only"
  if (o.voice) return "Voice chat on · press the mic and talk, or type"
  return "Voice chat off · Enter to send"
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
    AGENT: AGENT,
    ready: ready,
    clean: clean,
    command: command,
    liveCommand: liveCommand,
    liveLine: liveLine,
    begin: begin,
    say: say,
    close: close,
    apply: apply,
    settle: settle,
    hint: hint,
    remember: remember
  }
}
