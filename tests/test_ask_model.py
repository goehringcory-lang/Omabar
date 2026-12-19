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


@unittest.skipUnless(NODE, "node is not installed")
class AskModelTest(unittest.TestCase):
    def test_gemini_and_claude_are_offered_gemini_first(self):
        self.assertEqual(call("agentIds"), ["gemini", "claude"])
        self.assertEqual(call("agent", "nonsense")["id"], "gemini")
        self.assertEqual(call("pick", None, call("shown", None)), "gemini")
        # A choice saved by the older browser-window box still means Claude.
        self.assertEqual(call("agent", "duet")["id"], "claude")
        self.assertEqual([a["id"] for a in call("shown", ["duet", "gemini", "duet"])], ["claude", "gemini"])
        self.assertEqual([a["id"] for a in call("shown", ["nope"])], ["gemini", "claude"])

    def test_command_asks_the_helper_and_never_a_browser(self):
        self.assertEqual(call("command", "gemini", "  what's up\r\nnext?  ", True),
                         ["ask", "--agent", "gemini", "--voice", "--", "what's up\nnext?"])
        self.assertEqual(call("command", "claude", "hi", False), ["ask", "--agent", "claude", "--", "hi"])
        self.assertIsNone(call("command", "claude", "   ", True))

    def test_pick_keeps_your_agent_even_before_it_is_set_up(self):
        offered = call("shown", None)
        self.assertEqual(call("pick", "gemini", offered), "gemini")
        self.assertEqual(call("pick", "claude", offered), "claude")
        self.assertEqual(call("pick", "duet", offered), "claude")
        self.assertEqual(call("pick", "nope", offered), "gemini")
        self.assertEqual(call("pick", "gemini", call("shown", ["claude"])), "claude")
        # Not set up: the box shows its setup, it doesn't swap agents.
        none = {"agents": {"claude": {"ready": True}, "gemini": {"ready": False}}}
        self.assertFalse(call("ready", "gemini", none))
        self.assertTrue(call("ready", "claude", none))
        self.assertTrue(call("ready", "gemini", None))

    def test_answer_streams_into_the_conversation(self):
        messages = call("begin", [], " hello ")
        self.assertEqual(messages, [{"role": "user", "text": "hello"}, {"role": "agent", "text": ""}])
        step = call("apply", messages, json.dumps({"t": "delta", "text": "Hi "}))
        step = call("apply", step["messages"], json.dumps({"t": "delta", "text": "there."}))
        self.assertEqual(step["messages"][-1], {"role": "agent", "text": "Hi there."})
        self.assertFalse(step["done"])
        self.assertIsNone(step["speaking"])
        self.assertTrue(call("apply", step["messages"], json.dumps({"t": "speak", "on": True}))["speaking"])
        self.assertFalse(call("apply", step["messages"], json.dumps({"t": "speak", "on": False}))["speaking"])
        self.assertTrue(call("apply", step["messages"], json.dumps({"t": "done"}))["done"])
        # Anything that isn't one of the helper's lines changes nothing.
        self.assertEqual(call("apply", step["messages"], "not json")["messages"], step["messages"])

    def test_error_replaces_the_empty_answer_and_offers_setup(self):
        messages = call("begin", [], "hello")
        step = call("apply", messages, json.dumps({"t": "error", "text": "Gemini needs an API key.", "setup": True}))
        self.assertEqual(step["messages"], [
            {"role": "user", "text": "hello"},
            {"role": "error", "text": "Gemini needs an API key.", "setup": True},
        ])
        self.assertTrue(step["done"])
        self.assertEqual(call("settle", messages), [{"role": "user", "text": "hello"}])

    def test_remember_keeps_recent_prompts_without_repeats(self):
        self.assertEqual(call("remember", ["b", "a"], " a ", 20), ["a", "b"])
        self.assertEqual(call("remember", ["b", "a"], "c", 2), ["c", "b"])
        self.assertEqual(call("remember", ["a"], "  ", 20), ["a"])


if __name__ == "__main__":
    unittest.main()
