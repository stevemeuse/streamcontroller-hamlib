"""Tests for rigctld.py, against a fake rigctld and (if installed) Hamlib's dummy rig.

Run with `make test` (or `python3 -m unittest discover -s tests`). These need no
StreamController, no GTK and no radio.
"""

from __future__ import annotations

import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import rigctld  # noqa: E402

# Replies captured from rigctld 4.5.5 (Hamlib dummy rig, extended protocol).
CAPTURED = {
    "+f": ["get_freq:", "Frequency: 145000000", "RPRT 0"],
    "+m": ["get_mode:", "Mode: FM", "Passband: 15000", "RPRT 0"],
    "+t (refused)": ["get_ptt:", "RPRT -11"],
}


class FakeRig:
    """The state of a pretend radio, shared by the fake server's handlers."""

    def __init__(self):
        self.frequency = 14074000
        self.mode = "USB"
        self.passband = 2400
        self.ptt = 0
        self.ptt_readable = True
        self.log: list[str] = []
        self.lock = threading.Lock()

    def answer(self, line: str) -> list[str]:
        with self.lock:
            self.log.append(line)
            if not line.startswith("+"):
                return ["RPRT -1"]
            cmd, *args = line[1:].split()
            if cmd == "f":
                return ["get_freq:", f"Frequency: {self.frequency}", "RPRT 0"]
            if cmd == "m":
                return ["get_mode:", f"Mode: {self.mode}", f"Passband: {self.passband}", "RPRT 0"]
            if cmd == "t":
                if not self.ptt_readable:
                    return ["get_ptt:", "RPRT -11"]
                return ["get_ptt:", f"PTT: {self.ptt}", "RPRT 0"]
            if cmd == "F":
                self.frequency = int(args[0])
                return [f"set_freq: {args[0]}", "RPRT 0"]
            if cmd == "M":
                if args[0] == "BAD":
                    return [f"set_mode: {' '.join(args)}", "RPRT -1"]
                self.mode, self.passband = args[0], int(args[1])
                return [f"set_mode: {' '.join(args)}", "RPRT 0"]
            if cmd == "T":
                self.ptt = int(args[0])
                return [f"set_ptt: {args[0]}", "RPRT 0"]
            return ["RPRT -4"]


class FakeRigctld:
    """A local TCP server speaking enough of rigctld's extended protocol."""

    def __init__(self):
        self.rig = FakeRig()
        rig = self.rig

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                for raw in self.rfile:
                    reply = rig.answer(raw.decode().strip())
                    self.wfile.write(("\n".join(reply) + "\n").encode())

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ParseTests(unittest.TestCase):
    def test_get_freq(self):
        self.assertEqual(rigctld.parse_reply(CAPTURED["+f"]), {"Frequency": "145000000"})

    def test_get_mode(self):
        self.assertEqual(rigctld.parse_reply(CAPTURED["+m"]), {"Mode": "FM", "Passband": "15000"})

    def test_refused_reply_has_no_values(self):
        self.assertEqual(rigctld.parse_reply(CAPTURED["+t (refused)"]), {})

    def test_rprt(self):
        self.assertEqual(rigctld.parse_rprt("RPRT 0"), 0)
        self.assertEqual(rigctld.parse_rprt("RPRT -11"), -11)
        with self.assertRaises(ValueError):
            rigctld.parse_rprt("Frequency: 1")


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeRigctld()
        self.client = rigctld.RigctldClient("127.0.0.1", self.fake.port, poll_interval=0.1)
        self.client.start()

    def tearDown(self):
        self.client.stop()
        self.fake.close()

    def test_does_not_connect_until_a_key_wants_something(self):
        time.sleep(0.5)
        self.assertFalse(self.client.state.connected)
        self.assertEqual(self.fake.rig.log, [])

    def test_polls_only_what_is_wanted(self):
        self.client.want("frequency")
        self.assertTrue(wait_for(lambda: self.client.state.frequency == 14074000))
        time.sleep(0.3)
        self.assertTrue(all(line == "+f" for line in self.fake.rig.log), self.fake.rig.log)
        self.assertIsNone(self.client.state.mode)

    def test_follows_changes_on_the_radio(self):
        self.client.want("frequency", "mode")
        self.assertTrue(wait_for(lambda: self.client.state.mode == "USB"))
        with self.fake.rig.lock:
            self.fake.rig.frequency = 50313000
            self.fake.rig.mode = "PKTUSB"
        self.assertTrue(wait_for(lambda: self.client.state.frequency == 50313000))
        self.assertEqual(self.client.state.mode, "PKTUSB")

    def test_set_frequency_and_mode(self):
        results = []
        self.client.set_frequency(7074000, done=lambda ok, msg: results.append(ok))
        self.client.set_mode("PKTUSB", 3000, done=lambda ok, msg: results.append(ok))
        self.assertTrue(wait_for(lambda: len(results) == 2))
        self.assertEqual(results, [True, True])
        self.assertEqual((self.fake.rig.frequency, self.fake.rig.mode, self.fake.rig.passband),
                         (7074000, "PKTUSB", 3000))
        # The snapshot updates straight away, before any poll.
        self.assertEqual(self.client.state.frequency, 7074000)

    def test_refused_command_reports_failure_and_keeps_connection(self):
        results = []
        self.client.want("frequency")
        self.client.set_mode("BAD", 0, done=lambda ok, msg: results.append((ok, msg)))
        self.assertTrue(wait_for(lambda: results))
        self.assertFalse(results[0][0])
        self.assertIn("RPRT -1", results[0][1])
        self.assertTrue(self.client.state.connected)

    def test_refused_query_is_not_asked_again(self):
        self.fake.rig.ptt_readable = False
        self.client.want("frequency", "ptt")
        self.assertTrue(wait_for(lambda: self.client.state.frequency is not None))
        time.sleep(0.5)
        self.assertEqual(self.fake.rig.log.count("+t"), 1)
        self.assertIsNone(self.client.state.ptt)

    def test_ptt(self):
        self.client.want("ptt")
        self.assertTrue(wait_for(lambda: self.client.state.ptt is False))
        self.client.set_ptt(True)
        self.assertTrue(wait_for(lambda: self.fake.rig.ptt == 1))
        self.assertTrue(self.client.state.ptt)
        self.client.set_ptt(False)
        self.assertTrue(wait_for(lambda: self.fake.rig.ptt == 0))

    def test_hangs_up_when_no_key_needs_the_radio(self):
        self.client.want("frequency")
        self.assertTrue(wait_for(lambda: self.client.state.connected))
        self.client.unwant("frequency")
        self.fake.rig.log.clear()
        time.sleep(0.5)
        self.assertEqual(self.fake.rig.log, [])

    def test_wants_provider_controls_polling(self):
        visible = {"mode"}
        self.client.set_wants_provider(lambda: visible)
        self.assertTrue(wait_for(lambda: self.client.state.mode == "USB"))
        self.assertNotIn("+f", self.fake.rig.log)
        visible = set()  # the key was deleted or its page left the screen
        self.client.set_wants_provider(lambda: visible)
        time.sleep(0.4)
        self.fake.rig.log.clear()
        time.sleep(0.4)
        self.assertEqual(self.fake.rig.log, [])


class NoServerTests(unittest.TestCase):
    def test_commands_are_dropped_not_sent_late(self):
        port = free_port()
        client = rigctld.RigctldClient("127.0.0.1", port, poll_interval=0.1)
        client.start()
        try:
            results = []
            client.set_ptt(True, done=lambda ok, msg: results.append((ok, msg)))
            self.assertTrue(wait_for(lambda: results))
            self.assertFalse(results[0][0])
            self.assertFalse(client.state.connected)
            self.assertIn("Can't reach rigctld", client.state.error)

            # A server that appears later must not receive the old PTT-on.
            fake = FakeRigctld()
            try:
                client.configure("127.0.0.1", fake.port)
                client.want("frequency")
                self.assertTrue(wait_for(lambda: client.state.connected, timeout=8))
                time.sleep(0.3)
                self.assertNotIn("+T 1", fake.rig.log)
            finally:
                fake.close()
        finally:
            client.stop()


@unittest.skipUnless(shutil.which("rigctld"), "Hamlib's rigctld is not installed")
class DummyRigTests(unittest.TestCase):
    """The same client against a real rigctld running Hamlib's dummy rig (model 1)."""

    def setUp(self):
        self.port = free_port()
        self.proc = subprocess.Popen(["rigctld", "-m", "1", "-T", "127.0.0.1", "-t", str(self.port)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.client = rigctld.RigctldClient("127.0.0.1", self.port, poll_interval=0.1)
        self.client.start()

    def tearDown(self):
        self.client.stop()
        self.proc.terminate()
        self.proc.wait(timeout=5)

    def test_read_and_set(self):
        self.client.want("frequency", "mode")
        self.assertTrue(wait_for(lambda: self.client.state.frequency is not None, timeout=8))
        self.client.set_frequency(14074000)
        self.client.set_mode("PKTUSB", 3000)
        self.assertTrue(wait_for(lambda: self.client.state.mode == "PKTUSB"))
        time.sleep(0.3)
        self.assertEqual(self.client.state.frequency, 14074000)
        self.assertEqual(self.client.state.passband, 3000)


if __name__ == "__main__":
    unittest.main()
