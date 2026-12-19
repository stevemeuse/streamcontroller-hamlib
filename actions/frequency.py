"""Frequency display key: the VFO frequency and mode, read-only."""

from __future__ import annotations

from ..formatting import format_mhz
from ..rigctld import RigState
from .base import DIM_TEXT_COLOR, HamlibKey


class FrequencyDisplay(HamlibKey):
    WANTS = frozenset({"frequency", "mode"})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.allow_event_configuration = False  # nothing happens on a press

    def view(self, state: RigState) -> dict:
        offline = self.offline_view(state, "—")
        if offline:
            return offline
        text = format_mhz(state.frequency)
        return {
            "top": "MHz",
            "top_color": DIM_TEXT_COLOR,
            "top_size": 10,
            "center": text,
            # "144.174.00" is ten characters; keep it inside a 72 px key.
            "center_size": 16 if len(text) <= 9 else 13,
            "bottom": state.mode or "",
        }
