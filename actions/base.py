"""The shared part of every Hamlib key.

Keys never talk to rigctld themselves. They read the plugin's RigctldClient snapshot on
each tick (StreamController ticks every key once a second) and queue commands on a
press. Redrawing happens only when what the key shows has changed, because every
redraw is a USB write to the deck.
"""

from __future__ import annotations

import threading

from src.backend.PluginManager.ActionCore import ActionCore

from ..rigctld import RigState

# Key colours (RGBA). Named by meaning, as in the README's "Keys" section.
TX_COLOR = [200, 30, 30, 255]  # transmitting
ACTIVE_COLOR = [20, 110, 60, 255]  # this preset / mode is what the radio is on now
CLEAR_COLOR = [0, 0, 0, 0]  # nothing to show: the page's own background shows through
OFFLINE_TEXT_COLOR = [255, 93, 93, 255]  # "offline" note when rigctld can't be reached
DIM_TEXT_COLOR = [200, 210, 220, 255]


class HamlibKey(ActionCore):
    """Base class: subclasses set WANTS and implement view() and, if pressable, press()."""

    # What this key needs polled while it's on screen: any of "frequency", "mode", "ptt".
    WANTS: frozenset[str] = frozenset()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.has_configuration = True
        self._shown = None  # the last view() result drawn, to skip identical redraws
        self._render_lock = threading.Lock()
        self.plugin_base.register_key(self)

    # ---- helpers for subclasses ----------------------------------------------------

    @property
    def client(self):
        return self.plugin_base.client

    def wants(self) -> frozenset[str]:
        """What to poll for this key right now. Subclasses may narrow it by settings."""
        return self.WANTS

    def setting(self, name: str, default=None):
        return self.get_settings().get(name, default)

    # ---- StreamController hooks ----------------------------------------------------

    def on_ready(self):
        self.render(force=True)

    def on_update(self):
        self.render(force=True)

    def on_tick(self):
        self.render()

    # ---- drawing -------------------------------------------------------------------

    def view(self, state: RigState) -> dict:
        """Return what to show: {"top", "center", "bottom", "background", "center_size", ...}.

        Missing keys mean empty text / clear background. Must be cheap and must not block:
        it runs on StreamController's shared tick thread.
        """
        raise NotImplementedError

    def render(self, force: bool = False) -> None:
        if not self.get_is_present():
            return
        with self._render_lock:
            shown = self.view(self.client.state)
            if not force and shown == self._shown:
                return
            self._shown = shown
            self.set_top_label(shown.get("top", ""), font_size=shown.get("top_size", 12),
                               color=shown.get("top_color"), update=False)
            self.set_center_label(shown.get("center", ""), font_size=shown.get("center_size", 16),
                                  color=shown.get("center_color"), update=False)
            self.set_bottom_label(shown.get("bottom", ""), font_size=shown.get("bottom_size", 12),
                                  color=shown.get("bottom_color"), update=False)
            self.set_background_color(shown.get("background") or CLEAR_COLOR, update=True)

    def offline_view(self, state: RigState, center: str) -> dict | None:
        """The view while rigctld isn't connected, or None when it is."""
        if state.connected:
            return None
        return {"center": center, "center_color": DIM_TEXT_COLOR,
                "bottom": "offline", "bottom_color": OFFLINE_TEXT_COLOR, "bottom_size": 11}

    def command_done(self, ok: bool, message: str) -> None:
        """Callback for client commands: flash the error marker if the radio said no.

        Called on the client's thread; the next tick redraws from the new state.
        """
        if not ok:
            try:
                self.show_error(duration=2)
            except Exception:
                pass
        self.render(force=True)
