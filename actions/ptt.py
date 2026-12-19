"""PTT key: transmit while held (default) or toggle; red while the radio is transmitting.

Safety rules, because this key keys a transmitter:

- Momentary is the default: release the key and the radio goes back to receive.
- In toggle mode a TX timeout (default 120 s, 0 turns it off) sends PTT off if this key
  turned TX on and nobody has turned it off since.
- A press while rigctld is unreachable is dropped, never sent later (see rigctld.py).
- Whatever the key thinks, the red background follows what the radio reports (when the
  radio can report PTT), so a stuck transmitter is visible.
"""

from __future__ import annotations

import time

from GtkHelper.ComboRow import SimpleComboRowItem
from GtkHelper.GenerativeUI.ComboRow import ComboRow
from GtkHelper.GenerativeUI.EntryRow import EntryRow
from src.backend.DeckManagement.InputIdentifier import Input
from src.backend.PluginManager.EventAssigner import EventAssigner

from ..rigctld import RigState
from .base import TX_COLOR, HamlibKey

DEFAULT_TIMEOUT = "120"  # seconds; toggle mode only


class PttKey(HamlibKey):
    WANTS = frozenset({"ptt"})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._keyed_at: float | None = None  # when this key last turned TX on
        self.add_event_assigner(EventAssigner(
            id="ptt_press",
            ui_label="actions.ptt.press",
            default_event=Input.Key.Events.DOWN,
            callback=self.on_press,
        ))
        self.add_event_assigner(EventAssigner(
            id="ptt_release",
            ui_label="actions.ptt.release",
            default_event=Input.Key.Events.UP,
            callback=self.on_release,
        ))

    # ---- settings ----------------------------------------------------------------

    def toggle(self) -> bool:
        return self.setting("behaviour", "momentary") == "toggle"

    def timeout(self) -> float:
        try:
            return max(0.0, float(self.setting("timeout", DEFAULT_TIMEOUT) or 0))
        except ValueError:
            return float(DEFAULT_TIMEOUT)

    def get_config_rows(self):
        if self.generative_ui_objects:
            return []
        ComboRow(action_core=self, var_name="behaviour", default_value="momentary",
                 items=[SimpleComboRowItem("momentary", self.get_translation("actions.ptt.momentary",
                                                                             "Transmit while held")),
                        SimpleComboRowItem("toggle", self.get_translation("actions.ptt.toggle",
                                                                          "Press on, press off"))],
                 title="actions.ptt.behaviour")
        EntryRow(action_core=self, var_name="timeout", default_value=DEFAULT_TIMEOUT,
                 title="actions.ptt.timeout")
        return []

    # ---- behaviour -----------------------------------------------------------------

    def transmitting(self) -> bool:
        """What the radio says, or failing that what this key last asked for."""
        ptt = self.client.state.ptt
        return ptt if ptt is not None else self._keyed_at is not None

    def key_tx(self, on: bool) -> None:
        self._keyed_at = time.monotonic() if on else None
        self.client.set_ptt(on, done=self._ptt_done)

    def _ptt_done(self, ok: bool, message: str) -> None:
        if not ok:
            self._keyed_at = None  # it didn't key: don't time out a TX that never happened
        self.command_done(ok, message)

    def on_press(self, *_):
        if self.toggle():
            self.key_tx(not self.transmitting())
        else:
            self.key_tx(True)

    def on_release(self, *_):
        if not self.toggle():
            self.key_tx(False)

    def on_tick(self):
        if self._keyed_at is not None and self.toggle() and self.timeout() > 0:
            if time.monotonic() - self._keyed_at > self.timeout():
                self.key_tx(False)
        super().on_tick()

    def view(self, state: RigState) -> dict:
        offline = self.offline_view(state, "PTT")
        if offline:
            return offline
        tx = state.ptt if state.ptt is not None else self._keyed_at is not None
        return {
            "center": "TX" if tx else "PTT",
            "center_size": 18,
            "bottom": "toggle" if self.toggle() else "",
            "bottom_size": 10,
            "background": TX_COLOR if tx else None,
        }
