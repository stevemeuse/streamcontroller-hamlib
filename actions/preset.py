"""Frequency preset key: jump to a frequency (and optionally a mode); lit while there."""

from __future__ import annotations

from GtkHelper.ComboRow import SimpleComboRowItem
from GtkHelper.GenerativeUI.ComboRow import ComboRow
from GtkHelper.GenerativeUI.EntryRow import EntryRow
from src.backend.DeckManagement.InputIdentifier import Input
from src.backend.PluginManager.EventAssigner import EventAssigner

from ..formatting import MODES, format_preset, near, parse_khz, parse_passband
from ..rigctld import RigState
from .base import ACTIVE_COLOR, HamlibKey

DEFAULT_KHZ = "14074"


class FrequencyPreset(HamlibKey):
    WANTS = frozenset({"frequency", "mode"})

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.add_event_assigner(EventAssigner(
            id="tune",
            ui_label="actions.preset.tune",
            default_event=Input.Key.Events.DOWN,
            callback=self.press,
        ))

    # ---- settings ----------------------------------------------------------------

    def frequency(self) -> int | None:
        return parse_khz(str(self.setting("frequency_khz", DEFAULT_KHZ)))

    def mode(self) -> str:
        return self.setting("mode", "") or ""

    def wants(self) -> frozenset[str]:
        # Only poll the mode if this key cares about it.
        return self.WANTS if self.mode() else frozenset({"frequency"})

    def get_config_rows(self):
        if self.generative_ui_objects:
            return []
        EntryRow(action_core=self, var_name="frequency_khz", default_value=DEFAULT_KHZ,
                 title="actions.preset.frequency", on_change=self._changed)
        ComboRow(action_core=self, var_name="mode", default_value="",
                 items=[SimpleComboRowItem("", self.get_translation("actions.keep_mode", "Keep current"))]
                 + [SimpleComboRowItem(m, m) for m in MODES],
                 title="actions.preset.mode", on_change=self._changed)
        EntryRow(action_core=self, var_name="passband", default_value="",
                 title="actions.passband", on_change=self._changed)
        return []

    def _changed(self, *_):
        self.render(force=True)

    # ---- behaviour -----------------------------------------------------------------

    def press(self, *_):
        hz = self.frequency()
        if hz is None:
            self.show_error(duration=2)
            return
        self.client.set_frequency(hz, done=self.command_done)
        if self.mode():
            self.client.set_mode(self.mode(), parse_passband(self.setting("passband", "")),
                                 done=self.command_done)

    def view(self, state: RigState) -> dict:
        hz = self.frequency()
        label = format_preset(hz) if hz else "?"
        offline = self.offline_view(state, label)
        if offline:
            return offline
        active = near(state.frequency, hz) and (not self.mode() or state.mode == self.mode())
        return {
            "center": label,
            "center_size": 16 if len(label) <= 7 else 13,
            "bottom": self.mode(),
            "background": ACTIVE_COLOR if active else None,
        }
