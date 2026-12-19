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
    def test_gemini_agent_is_default_and_uses_agent_url(self):
        self.assertEqual(call("agentIds"), ["gemini", "duet"])
        plan = call("plan", "gemini", "  check my calendar\nfor tomorrow  ")
        self.assertEqual(plan["id"], "gemini")
        self.assertEqual(plan["name"], "Gemini Agent")
        self.assertEqual(plan["title"], "Gemini")
        self.assertEqual(plan["url"], "https://gemini.google.com/agent")
        self.assertEqual(plan["classMatch"], "gemini.google.com__agent")
        self.assertEqual(plan["question"], "check my calendar\nfor tomorrow")
        self.assertTrue(plan["voice"])

    def test_duet_uses_claude_duet_url_and_class_match(self):
        plan = call("plan", "duet", "draft a reply", None, False)
        self.assertEqual(plan["id"], "duet")
        self.assertEqual(plan["name"], "Claude Duet")
        self.assertEqual(plan["title"], "Claude")
        self.assertEqual(plan["url"], "https://claude.ai/duet")
        self.assertEqual(plan["classMatch"], "claude.ai__duet")
        self.assertEqual(plan["question"], "draft a reply")
        self.assertFalse(plan["voice"])

    def test_open_plan_opens_window_without_prompt(self):
        opened = call("openPlan", "gemini", None, True)
        self.assertEqual(opened["url"], "https://gemini.google.com/agent")
        self.assertEqual(opened["classMatch"], "gemini.google.com__agent")
        self.assertTrue(opened["voice"])
        self.assertNotIn("question", opened)

    def test_links_setting_overrides_url_and_updates_class_match(self):
        plan = call("plan", "duet", "hi", {"duet": "https://claude.ai/duet/team"})
        self.assertEqual(plan["url"], "https://claude.ai/duet/team")
        self.assertEqual(plan["classMatch"], "claude.ai__duet_team")
        # Only https links are accepted.
        bad = call("plan", "duet", "hi", {"duet": "javascript:alert(1)"})
        self.assertEqual(bad["url"], "https://claude.ai/duet")
        self.assertEqual(bad["classMatch"], "claude.ai__duet")

    def test_class_match_handles_root_and_trailing_slashes(self):
        self.assertEqual(call("classMatch", "https://gemini.google.com/agent/"), "gemini.google.com__agent")
        self.assertEqual(call("classMatch", "https://claude.ai/"), "claude.ai__")
        self.assertEqual(call("classMatch", "http://insecure.example/"), "")

    def test_empty_prompt_plans_nothing(self):
        self.assertIsNone(call("plan", "gemini", "   \r\n "))

    def test_unknown_agent_falls_back_to_gemini(self):
        self.assertEqual(call("agent", "claude")["id"], "gemini")
        self.assertEqual(call("agent", "nope")["id"], "gemini")

    def test_shown_follows_setting_order_and_ignores_unknown(self):
        ids = [a["id"] for a in call("shown", ["Duet", "chatgpt", "gemini", "duet"])]
        self.assertEqual(ids, ["duet", "gemini"])
        self.assertEqual([a["id"] for a in call("shown", [])], ["gemini", "duet"])
        self.assertEqual([a["id"] for a in call("shown", ["claude", "grok"])], ["gemini", "duet"])

    def test_history_newest_first_without_repeats(self):
        h = call("remember", ["b", "a"], " a ", 20)
        self.assertEqual(h, ["a", "b"])
        self.assertEqual(len(call("remember", [str(i) for i in range(30)], "new", 20)), 20)


if __name__ == "__main__":
    unittest.main()
