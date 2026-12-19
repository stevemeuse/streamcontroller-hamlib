"""A small, thread-based client for Hamlib's rigctld.

This module has no StreamController or GTK imports, so it can be tested on its own
(see tests/test_rigctld.py). The plugin keeps one RigctldClient for all its keys.

Design notes:

- One background thread owns the TCP connection. Keys never touch the socket: they
  read a snapshot of the radio state (``client.state``) and queue commands
  (``set_frequency`` and friends). StreamController ticks every key once a second on a
  shared thread, so nothing in a key may block.
- rigctld is often shared with other programs (WSJT-X, a logger, a rig display), so
  the client is gentle: it only polls what some key has asked for (``want``), at a
  modest interval, and never polls at all while no key needs it.
- Commands use rigctld's extended protocol (``+`` prefix); every reply ends with an
  ``RPRT n`` line, where 0 means success.
- A query the radio refuses (for example ``get_ptt`` on a rig without PTT read-back,
  ``RPRT -11``) is dropped from the poll set until the next reconnect, rather than
  being asked again every cycle.
"""

from __future__ import annotations

import dataclasses
import logging
import queue
import socket
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)

DEFAULT_HOST = "localhost"
DEFAULT_PORT = 4532
DEFAULT_POLL_INTERVAL = 1.0  # seconds between polls of frequency / mode / PTT
COMMAND_TIMEOUT = 3.0  # seconds to wait for one reply before treating the link as dead
RETRY_MIN = 2.0  # first reconnect delay, seconds; doubles up to RETRY_MAX
RETRY_MAX = 30.0

# Hamlib error codes we treat specially (from rig.h).
RIG_ENIMPL = -4  # function not implemented
RIG_ENAVAIL = -11  # function not available for this rig
RIG_ENTARGET = -12  # VFO / target not available
REFUSED_CODES = {RIG_ENIMPL, RIG_ENAVAIL, RIG_ENTARGET}

# What a key can ask the client to poll, and the rigctld query for each.
POLL_QUERIES = {
    "frequency": "f",
    "mode": "m",
    "ptt": "t",
}


class RigctldError(Exception):
    """rigctld answered with a non-zero RPRT code."""

    def __init__(self, command: str, code: int):
        super().__init__(f"{command}: RPRT {code}")
        self.command = command
        self.code = code


@dataclasses.dataclass(frozen=True)
class RigState:
    """A snapshot of what we last heard from the radio. None means unknown."""

    connected: bool = False
    frequency: int | None = None  # Hz
    mode: str | None = None  # Hamlib mode name, e.g. "USB", "PKTUSB", "CW"
    passband: int | None = None  # Hz; 0 means the rig's default for the mode
    ptt: bool | None = None  # True while transmitting
    error: str = ""  # last connection or command problem, for the settings page


def parse_reply(lines: list[str]) -> dict[str, str]:
    """Turn an extended-protocol reply into {"Frequency": "14074000", ...}.

    The first line echoes the command ("get_freq:" or "set_freq: 14074000") and is
    skipped; the RPRT line is handled by the caller.
    """
    values = {}
    for line in lines[1:]:
        if line.startswith("RPRT"):
            break
        key, sep, value = line.partition(":")
        if sep:
            values[key.strip()] = value.strip()
    return values


def parse_rprt(line: str) -> int:
    """Return the code from an "RPRT n" line."""
    parts = line.split()
    if len(parts) != 2 or parts[0] != "RPRT":
        raise ValueError(f"not an RPRT line: {line!r}")
    try:
        return int(parts[1])
    except ValueError:
        raise ValueError(f"not an RPRT line: {line!r}") from None


class RigctldClient:
    """Keeps a connection to rigctld, polls what keys want, and sends their commands."""

    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 poll_interval: float = DEFAULT_POLL_INTERVAL):
        self._host = host
        self._port = port
        self._poll_interval = poll_interval

        self._lock = threading.Lock()
        self._state = RigState()
        self._wants: dict[str, int] = {}  # poll item -> number of keys that want it
        self._refused: set[str] = set()  # poll items the radio refused this connection

        self._commands: queue.Queue[tuple[str, Callable[[bool, str], None] | None]] = queue.Queue()
        self._wake = threading.Event()  # set to interrupt a sleep (new command, settings, stop)
        self._stop = threading.Event()
        self._reconfigure = threading.Event()
        self._thread: threading.Thread | None = None
        self._listeners: list[Callable[[RigState], None]] = []
        self._wants_provider: Callable[[], set[str]] | None = None

    # ---- public API (any thread) -------------------------------------------------

    @property
    def state(self) -> RigState:
        with self._lock:
            return self._state

    @property
    def address(self) -> str:
        return f"{self._host}:{self._port}"

    def start(self) -> None:
        """Start the background thread. It connects only once a key wants something."""
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="rigctld-client", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=COMMAND_TIMEOUT + 1)

    def configure(self, host: str, port: int, poll_interval: float | None = None) -> None:
        """Change the address (reconnects if it changed) or the poll interval."""
        if poll_interval is not None:
            self._poll_interval = max(0.2, poll_interval)
        if (host, port) != (self._host, self._port):
            self._host, self._port = host, port
            self._reconfigure.set()
        self._wake.set()

    def want(self, *items: str) -> None:
        """A key needs these items kept up to date ("frequency", "mode", "ptt")."""
        with self._lock:
            for item in items:
                self._wants[item] = self._wants.get(item, 0) + 1
        self._wake.set()

    def unwant(self, *items: str) -> None:
        """Undo a want() when a key goes away."""
        with self._lock:
            for item in items:
                n = self._wants.get(item, 0) - 1
                if n > 0:
                    self._wants[item] = n
                else:
                    self._wants.pop(item, None)

    def set_wants_provider(self, provider: Callable[[], set[str]] | None) -> None:
        """Ask provider() each cycle which items visible keys need, on top of want().

        The plugin uses this so that keys which have been deleted, are on another page
        or are hidden by the screensaver stop the polling without having to say so
        (StreamController doesn't reliably tell an action it was removed).
        """
        self._wants_provider = provider
        self._wake.set()

    def _current_wants(self) -> set[str]:
        with self._lock:
            wants = set(self._wants)
        if self._wants_provider is not None:
            try:
                wants |= set(self._wants_provider())
            except Exception:
                log.exception("rigctld wants provider failed")
        return wants

    def add_listener(self, callback: Callable[[RigState], None]) -> None:
        """Call callback(state) from the client thread whenever the state changes."""
        self._listeners.append(callback)

    def send(self, command: str, done: Callable[[bool, str], None] | None = None) -> None:
        """Queue a raw rigctld command, e.g. "F 14074000". done(ok, message) is optional.

        Commands are sent in order, ahead of the next poll. If rigctld can't be reached,
        queued commands are dropped and done(False, ...) is called, so nothing is ever
        sent to the radio long after the key was pressed (see _fail_queued).
        """
        self._commands.put((command.strip(), done))
        self._wake.set()

    def set_frequency(self, hz: int, done: Callable[[bool, str], None] | None = None) -> None:
        self.send(f"F {int(hz)}", done)

    def set_mode(self, mode: str, passband: int = 0, done: Callable[[bool, str], None] | None = None) -> None:
        """Set the mode; passband 0 keeps the rig's default width for that mode."""
        self.send(f"M {mode} {int(passband)}", done)

    def set_ptt(self, on: bool, done: Callable[[bool, str], None] | None = None) -> None:
        self.send(f"T {1 if on else 0}", done)

    # ---- the client thread -------------------------------------------------------

    def _run(self) -> None:
        retry = RETRY_MIN
        while not self._stop.is_set():
            if not self._needed():
                self._sleep(1.0)
                continue
            self._reconfigure.clear()
            try:
                sock = socket.create_connection((self._host, self._port), timeout=COMMAND_TIMEOUT)
            except OSError as e:
                self._update(connected=False, error=f"Can't reach rigctld at {self.address}: {e}")
                self._fail_queued(f"not connected to rigctld at {self.address}")
                self._sleep(retry)
                retry = min(retry * 2, RETRY_MAX)
                continue

            retry = RETRY_MIN
            log.info("Connected to rigctld at %s", self.address)
            with self._lock:
                self._refused.clear()
            self._update(connected=True, error="")
            try:
                self._session(sock)
            except (OSError, ValueError, ConnectionError) as e:
                self._update(connected=False, ptt=None, error=f"Lost rigctld at {self.address}: {e}")
                log.warning("rigctld connection lost: %s", e)
            finally:
                sock.close()
            if not self._stop.is_set() and not self._reconfigure.is_set():
                self._sleep(RETRY_MIN)

        self._update(connected=False)

    def _session(self, sock: socket.socket) -> None:
        reader = sock.makefile("r", encoding="ascii", errors="replace", newline="\n")
        next_poll = 0.0
        while not self._stop.is_set() and not self._reconfigure.is_set():
            self._send_queued(sock, reader)
            now = time.monotonic()
            if now >= next_poll:
                if not self._needed():
                    return  # no key needs the radio any more: hang up politely
                self._poll(sock, reader)
                next_poll = time.monotonic() + self._poll_interval
            self._sleep(max(0.0, next_poll - time.monotonic()))

    def _needed(self) -> bool:
        return bool(self._current_wants()) or not self._commands.empty()

    def _send_queued(self, sock: socket.socket, reader) -> None:
        while True:
            try:
                command, done = self._commands.get_nowait()
            except queue.Empty:
                return
            try:
                self._transact(sock, reader, command)
            except RigctldError as e:
                log.warning("rigctld refused %r (RPRT %d)", command, e.code)
                self._notify(done, False, f"radio refused {command} (RPRT {e.code})")
                continue
            except (OSError, ValueError, ConnectionError) as e:
                self._notify(done, False, str(e))
                raise
            self._notify(done, True, "")
            self._apply_set(command)

    def _poll(self, sock: socket.socket, reader) -> None:
        wants = self._current_wants()
        with self._lock:
            items = [i for i in POLL_QUERIES if i in wants and i not in self._refused]
        changes: dict = {}
        for item in items:
            try:
                values = self._transact(sock, reader, POLL_QUERIES[item])
            except RigctldError as e:
                if e.code in REFUSED_CODES:
                    log.info("Radio doesn't support %s (RPRT %d); not asking again", item, e.code)
                    with self._lock:
                        self._refused.add(item)
                continue
            if item == "frequency" and "Frequency" in values:
                changes["frequency"] = int(float(values["Frequency"]))
            elif item == "mode":
                if "Mode" in values:
                    changes["mode"] = values["Mode"]
                if "Passband" in values:
                    changes["passband"] = int(values["Passband"])
            elif item == "ptt" and "PTT" in values:
                changes["ptt"] = values["PTT"] not in ("0", "")
        if changes:
            self._update(**changes)

    def _transact(self, sock: socket.socket, reader, command: str) -> dict[str, str]:
        """Send one command and read its reply. Raises RigctldError on RPRT != 0."""
        sock.sendall(f"+{command}\n".encode("ascii"))
        lines = []
        deadline = time.monotonic() + COMMAND_TIMEOUT
        while True:
            line = reader.readline()
            if line == "":
                raise ConnectionError("rigctld closed the connection")
            line = line.rstrip("\r\n")
            lines.append(line)
            if line.startswith("RPRT"):
                code = parse_rprt(line)
                if code != 0:
                    raise RigctldError(command, code)
                return parse_reply(lines)
            if time.monotonic() > deadline:
                raise TimeoutError(f"no RPRT from rigctld for {command!r}")

    def _apply_set(self, command: str) -> None:
        """Show a successful set straight away, without waiting for the next poll."""
        parts = command.split()
        try:
            if parts[0] == "F":
                self._update(frequency=int(float(parts[1])))
            elif parts[0] == "M":
                self._update(mode=parts[1], passband=int(parts[2]) if len(parts) > 2 else None)
            elif parts[0] == "T":
                self._update(ptt=parts[1] != "0")
        except (IndexError, ValueError):
            pass

    def _fail_queued(self, message: str) -> None:
        """Without a connection, drop queued commands rather than send them much later.

        A frequency change sent half a minute after the press would be a surprise, and a
        PTT-on sent late could key the transmitter when nobody is at the deck.
        """
        while True:
            try:
                command, done = self._commands.get_nowait()
            except queue.Empty:
                return
            self._notify(done, False, message)

    def _update(self, **changes) -> None:
        with self._lock:
            new = dataclasses.replace(self._state, **changes)
            if new == self._state:
                return
            self._state = new
        for callback in list(self._listeners):
            try:
                callback(new)
            except Exception:
                log.exception("rigctld state listener failed")

    @staticmethod
    def _notify(done, ok: bool, message: str) -> None:
        if done is None:
            return
        try:
            done(ok, message)
        except Exception:
            log.exception("rigctld command callback failed")

    def _sleep(self, seconds: float) -> None:
        self._wake.wait(seconds)
        self._wake.clear()
