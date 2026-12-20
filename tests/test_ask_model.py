"""Checks for modules/OmabarAskModel.js (run through node). From the
repository root:

    python3 -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import unittest

MODEL = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "modules", "OmabarAskModel.js")
NODE = shutil.which("node")


def call(fn, *args):
    script = "const m = require(%s); process.stdout.write(JSON.stringify(m[%s](...%s)))" % (
        json.dumps(MODEL), json.dumps(fn), json.dumps(list(args)))
    out = subprocess.run([NODE, "-e", script], check=True, capture_output=True, text=True).stdout
    return json.loads(out) if out else None


def play(messages, *events):
    out = {"messages": messages}
    for event in events:
        out = call("apply", out["messages"], json.dumps(event))
    return out


def plain(messages):
    return [(m["role"], m["text"]) for m in messages]


@unittest.skipUnless(NODE, "node is not installed")
class AskModelTest(unittest.TestCase):
    def test_agent_mode_is_default_and_builds_webapp_commands(self):
        self.assertEqual(call("normalizeMode", None), "agent")
        self.assertEqual(call("normalizeMode", "unknown"), "agent")
        self.assertEqual(call("normalizeMode", "live"), "live")
        self.assertEqual(call("resolveAgentUrl", ""), "https://gemini.google.com/agent")
        self.assertEqual(call("resolveAgentUrl", "javascript:alert(1)"), "https://gemini.google.com/agent")
        self.assertEqual(call("resolveAgentUrl", "https://gemini.google.com/app"), "https://gemini.google.com/app")
        self.assertEqual(call("classMatch", "https://gemini.google.com/agent"), "gemini.google.com__agent")
        self.assertIsNone(call("agentSendPlan", "   ", "", True))
        plan = call("agentSendPlan", "  summarize my inbox ", "", True)
        self.assertEqual(plan, {
            "id": "gemini",
            "url": "https://gemini.google.com/agent",
            "classMatch": "gemini.google.com__agent",
            "title": "Gemini",
            "name": "Gemini Agent",
            "voice": True,
            "question": "summarize my inbox",
        })
        self.assertEqual(
            call("sendCommand", plan, 2500, 460, 640, "top"),
            ["send", "https://gemini.google.com/agent", "gemini.google.com__agent",
             "Gemini", "Gemini Agent", "summarize my inbox", "2500", "460", "640", "on", "top"],
        )
        open_plan = call("agentOpenPlan", "", False)
        self.assertEqual(
            call("openCommand", open_plan, 460, 640, "bottom"),
            ["open", "https://gemini.google.com/agent", "gemini.google.com__agent",
             "Gemini", "Gemini Agent", "460", "640", "off", "bottom"],
        )
        self.assertEqual(call("audioCommand", False), ["audio", "Gemini", "off"])
        self.assertEqual(call("audioCommand", True), ["audio", "Gemini", "on"])
        self.assertIn("Gmail", call("agentHint", {}))
        self.assertIn("muted", call("agentHint", {"voice": False}))
        self.assertIn("clipboard", call("agentHint", {"wtype": False}))

    def test_commands_ask_the_helper_and_never_a_browser(self):
        self.assertEqual(call("command", "  what's up? "), ["ask", "--", "what's up?"])
        self.assertIsNone(call("command", "   "))
        self.assertEqual(call("liveCommand", ""), ["live"])
        self.assertEqual(call("liveCommand", "hi"), ["live", "--", "hi"])
        self.assertEqual(json.loads(call("liveLine", {"text": "hi"})), {"text": "hi"})

    def test_ready_only_needs_a_gemini_key(self):
        self.assertTrue(call("ready", None))
        self.assertFalse(call("ready", {"agents": {"gemini": {"ready": False}}}))
        self.assertTrue(call("ready", {"agents": {"gemini": {"ready": True}}}))

    def test_typed_answer_streams_into_the_conversation(self):
        messages = call("begin", [], "weather?")
        self.assertEqual(plain(messages), [("user", "weather?"), ("agent", "")])
        out = play(messages, {"t": "delta", "text": "Sunny"}, {"t": "delta", "text": " today."}, {"t": "done"})
        self.assertTrue(out["done"])
        self.assertEqual(plain(out["messages"]), [("user", "weather?"), ("agent", "Sunny today.")])

    def test_voice_chat_fills_both_sides_as_they_talk(self):
        out = play([], {"t": "live", "state": "listening"},
                   {"t": "heard", "text": "what time"}, {"t": "heard", "text": " is it"},
                   {"t": "delta", "text": "It's "}, {"t": "delta", "text": "noon."}, {"t": "turn"},
                   {"t": "heard", "text": "thanks"}, {"t": "delta", "text": "Anytime."}, {"t": "turn"})
        self.assertEqual(plain(out["messages"]), [("user", "what time is it"), ("agent", "It's noon."),
                                                  ("user", "thanks"), ("agent", "Anytime.")])
        self.assertFalse(any(m.get("open") for m in out["messages"]))

    def test_an_answer_after_an_interruption_starts_a_new_bubble(self):
        out = play([], {"t": "delta", "text": "Long story"}, {"t": "interrupted"}, {"t": "delta", "text": "Sure."})
        self.assertEqual(plain(out["messages"]), [("agent", "Long story"), ("agent", "Sure.")])

    def test_typed_message_during_voice_chat(self):
        messages = call("say", [], "  hello ")
        out = play(messages, {"t": "delta", "text": "Hi!"}, {"t": "turn"})
        self.assertEqual(plain(out["messages"]), [("user", "hello"), ("agent", "Hi!")])

    def test_state_and_level(self):
        self.assertEqual(play([], {"t": "live", "state": "speaking"})["state"], "speaking")
        self.assertEqual(play([], {"t": "level", "v": 3})["level"], 1)
        self.assertIsNone(play([], {"t": "delta", "text": "x"})["state"])

    def test_error_replaces_the_empty_answer_and_offers_setup(self):
        messages = call("begin", [], "hi")
        out = play(messages, {"t": "error", "text": "Gemini needs an API key.", "setup": True})
        self.assertTrue(out["done"])
        self.assertEqual(out["messages"][-1], {"role": "error", "text": "Gemini needs an API key.", "setup": True})
        self.assertEqual(plain(out["messages"])[:1], [("user", "hi")])
        self.assertEqual(len(out["messages"]), 2)

    def test_hints(self):
        self.assertIn("Listening", call("hint", "listening", {}))
        self.assertIn("Esc", call("hint", "speaking", {}))
        self.assertIn("talk over", call("hint", "speaking", {"bargeIn": True}))
        self.assertIn("press the mic", call("hint", "", {"voice": True, "voiceReady": True}))
        self.assertIn("Voice chat off", call("hint", "", {"voice": False}))

    def test_remember_keeps_recent_prompts_without_repeats(self):
        history = call("remember", ["b", "a"], "a", 2)
        self.assertEqual(history, ["a", "b"])
        self.assertEqual(call("remember", ["x"], "  ", 3), ["x"])


if __name__ == "__main__":
    unittest.main()
