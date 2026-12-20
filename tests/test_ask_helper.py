"""Checks for bin/omabar-ask against stand-in Gemini servers (the REST text
chat and a small Gemini Live WebSocket server), a stand-in microphone and a
stand-in speaker. From the repository root:

    python3 -m unittest discover -s tests
"""
import base64
import hashlib
import http.server
import json
import os
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HELPER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "bin", "omabar-ask")

# A microphone that says something loud for a moment, then stays quiet.
FAKE_MIC = r'''#!/usr/bin/env python3
import math, struct, sys, time
loud = struct.pack("<1600h", *[int(9000 * math.sin(i / 3.0)) for i in range(1600)])
quiet = bytes(3200)
n = 0
while True:
    sys.stdout.buffer.write(loud if n < 5 else quiet)
    sys.stdout.buffer.flush()
    n += 1
    time.sleep(0.05)
'''

# A speaker that keeps what it was asked to play.
FAKE_SPEAKER = '#!/bin/bash\ncat >> "$STUB/played.raw"\n'

STUBS = {"parecord": FAKE_MIC, "pacat": FAKE_SPEAKER}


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


class FakeLive:
    """Just enough of Gemini Live: a WebSocket that takes a setup message,
    then answers typed text and the first burst of microphone audio with a
    transcript and a short clip of 24 kHz audio."""

    def __init__(self, reject=None, close_after_setup=False, refuse_models=()):
        self.reject = reject
        self.refuse_models = refuse_models
        self.close_after_setup = close_after_setup
        self.seen = []
        self.connections = 0
        self.server = socket.socket()
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(4)
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    @property
    def url(self):
        return "ws://127.0.0.1:%d/ws/live" % self.port

    def close(self):
        self.server.close()

    def _accept(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self._serve, args=(conn, self.connections), daemon=True).start()

    @staticmethod
    def _read(conn, size, buf):
        while len(buf[0]) < size:
            more = conn.recv(65536)
            if not more:
                raise EOFError
            buf[0] += more
        out, buf[0] = buf[0][:size], buf[0][size:]
        return out

    def _recv(self, conn, buf):
        first, second = self._read(conn, 2, buf)
        size = second & 0x7F
        if size == 126:
            size = struct.unpack("!H", self._read(conn, 2, buf))[0]
        elif size == 127:
            size = struct.unpack("!Q", self._read(conn, 8, buf))[0]
        assert second & 0x80, "client frames must be masked"
        mask = self._read(conn, 4, buf)
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(self._read(conn, size, buf)))
        return first & 0x0F, data

    @staticmethod
    def _send(conn, obj, opcode=0x2):
        data = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        head = bytes([0x80 | opcode])
        if len(data) < 126:
            head += bytes([len(data)])
        elif len(data) < 65536:
            head += bytes([126]) + struct.pack("!H", len(data))
        else:
            head += bytes([127]) + struct.pack("!Q", len(data))
        conn.sendall(head + data)

    def _answer(self, conn, heard, said):
        if heard:
            self._send(conn, {"serverContent": {"inputTranscription": {"text": heard}}})
        clip = base64.b64encode(bytes(4800)).decode()   # 0.1 s of silence at 24 kHz
        self._send(conn, {"serverContent": {"modelTurn": {"parts": [{"inlineData": {"mimeType": "audio/pcm;rate=24000", "data": clip}}]}}})
        self._send(conn, {"serverContent": {"outputTranscription": {"text": said}}})
        self._send(conn, {"serverContent": {"turnComplete": True}})

    def _serve(self, conn, number):
        buf = [b""]
        try:
            while b"\r\n\r\n" not in buf[0]:
                buf[0] += conn.recv(4096)
            head, buf[0] = buf[0].split(b"\r\n\r\n", 1)
            lines = head.decode().split("\r\n")
            self.path = lines[0].split(" ")[1]
            key = [l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("sec-websocket-key")][0]
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            conn.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          "Sec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
            heard_audio = False
            while True:
                opcode, data = self._recv(conn, buf)
                if opcode == 0x8:
                    return
                message = json.loads(data)
                self.seen.append(message)
                if "setup" in message:
                    if message["setup"]["model"] in self.refuse_models:
                        self._send(conn, struct.pack("!H", 1011) + b"You exceeded your current quota, please check your plan and billing details.", opcode=0x8)
                        return
                    if self.reject:
                        self._send(conn, struct.pack("!H", 1007) + self.reject.encode(), opcode=0x8)
                        return
                    self._send(conn, {"setupComplete": {}})
                    self._send(conn, {"sessionResumptionUpdate": {"resumable": True, "newHandle": "handle-%d" % number}})
                    if self.close_after_setup and number == 1:
                        self._send(conn, {"goAway": {"timeLeft": "0s"}})
                    continue
                realtime = message.get("realtimeInput") or {}
                if realtime.get("text"):
                    self._answer(conn, None, "You typed " + realtime["text"] + ".")
                elif realtime.get("audio") and not heard_audio:
                    heard_audio = True
                    self._answer(conn, "what time is it", "It's noon.")
        except (EOFError, OSError, ValueError):
            pass
        finally:
            conn.close()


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

    def read(self, name, mode="r"):
        try:
            with open(os.path.join(self.tmp, name), mode) as handle:
                return handle.read()
        except OSError:
            return "" if mode == "r" else b""

    def gemini(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), GeminiHandler)
        server.seen = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:%d/v1beta/models/{model}:streamGenerateContent?alt=sse" % server.server_address[1]
        return server, url

    def live(self, **options):
        server = FakeLive(**options)
        self.addCleanup(server.close)
        return server

    def start_live(self, server, *args):
        proc = subprocess.Popen([sys.executable, HELPER, "live"] + list(args),
                                env=dict(self.env, OMABAR_LIVE_URL=server.url),
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stdin.close)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        events = []
        lock = threading.Lock()

        def pump():
            for line in proc.stdout:
                with lock:
                    events.append(json.loads(line))
        threading.Thread(target=pump, daemon=True).start()
        return proc, events

    def wait_for(self, events, test, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if any(test(e) for e in list(events)):
                return
            time.sleep(0.05)
        self.fail("never saw the event; got %r" % events)

    def end(self, proc):
        proc.stdin.write(json.dumps({"end": True}) + "\n")
        proc.stdin.flush()
        return proc.wait(timeout=10)

    # ── voice chat: Gemini Live ──────────────────────────────────────────
    def test_live_hears_the_microphone_and_answers_aloud(self):
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key", live_voice="Puck")
        server = self.live()
        proc, events = self.start_live(server)
        self.wait_for(events, lambda e: e["t"] == "turn")
        self.wait_for(events, lambda e: e.get("state") == "speaking")
        self.wait_for(events, lambda e: e.get("state") == "listening")
        self.assertEqual(self.end(proc), 0)

        setup = server.seen[0]["setup"]
        self.assertEqual(setup["model"], "models/gemini-3.8-live")
        self.assertEqual(setup["generationConfig"]["responseModalities"], ["AUDIO"])
        self.assertEqual(setup["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], "Puck")
        self.assertIn("inputAudioTranscription", setup)
        self.assertIn("outputAudioTranscription", setup)
        self.assertEqual(setup["tools"], [{"googleSearch": {}}])
        self.assertIn("key=good-key", server.path)
        audio = [m for m in server.seen if (m.get("realtimeInput") or {}).get("audio")]
        self.assertEqual(audio[0]["realtimeInput"]["audio"]["mimeType"], "audio/pcm;rate=16000")
        self.assertEqual(len(base64.b64decode(audio[0]["realtimeInput"]["audio"]["data"])), 3200)

        kinds = [e["t"] for e in events]
        self.assertIn({"t": "heard", "text": "what time is it"}, events)
        self.assertIn({"t": "delta", "text": "It's noon."}, events)
        self.assertLess(kinds.index("heard"), kinds.index("delta"))
        self.assertIn({"t": "live", "state": "connecting"}, events)
        self.assertIn({"t": "live", "state": "listening"}, events)
        self.assertEqual(events[-1]["t"], "live")
        self.assertEqual(events[-1]["state"], "ended")
        time.sleep(0.2)
        self.assertEqual(len(self.read("played.raw", "rb")), 4800)
        # What was said is kept for follow-ups, privately.
        path = os.path.join(self.tmp, "run", "omabar-ask", "gemini.json")
        self.assertEqual([t["text"] for t in json.load(open(path))["turns"]], ["what time is it", "It's noon."])
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

    def test_live_typed_message_is_answered_aloud(self):
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key")
        server = self.live()
        proc, events = self.start_live(server, "--", "hello there")
        self.wait_for(events, lambda e: e.get("text") == "You typed hello there.")
        proc.stdin.write(json.dumps({"text": "and again"}) + "\n")
        proc.stdin.flush()
        self.wait_for(events, lambda e: e.get("text") == "You typed and again.")
        self.end(proc)
        texts = [m["realtimeInput"]["text"] for m in server.seen if (m.get("realtimeInput") or {}).get("text")]
        self.assertEqual(texts, ["hello there", "and again"])

    def test_live_knows_the_earlier_typed_conversation(self):
        _, url = self.gemini()
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key")
        self.run_helper("ask", "--", "remember the word pineapple", OMABAR_GEMINI_URL=url)
        server = self.live()
        proc, events = self.start_live(server)
        self.wait_for(events, lambda e: e["t"] == "turn")
        self.end(proc)
        prompt = server.seen[0]["setup"]["systemInstruction"]["parts"][0]["text"]
        self.assertIn("User: remember the word pineapple", prompt)
        self.assertIn("You: Hello from Gemini.", prompt)

    def test_live_moves_to_a_new_connection_when_told_to(self):
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key")
        server = self.live(close_after_setup=True)
        proc, events = self.start_live(server)
        self.wait_for(events, lambda e: e["t"] == "turn")
        self.end(proc)
        setups = [m["setup"] for m in server.seen if "setup" in m]
        self.assertGreaterEqual(len(setups), 2)
        self.assertEqual(setups[1]["sessionResumption"], {"handle": "handle-1"})
        self.assertNotIn("error", [e["t"] for e in events])

    def test_live_bad_key_asks_for_setup(self):
        self.stub("parecord", "pacat")
        self.configure(gemini_key="wrong")
        server = self.live(reject="API key not valid. Please pass a valid API key.")
        proc, events = self.start_live(server)
        self.assertEqual(proc.wait(timeout=10), 2)
        time.sleep(0.1)
        error = [e for e in events if e["t"] == "error"][0]
        self.assertTrue(error["setup"])
        self.assertEqual(events[-1]["state"], "ended")

    def test_live_tries_the_next_model_when_one_is_out_of_quota(self):
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key")
        server = self.live(refuse_models=("models/gemini-3.8-live",))
        proc, events = self.start_live(server)
        self.wait_for(events, lambda e: e["t"] == "turn")
        self.end(proc)
        models = [m["setup"]["model"] for m in server.seen if "setup" in m]
        self.assertEqual(models[:2], ["models/gemini-3.8-live", "models/gemini-3.1-flash-live-preview"])
        self.assertNotIn("error", [e["t"] for e in events])

    def test_live_shows_googles_words_and_still_answers_a_typed_message(self):
        _, url = self.gemini()
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key", live_model="gemini-3.8-live")
        server = self.live(refuse_models=("models/gemini-3.8-live",))
        proc = subprocess.Popen([sys.executable, HELPER, "live", "--", "hello"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True,
                                env=dict(self.env, OMABAR_LIVE_URL=server.url, OMABAR_GEMINI_URL=url))
        out = proc.stdout.read()   # stdin stays open, as in the bar
        proc.stdin.close()
        proc.wait(timeout=10)
        events = [json.loads(line) for line in out.splitlines() if line.strip()]
        error = [e for e in events if e["t"] == "error"][0]
        self.assertIn("usage limit", error["text"])
        self.assertIn("You exceeded your current quota", error["text"])
        self.assertIn({"t": "delta", "text": "Hello "}, events)
        self.assertIn({"t": "turn"}, events)

    def test_check_reports_each_model(self):
        self.configure(gemini_key="good-key")
        server = self.live(refuse_models=("models/gemini-3.8-live",))
        _, url = self.gemini()
        result = self.run_helper("check", OMABAR_LIVE_URL=server.url, OMABAR_GEMINI_URL=url)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("gemini-3.8-live: refused (code 1011) You exceeded your current quota", result.stdout)
        self.assertIn("gemini-3.1-flash-live-preview: opens", result.stdout)
        self.assertIn("works: Hello from Gemini.", result.stdout)

    def test_live_without_a_key_asks_for_setup(self):
        self.stub("parecord", "pacat")
        server = self.live()
        proc, events = self.start_live(server)
        self.assertEqual(proc.wait(timeout=10), 2)
        time.sleep(0.1)
        self.assertEqual(events[0], {"t": "error", "text": "Gemini needs an API key.", "setup": True})
        self.assertEqual(server.connections, 0)

    def test_stopping_live_ends_cleanly(self):
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key")
        server = self.live()
        proc, events = self.start_live(server)
        self.wait_for(events, lambda e: e.get("state") == "listening")
        proc.send_signal(signal.SIGTERM)
        self.assertEqual(proc.wait(timeout=10), 0)
        time.sleep(0.1)
        self.assertEqual(events[-1]["state"], "ended")

    def test_status_reports_gemini_and_the_microphone(self):
        status = json.loads(self.run_helper("status").stdout)
        self.assertEqual(status["default_mode"], "agent")
        self.assertEqual(status["webapp"]["url"], "https://gemini.google.com/agent")
        self.assertEqual(list(status["agents"]), ["gemini"])
        self.assertFalse(status["agents"]["gemini"]["ready"])
        self.stub("parecord", "pacat")
        self.configure(gemini_key="good-key")
        status = json.loads(self.run_helper("status").stdout)
        self.assertTrue(status["agents"]["gemini"]["ready"])
        self.assertEqual((status["voice"], status["mic"], status["speaker"]), ("live", "parecord", "pacat"))

    # ── typed chat (Voice chat off in Live mode) ─────────────────────────
    def test_gemini_streams_and_sends_the_history(self):
        server, url = self.gemini()
        self.configure(gemini_key="good-key")
        first = self.run_helper("ask", "--", "hi", OMABAR_GEMINI_URL=url)
        self.assertEqual("".join(e["text"] for e in self.events(first) if e["t"] == "delta"), "Hello from Gemini.")
        self.assertEqual(self.events(first)[-1], {"t": "done"})
        self.run_helper("ask", "--", "and again", OMABAR_GEMINI_URL=url)
        contents = server.seen[1]["body"]["contents"]
        self.assertEqual([(c["role"], c["parts"][0]["text"]) for c in contents],
                         [("user", "hi"), ("model", "Hello from Gemini."), ("user", "and again")])
        self.assertIn("gemini-3.8-flash", server.seen[0]["path"])
        self.run_helper("reset")
        self.run_helper("ask", "--", "fresh", OMABAR_GEMINI_URL=url)
        self.assertEqual(len(server.seen[2]["body"]["contents"]), 1)

    def test_gemini_bad_key_asks_for_setup(self):
        _, url = self.gemini()
        self.configure(gemini_key="wrong")
        event = self.events(self.run_helper("ask", "--", "hi", OMABAR_GEMINI_URL=url))[-1]
        self.assertEqual(event["t"], "error")
        self.assertTrue(event["setup"])
        self.assertIn("API key not valid", event["text"])


WEBAPP_STUBS = {
    "omarchy-launch-webapp": (
        'echo "webapp $*" >> "$STUB/log"\n'
        'if [[ -f "$STUB/after_clients.json" ]]; then cp "$STUB/after_clients.json" "$STUB/clients.json"; fi\n'
        'if [[ -f "$STUB/after_active.json" ]]; then cp "$STUB/after_active.json" "$STUB/active.json"; fi\n'
    ),
    "hyprctl": (
        'if [[ $1 == "clients" && $2 == "-j" ]]; then\n'
        '  cat "$STUB/clients.json" 2>/dev/null || echo "[]"\n'
        'elif [[ $1 == "activewindow" && $2 == "-j" ]]; then\n'
        '  cat "$STUB/active.json" 2>/dev/null || echo "{}"\n'
        'elif [[ $1 == "activeworkspace" && $2 == "-j" ]]; then\n'
        '  cat "$STUB/workspace.json" 2>/dev/null || echo \'{"id":1}\'\n'
        'elif [[ $1 == "monitors" && $2 == "-j" ]]; then\n'
        '  cat "$STUB/monitors.json" 2>/dev/null || echo "[]"\n'
        'elif [[ $1 == "dispatch" ]]; then\n'
        '  shift\n'
        '  echo "hyprctl dispatch $*" >> "$STUB/log"\n'
        'fi\n'
    ),
    "wtype": 'echo "wtype $*" >> "$STUB/log"\n',
    "wl-copy": 'if [[ $1 == --type ]]; then echo "copy-$2 $(cat)"; else echo "copy $(cat)"; fi >> "$STUB/log"\n',
    "wl-paste": (
        'if [[ $1 == --list-types ]]; then cat "$STUB/types" 2>/dev/null || echo text/plain\n'
        'else cat "$STUB/clip" 2>/dev/null || printf "old clip"; fi\n'
    ),
    "pactl": (
        'if [[ $1 == "list" && $2 == "sink-inputs" ]]; then\n'
        '  cat "$STUB/sink_inputs" 2>/dev/null || true\n'
        'else\n'
        '  echo "pactl $*" >> "$STUB/log"\n'
        'fi\n'
    ),
    "omarchy-notification-send": 'echo "notify $*" >> "$STUB/log"\n',
}


class AskWebappHelperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="omabar-webapp-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for name, body in WEBAPP_STUBS.items():
            self.write_stub(name, body)
        self.write_json("monitors.json", [
            {"name": "eDP-1", "focused": True, "x": 0, "y": 0, "width": 1920, "height": 1080,
             "scale": 1.0, "transform": 0, "reserved": [0, 46, 0, 0]},
        ])
        self.write_json("clients.json", [])
        self.write_json("active.json", {})
        self.write_json("workspace.json", {"id": 1})
        self.env = {
            "PATH": self.bin + os.pathsep + os.path.dirname(sys.executable) + ":/usr/bin:/bin",
            "HOME": self.tmp,
            "STUB": self.tmp,
            "OMABAR_ASK_WAIT_TICKS": "3",
        }

    def write_stub(self, name, body):
        path = os.path.join(self.bin, name)
        with open(path, "w") as handle:
            handle.write("#!/bin/bash\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def write(self, name, text):
        with open(os.path.join(self.tmp, name), "w") as handle:
            handle.write(text)

    def write_json(self, name, data):
        self.write(name, json.dumps(data))

    def log_lines(self):
        path = os.path.join(self.tmp, "log")
        if not os.path.exists(path):
            return []
        with open(path) as handle:
            return handle.read().splitlines()

    def run_ask(self, *args):
        return subprocess.run([sys.executable, HELPER] + list(args), env=self.env,
                              capture_output=True, text=True, timeout=30)

    def test_launches_floats_docks_and_sends_to_gemini_agent(self):
        win = {"address": "0xagent1", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": False}
        self.write_json("after_clients.json", [win])
        self.write_json("after_active.json", win)
        res = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "summarize my inbox", "0", "460", "640", "on", "top")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.log_lines(), [
            "webapp https://gemini.google.com/agent",
            "hyprctl dispatch setfloating address:0xagent1",
            "hyprctl dispatch resizewindowpixel exact 460 640,address:0xagent1",
            "hyprctl dispatch movewindowpixel exact 730 58,address:0xagent1",
            "hyprctl dispatch focuswindow address:0xagent1",
            "hyprctl dispatch alterzorder top,address:0xagent1",
            "copy summarize my inbox",
            "wtype -M ctrl -k v -m ctrl",
            "wtype -k Return",
            "copy old clip",
        ])

    def test_open_positions_on_hidpi_rotated_and_bottom_bar(self):
        self.write_json("monitors.json", [
            {"name": "DP-1", "focused": True, "x": 1920, "y": 0, "width": 2160, "height": 3840,
             "scale": 2.0, "transform": 1, "reserved": [0, 0, 0, 48]},
        ])
        win = {"address": "0xagent2", "class": "brave-gemini.google.com__agent-Default",
               "initialClass": "brave-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": False}
        self.write_json("after_clients.json", [win])
        self.write_json("after_active.json", win)
        res = self.run_ask("open", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "460", "640", "on", "bottom")
        self.assertEqual(res.returncode, 0, res.stderr)
        log = self.log_lines()
        self.assertIn("hyprctl dispatch resizewindowpixel exact 460 640,address:0xagent2", log)
        self.assertIn("hyprctl dispatch movewindowpixel exact 2650 380,address:0xagent2", log)
        self.assertFalse(any(line.startswith("wtype") for line in log))

    def test_reuses_existing_window_and_moves_from_other_workspace(self):
        win = {"address": "0xagent3", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 2}, "floating": True}
        self.write_json("clients.json", [win])
        self.write_json("active.json", win)
        res = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "follow up", "0", "460", "640", "on", "top")
        self.assertEqual(res.returncode, 0, res.stderr)
        log = self.log_lines()
        self.assertFalse(any(line.startswith("webapp ") for line in log))
        self.assertEqual(log[0], "hyprctl dispatch movetoworkspacesilent 1,address:0xagent3")
        self.assertIn("copy follow up", log)
        self.assertIn("wtype -k Return", log)

    def test_audio_mutes_only_matching_stream(self):
        self.write("sink_inputs", (
            "Sink Input #12\n"
            "\tProperties:\n"
            '\t\tmedia.name = "Spotify"\n'
            "Sink Input #34\n"
            "\tProperties:\n"
            '\t\tmedia.name = "Google Gemini - Chromium"\n'
        ))
        self.assertEqual(self.run_ask("audio", "Gemini", "off").returncode, 0)
        self.assertEqual(self.run_ask("audio", "Gemini", "on").returncode, 0)
        self.assertEqual(self.log_lines(), [
            "pactl set-sink-input-mute 34 1",
            "pactl set-sink-input-mute 34 0",
        ])

    def test_send_without_wtype_leaves_prompt_on_clipboard(self):
        os.unlink(os.path.join(self.bin, "wtype"))
        win = {"address": "0xagent4", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": True}
        self.write_json("clients.json", [win])
        self.write_json("active.json", win)
        res = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "check drive", "0")
        self.assertEqual(res.returncode, 0)
        log = self.log_lines()
        self.assertIn("copy check drive", log)
        self.assertTrue(any(line.startswith("notify ") for line in log))

    def test_send_never_types_into_other_focused_window(self):
        win = {"address": "0xagent5", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": True}
        other = {"address": "0xother", "title": "Terminal"}
        self.write_json("clients.json", [win])
        self.write_json("active.json", other)
        res = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "secret prompt", "0")
        self.assertEqual(res.returncode, 0)
        log = self.log_lines()
        self.assertFalse(any(line.startswith("wtype") for line in log))
        self.assertIn("copy secret prompt", log)
        self.assertTrue(any(line.startswith("notify ") for line in log))

    def test_send_rejects_non_https_url(self):
        res = self.run_ask("send", "http://example.com", "example.com__", "Ex", "Ex", "hi")
        self.assertEqual(res.returncode, 1)


if __name__ == "__main__":
    unittest.main()
