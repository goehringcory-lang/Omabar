"""Checks for bin/omabar-ask with stand-in agents and voices. From the
repository root:

    python3 -m unittest discover -s tests
"""
import http.server
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HELPER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "bin", "omabar-ask")

# A stand-in `claude`: logs how it was called and streams a canned answer.
FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys, time
stub = os.environ["STUB"]
with open(os.path.join(stub, "claude.log"), "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "stdin": sys.stdin.read(), "cwd": os.getcwd()}) + "\n")
if os.path.exists(os.path.join(stub, "claude_fails")):
    print(json.dumps({"type": "result", "is_error": True, "result": "Not logged in · Please run /login", "session_id": "s-1"}))
    sys.exit(1)
def out(obj):
    print(json.dumps(obj), flush=True)
out({"type": "system", "subtype": "init", "session_id": "s-1"})
for piece in ["It is ", "sunny. ", "Take a hat."]:
    out({"type": "stream_event", "session_id": "s-1", "parent_tool_use_id": None,
         "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": piece}}})
    if os.path.exists(os.path.join(stub, "claude_slow")):
        time.sleep(30)
out({"type": "result", "subtype": "success", "is_error": False, "result": "It is sunny. Take a hat.", "session_id": "s-1"})
'''

STUBS = {
    "claude": FAKE_CLAUDE,
    "piper": '#!/bin/bash\necho "piper $* <<$(cat)>>" >> "$STUB/voice.log"\nwhile [[ $# -gt 0 ]]; do [[ $1 == -f ]] && : > "$2"; shift; done\n',
    "pw-play": '#!/bin/bash\necho "play" >> "$STUB/voice.log"\n[[ -f "$STUB/play_slow" ]] && sleep 30\nexit 0\n',
    "espeak-ng": '#!/bin/bash\necho "espeak <<$(cat)>>" >> "$STUB/voice.log"\n',
}


class GeminiHandler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append({"key": self.headers.get("x-goog-api-key"), "body": body, "path": self.path})
        if self.headers.get("x-goog-api-key") != "good-key":
            payload = json.dumps({"error": {"message": "API key not valid. Please pass a valid API key."}}).encode()
            self.send_response(400)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in ["Hello ", "from Gemini."]:
            chunk = {"candidates": [{"content": {"role": "model", "parts": [{"text": piece}]}}]}
            self.wfile.write(("data: " + json.dumps(chunk) + "\r\n\r\n").encode())

    def log_message(self, *args):
        pass


class AskHelperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="omabar-ask-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        os.makedirs(os.path.join(self.tmp, "run"), mode=0o700)
        self.env = {
            "PATH": self.bin + os.pathsep + os.path.dirname(sys.executable) + ":/usr/bin:/bin",
            "HOME": self.tmp,
            "STUB": self.tmp,
            "XDG_CONFIG_HOME": os.path.join(self.tmp, "config"),
            "XDG_DATA_HOME": os.path.join(self.tmp, "data"),
            "XDG_RUNTIME_DIR": os.path.join(self.tmp, "run"),
        }

    def stub(self, *names):
        for name in names:
            path = os.path.join(self.bin, name)
            with open(path, "w") as handle:
                handle.write(STUBS[name])
            os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def voice(self):
        self.stub("piper", "pw-play")
        voices = os.path.join(self.tmp, "data", "omabar", "voices")
        os.makedirs(voices)
        open(os.path.join(voices, "en_US-test.onnx"), "w").close()

    def configure(self, **values):
        path = os.path.join(self.tmp, "config", "omabar")
        os.makedirs(path, exist_ok=True)
        with open(os.path.join(path, "agent.json"), "w") as handle:
            json.dump(values, handle)

    def run_helper(self, *args, **extra):
        return subprocess.run([sys.executable, HELPER] + list(args), env=dict(self.env, **extra),
                              capture_output=True, text=True, timeout=30)

    def events(self, result):
        return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]

    def read(self, name):
        try:
            with open(os.path.join(self.tmp, name)) as handle:
                return handle.read()
        except OSError:
            return ""

    def claude_calls(self):
        return [json.loads(line) for line in self.read("claude.log").splitlines()]

    def gemini(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GeminiHandler)
        server.seen = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:%d/v1beta/models/{model}:streamGenerateContent?alt=sse" % server.server_address[1]
        return server, url

    # ── Claude through Claude Code ───────────────────────────────────────
    def test_claude_streams_the_answer_and_never_opens_a_browser(self):
        self.stub("claude")
        result = self.run_helper("ask", "--agent", "claude", "--", "what's the weather?")
        self.assertEqual(result.returncode, 0, result.stderr)
        events = self.events(result)
        self.assertEqual("".join(e["text"] for e in events if e["t"] == "delta"), "It is sunny. Take a hat.")
        self.assertEqual(events[-1]["t"], "done")
        call = self.claude_calls()[0]
        self.assertEqual(call["stdin"], "what's the weather?")
        self.assertIn("-p", call["argv"])
        self.assertIn("stream-json", call["argv"])
        self.assertNotIn("--resume", call["argv"])
        # It runs in a folder of its own, not in a project.
        self.assertTrue(call["cwd"].startswith(os.path.join(self.tmp, "run")))

    def test_follow_up_continues_the_same_conversation_until_reset(self):
        self.stub("claude")
        self.run_helper("ask", "--agent", "claude", "--", "first")
        self.run_helper("ask", "--agent", "claude", "--", "second")
        self.run_helper("reset")
        self.run_helper("ask", "--agent", "claude", "--", "third")
        calls = self.claude_calls()
        self.assertNotIn("--resume", calls[0]["argv"])
        self.assertEqual(calls[1]["argv"][calls[1]["argv"].index("--resume") + 1], "s-1")
        self.assertNotIn("--resume", calls[2]["argv"])

    def test_sign_in_failure_asks_for_setup(self):
        self.stub("claude")
        open(os.path.join(self.tmp, "claude_fails"), "w").close()
        result = self.run_helper("ask", "--agent", "claude", "--", "hello")
        self.assertEqual(result.returncode, 2)
        event = self.events(result)[-1]
        self.assertEqual(event["t"], "error")
        self.assertIn("Not logged in", event["text"])
        self.assertTrue(event["setup"])

    def test_no_agent_set_up_says_so(self):
        result = self.run_helper("ask", "--agent", "claude", "--", "hello")
        event = self.events(result)[-1]
        self.assertEqual((event["t"], event["setup"]), ("error", True))
        status = json.loads(self.run_helper("status").stdout)
        self.assertFalse(status["agents"]["claude"]["ready"])
        self.assertFalse(status["agents"]["gemini"]["ready"])
        self.assertEqual(status["voice"], "")

    # ── voice ────────────────────────────────────────────────────────────
    def test_voice_chat_reads_the_answer_aloud(self):
        self.stub("claude")
        self.voice()
        result = self.run_helper("ask", "--agent", "claude", "--voice", "--", "weather?")
        events = self.events(result)
        self.assertIn("done", [e["t"] for e in events])
        self.assertIn({"t": "speak", "on": True}, events)
        self.assertEqual(events[-1], {"t": "speak", "on": False})
        log = self.read("voice.log")
        spoken = " ".join(part.split(">>")[0] for part in log.split("<<")[1:])
        self.assertEqual(" ".join(spoken.split()), "It is sunny. Take a hat.")
        self.assertIn("play", log)
        self.assertIn("en_US-test.onnx", log)
        # The agent is told it is being read aloud.
        prompt = self.claude_calls()[0]["argv"]
        self.assertIn("read aloud", prompt[prompt.index("--system-prompt") + 1])

    def test_voice_off_says_nothing(self):
        self.stub("claude")
        self.voice()
        result = self.run_helper("ask", "--agent", "claude", "--", "weather?")
        self.assertNotIn("speak", [e["t"] for e in self.events(result)])
        self.assertEqual(self.read("voice.log"), "")

    def test_falls_back_to_espeak_and_strips_markdown(self):
        self.stub("espeak-ng")
        result = self.run_helper("speak", "**Bold** point: see [the docs](https://example.com) and `code`.")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("espeak <<Bold point: see the docs and code.>>", self.read("voice.log"))
        self.assertEqual(json.loads(self.run_helper("status").stdout)["voice"], "espeak-ng")

    def test_hush_stops_the_voice_but_not_the_answer(self):
        self.stub("claude")
        self.voice()
        open(os.path.join(self.tmp, "play_slow"), "w").close()
        proc = subprocess.Popen([sys.executable, HELPER, "ask", "--agent", "claude", "--voice", "--", "weather?"],
                                env=self.env, stdout=subprocess.PIPE, text=True)
        deadline = time.time() + 15
        while "play" not in self.read("voice.log") and time.time() < deadline:
            time.sleep(0.05)
        self.run_helper("hush")
        out, _ = proc.communicate(timeout=10)
        events = [json.loads(line) for line in out.splitlines()]
        self.assertEqual("".join(e["text"] for e in events if e["t"] == "delta"), "It is sunny. Take a hat.")
        self.assertEqual(events[-1], {"t": "speak", "on": False})

    def test_stopping_ends_the_agent_and_keeps_what_was_said(self):
        self.stub("claude")
        open(os.path.join(self.tmp, "claude_slow"), "w").close()
        proc = subprocess.Popen([sys.executable, HELPER, "ask", "--agent", "claude", "--", "weather?"],
                                env=self.env, stdout=subprocess.PIPE, text=True)
        self.assertEqual(json.loads(proc.stdout.readline())["text"], "It is ")
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
        proc.stdout.close()
        saved = json.loads(self.read("run/omabar-ask/claude.json"))
        self.assertEqual([t["text"] for t in saved["turns"]], ["weather?", "It is "])
        self.assertEqual(saved["claude_session"], "s-1")

    # ── Gemini ───────────────────────────────────────────────────────────
    def test_gemini_streams_and_sends_the_history(self):
        server, url = self.gemini()
        self.configure(gemini_key="good-key")
        first = self.run_helper("ask", "--agent", "gemini", "--", "hi", OMABAR_GEMINI_URL=url)
        self.assertEqual("".join(e["text"] for e in self.events(first) if e["t"] == "delta"), "Hello from Gemini.")
        self.run_helper("ask", "--agent", "gemini", "--", "and again", OMABAR_GEMINI_URL=url)
        contents = server.seen[1]["body"]["contents"]
        self.assertEqual([(c["role"], c["parts"][0]["text"]) for c in contents],
                         [("user", "hi"), ("model", "Hello from Gemini."), ("user", "and again")])
        self.assertIn("gemini-3.8-flash", server.seen[0]["path"])
        self.assertTrue(json.loads(self.run_helper("status").stdout)["agents"]["gemini"]["ready"])

    def test_gemini_bad_key_asks_for_setup(self):
        _, url = self.gemini()
        self.configure(gemini_key="wrong")
        event = self.events(self.run_helper("ask", "--agent", "gemini", "--", "hi", OMABAR_GEMINI_URL=url))[-1]
        self.assertEqual(event["t"], "error")
        self.assertTrue(event["setup"])
        self.assertIn("API key not valid", event["text"])

    def test_conversation_file_is_private(self):
        self.stub("claude")
        self.run_helper("ask", "--agent", "claude", "--", "secret plans")
        mode = os.stat(os.path.join(self.tmp, "run", "omabar-ask", "claude.json")).st_mode
        self.assertEqual(stat.S_IMODE(mode), 0o600)


if __name__ == "__main__":
    unittest.main()
