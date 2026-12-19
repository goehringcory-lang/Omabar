"""Checks for bin/omabar-ask with stand-in desktop commands. From the
repository root:

    python3 -m unittest discover -s tests
"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest

HELPER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "bin", "omabar-ask")

DEFAULT_MONITORS = [
    {"name": "eDP-1", "focused": True, "x": 0, "y": 0, "width": 1920, "height": 1080,
     "scale": 1.0, "transform": 0, "reserved": [0, 46, 0, 0]},
]

STUBS = {
    "omarchy-launch-webapp": (
        'echo "webapp $*" >> "$STUB/log"\n'
        'if [[ -f "$STUB/after_clients.json" ]]; then cp "$STUB/after_clients.json" "$STUB/clients.json"; fi\n'
        'if [[ -f "$STUB/after_active.json" ]]; then cp "$STUB/after_active.json" "$STUB/active.json"; fi\n'
    ),
    "omarchy-launch-browser": 'echo "browser $*" >> "$STUB/log"\n',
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
    "wl-copy": (
        'if [[ $1 == --type ]]; then echo "copy-$2 $(cat)"; else echo "copy $(cat)"; fi >> "$STUB/log"\n'
    ),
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


@unittest.skipUnless(shutil.which("jq"), "jq is not installed")
class AskHelperTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.bindir = os.path.join(self.dir, "bin")
        os.mkdir(self.bindir)
        for name, body in STUBS.items():
            self.write_stub(name, body)
        self.write_json("monitors.json", DEFAULT_MONITORS)
        self.write_json("clients.json", [])
        self.write_json("active.json", {})
        self.write_json("workspace.json", {"id": 1})
        self.env = dict(os.environ, STUB=self.dir, OMABAR_ASK_WAIT_TICKS="3",
                        PATH=self.bindir + ":" + os.environ["PATH"])

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write_stub(self, name, body):
        path = os.path.join(self.bindir, name)
        with open(path, "w") as f:
            f.write("#!/bin/bash\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def write(self, name, text):
        with open(os.path.join(self.dir, name), "w") as f:
            f.write(text)

    def write_json(self, name, data):
        self.write(name, json.dumps(data))

    def log_lines(self):
        path = os.path.join(self.dir, "log")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return f.read().splitlines()

    def run_ask(self, *args):
        subprocess.run([HELPER, *args], env=self.env, check=True, timeout=30)
        return self.log_lines()

    def test_launches_floats_docks_and_sends_to_gemini_agent(self):
        win = {"address": "0xagent1", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": False}
        self.write_json("after_clients.json", [win])
        self.write_json("after_active.json", win)

        log = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "summarize my inbox", "0", "460", "640", "on", "top")
        self.assertEqual(log, [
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

    def test_positions_correctly_on_hidpi_and_bottom_bar(self):
        self.write_json("monitors.json", [
            {"name": "DP-1", "focused": True, "x": 1920, "y": 0, "width": 3840, "height": 2160,
             "scale": 2.0, "transform": 0, "reserved": [0, 0, 0, 48]},
        ])
        win = {"address": "0xduet1", "class": "brave-claude.ai__duet-Default",
               "initialClass": "brave-claude.ai__duet-Default",
               "title": "Claude", "workspace": {"id": 1}, "floating": False}
        self.write_json("after_clients.json", [win])
        self.write_json("after_active.json", win)

        log = self.run_ask("open", "https://claude.ai/duet", "claude.ai__duet",
                           "Claude", "Claude Duet", "460", "640", "on", "bottom")
        # Logical size: 1920x1080 at x=1920 -> x = 1920 + (1920-460)/2 = 2650,
        # y = 0 + 1080 - 48 - 640 - 12 = 380.
        self.assertIn("hyprctl dispatch resizewindowpixel exact 460 640,address:0xduet1", log)
        self.assertIn("hyprctl dispatch movewindowpixel exact 2650 380,address:0xduet1", log)
        self.assertFalse(any(line.startswith("wtype") for line in log))

    def test_reuses_existing_floating_window_on_same_workspace(self):
        win = {"address": "0xagent2", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": True}
        self.write_json("clients.json", [win])
        self.write_json("active.json", win)

        log = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "follow up", "0", "460", "640", "on", "top")
        self.assertFalse(any(line.startswith("webapp ") for line in log))
        self.assertEqual(log[:2], [
            "hyprctl dispatch focuswindow address:0xagent2",
            "hyprctl dispatch alterzorder top,address:0xagent2",
        ])
        self.assertIn("copy follow up", log)
        self.assertIn("wtype -k Return", log)

    def test_pulls_existing_window_from_another_workspace_under_bar(self):
        win = {"address": "0xagent3", "class": "chrome-claude.ai__duet-Default",
               "initialClass": "chrome-claude.ai__duet-Default",
               "title": "Claude", "workspace": {"id": 3}, "floating": True}
        self.write_json("clients.json", [win])
        self.write_json("active.json", win)
        self.write_json("workspace.json", {"id": 2})

        log = self.run_ask("open", "https://claude.ai/duet", "claude.ai__duet",
                           "Claude", "Claude Duet", "460", "640", "on", "top")
        self.assertFalse(any(line.startswith("webapp ") for line in log))
        self.assertEqual(log[0], "hyprctl dispatch movetoworkspacesilent 2,address:0xagent3")
        self.assertIn("hyprctl dispatch movewindowpixel exact 730 58,address:0xagent3", log)

    def test_never_types_into_another_window(self):
        win = {"address": "0xagent4", "class": "chrome-gemini.google.com__agent-Default",
               "initialClass": "chrome-gemini.google.com__agent-Default",
               "title": "Gemini", "workspace": {"id": 1}, "floating": True}
        self.write_json("clients.json", [win])
        # User switched away to a regular browser tab that also has "Gemini" in its title.
        self.write_json("active.json", {"address": "0xother", "title": "Gemini Docs - Brave"})

        log = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "keep safe", "0", "460", "640", "on", "top")
        self.assertFalse(any(line.startswith("wtype") for line in log))
        self.assertIn("copy keep safe", log)
        self.assertTrue(any(line.startswith("notify ") for line in log))

    def test_falls_back_to_browser_without_floating_it(self):
        os.remove(os.path.join(self.bindir, "omarchy-launch-webapp"))
        # Prevent finding any real omarchy-launch-webapp on the host PATH.
        self.write_stub("omarchy-launch-webapp", "exit 1\n")
        self.write_json("active.json", {"address": "0xbrowser", "title": "Google Gemini - Firefox"})

        log = self.run_ask("send", "https://gemini.google.com/agent", "gemini.google.com__agent",
                           "Gemini", "Gemini Agent", "hello browser", "0", "460", "640", "on", "top")
        self.assertIn("browser https://gemini.google.com/agent", log)
        self.assertFalse(any("setfloating" in line for line in log))
        self.assertIn("copy hello browser", log)
        self.assertIn("wtype -k Return", log)

    def test_audio_mutes_and_unmutes_only_matching_agent_stream(self):
        self.write("sink_inputs", (
            "Sink Input #41\n"
            "\tProperties:\n"
            "\t\tmedia.name = \"Spotify\"\n"
            "Sink Input #42\n"
            "\tProperties:\n"
            "\t\tmedia.name = \"Google Gemini\"\n"
            "Sink Input #43\n"
            "\tProperties:\n"
            "\t\tmedia.name = \"Claude Duet\"\n"
        ))

        log_off = self.run_ask("audio", "Gemini", "off")
        self.assertEqual(log_off, ["pactl set-sink-input-mute 42 1"])

        log_on = self.run_ask("audio", "Gemini", "on")
        self.assertEqual(log_on, [
            "pactl set-sink-input-mute 42 1",
            "pactl set-sink-input-mute 42 0",
        ])


if __name__ == "__main__":
    unittest.main()
