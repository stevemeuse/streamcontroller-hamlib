"""Mode key: set the radio's mode (and optionally passband); lit while in that mode."""

from __future__ import annotations

from GtkHelper.ComboRow import SimpleComboRowItem
from GtkHelper.GenerativeUI.ComboRow import ComboRow
from GtkHelper.GenerativeUI.EntryRow import EntryRow
from src.backend.DeckManagement.InputIdentifier import Input
from src.backend.PluginManager.EventAssigner import EventAssigner

from ..formatting import MODES, parse_passband
from ..rigctld import RigState
from .base import ACTIVE_COLOR, HamlibKey

DEFAULT_MODE = "USB"


class ModeKey(HamlibKey):
    WANTS = frozenset({"mode"})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_event_assigner(EventAssigner(
            id="set_mode",
            ui_label="actions.mode.set",
            default_event=Input.Key.Events.DOWN,
            callback=self.press,
        ))

    def mode(self) -> str:
        return self.setting("mode", DEFAULT_MODE) or DEFAULT_MODE

    def get_config_rows(self):
        if self.generative_ui_objects:
            return []
        ComboRow(action_core=self, var_name="mode", default_value=DEFAULT_MODE,
                 items=[SimpleComboRowItem(m, m) for m in MODES],
                 title="actions.mode.mode", on_change=self._changed)
        EntryRow(action_core=self, var_name="passband", default_value="",
                 title="actions.passband", on_change=self._changed)
        return []

    def _changed(self, *_):
        self.render(force=True)

    def press(self, *_):
        passband = parse_passband(self.setting("passband", ""))
        self.client.set_mode(self.mode(), passband, done=self.command_done)

    def view(self, state: RigState) -> dict:
        offline = self.offline_view(state, self.mode())
        if offline:
            return offline
        return {
            "center": self.mode(),
            "center_size": 16 if len(self.mode()) <= 4 else 13,
            "background": ACTIVE_COLOR if state.mode == self.mode() else None,
        }
