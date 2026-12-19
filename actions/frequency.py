"""Frequency display key: the VFO frequency and mode, read-only."""

from __future__ import annotations

from ..formatting import format_khz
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
        # MHz to 1 kHz ("50.313"): steady, and only redrawn when the kHz digit changes.
        # The base class shrinks it to fit the key, so it never scrolls.
        return {
            "top": "MHz",
            "top_color": DIM_TEXT_COLOR,
            "top_size": 10,
            "center": format_khz(state.frequency),
            "center_size": 20,
            "bottom": state.mode or "",
        }
