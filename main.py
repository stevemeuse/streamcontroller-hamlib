"""Hamlib for StreamController: control a radio through rigctld from a Stream Deck.

The plugin owns one RigctldClient shared by all its keys (see rigctld.py). Settings
(rigctld host, port, poll interval) are under Settings > Plugins > Hamlib.
"""

from __future__ import annotations

import os
import weakref

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from src.backend.DeckManagement.InputIdentifier import Input  # noqa: E402
from src.backend.PluginManager.ActionHolder import ActionHolder  # noqa: E402
from src.backend.PluginManager.ActionInputSupport import ActionInputSupport  # noqa: E402
from src.backend.PluginManager.PluginBase import PluginBase  # noqa: E402

from .actions.frequency import FrequencyDisplay  # noqa: E402
from .actions.mode import ModeKey  # noqa: E402
from .actions.preset import FrequencyPreset  # noqa: E402
from .actions.ptt import PttKey  # noqa: E402
from .rigctld import DEFAULT_HOST, DEFAULT_POLL_INTERVAL, DEFAULT_PORT, RigctldClient, RigState  # noqa: E402

VERSION = "0.0.1"
GITHUB = "https://github.com/stevemeuse/streamcontroller-hamlib"
APP_VERSION = "1.5.0-beta.16"  # the StreamController version this was developed and tested on

KEY_ONLY = {
    Input.Key: ActionInputSupport.SUPPORTED,
    Input.Dial: ActionInputSupport.UNSUPPORTED,
    Input.Touchscreen: ActionInputSupport.UNSUPPORTED,
}


class HamlibPlugin(PluginBase):
    def __init__(self):
        super().__init__(use_legacy_locale=False)

        settings = self.get_settings()
        self.client = RigctldClient(
            host=settings.get("host", DEFAULT_HOST),
            port=_int(settings.get("port"), DEFAULT_PORT),
            poll_interval=_float(settings.get("poll_interval"), DEFAULT_POLL_INTERVAL),
        )
        # Keys register themselves; the client polls only what visible keys need.
        self._keys: weakref.WeakSet = weakref.WeakSet()
        self.client.set_wants_provider(self._visible_wants)
        self.client.add_listener(self._on_state)
        self.client.start()
        self._status_row = None

        for core, suffix, name_key, description, icon in [
            (FrequencyDisplay, "Frequency", "actions.frequency.name",
             "Shows the radio's VFO frequency and mode.", "frequency.svg"),
            (FrequencyPreset, "Preset", "actions.preset.name",
             "Tunes to a set frequency, optionally with a mode. Lit while the radio is there.", "preset.svg"),
            (ModeKey, "Mode", "actions.mode.name",
             "Sets the radio's mode. Lit while the radio is in that mode.", "mode.svg"),
            (PttKey, "PTT", "actions.ptt.name",
             "Transmits while held (or toggles). Red while the radio is transmitting.", "ptt.svg"),
        ]:
            self.add_action_holder(ActionHolder(
                plugin_base=self,
                action_core=core,
                action_id_suffix=suffix,
                action_name=self.locale_manager.get(name_key),
                description=description,
                requirements="Hamlib's rigctld running and reachable (Settings > Plugins > Hamlib).",
                icon=Gtk.Picture.new_for_filename(os.path.join(self.PATH, "assets", icon)),
                action_support=KEY_ONLY,
            ))

        self.register(
            plugin_name="Hamlib",
            github_repo=GITHUB,
            plugin_version=VERSION,
            app_version=APP_VERSION,
        )

    # ---- keys ------------------------------------------------------------------------

    def register_key(self, key) -> None:
        self._keys.add(key)

    def _visible_wants(self) -> set[str]:
        wants: set[str] = set()
        for key in list(self._keys):
            try:
                if key.get_is_present():
                    wants |= key.wants()
            except Exception:
                continue  # a key half torn down by a page change: skip it this cycle
        return wants

    # ---- settings page ---------------------------------------------------------------

    def get_settings_area(self):
        settings = self.get_settings()
        group = Adw.PreferencesGroup(title=self.locale_manager.get("settings.title"),
                                     description=self.locale_manager.get("settings.description"))

        self._host_row = Adw.EntryRow(title=self.locale_manager.get("settings.host"))
        self._host_row.set_text(str(settings.get("host", DEFAULT_HOST)))
        self._port_row = Adw.EntryRow(title=self.locale_manager.get("settings.port"))
        self._port_row.set_text(str(settings.get("port", DEFAULT_PORT)))
        self._poll_row = Adw.EntryRow(title=self.locale_manager.get("settings.poll_interval"))
        self._poll_row.set_text(str(settings.get("poll_interval", DEFAULT_POLL_INTERVAL)))
        self._status_row = Adw.ActionRow(title=self.locale_manager.get("settings.status"))

        for row in (self._host_row, self._port_row, self._poll_row):
            row.set_show_apply_button(True)
            row.connect("apply", self._on_settings_applied)
            group.add(row)
        group.add(self._status_row)
        self._show_status(self.client.state)
        return group

    def _on_settings_applied(self, *_):
        settings = self.get_settings()
        settings["host"] = self._host_row.get_text().strip() or DEFAULT_HOST
        settings["port"] = _int(self._port_row.get_text(), DEFAULT_PORT)
        settings["poll_interval"] = _float(self._poll_row.get_text(), DEFAULT_POLL_INTERVAL)
        self.set_settings(settings)
        self.client.configure(settings["host"], settings["port"], settings["poll_interval"])
        self._show_status(self.client.state)

    def _on_state(self, state: RigState) -> None:
        # Called on the client thread: hand over to GTK's thread for the settings page.
        if self._status_row is not None:
            GLib.idle_add(self._show_status, state)

    def _show_status(self, state: RigState) -> bool:
        row = self._status_row
        if row is None:
            return False
        if state.connected:
            row.set_subtitle(f"{self.locale_manager.get('settings.connected')} {self.client.address}")
        elif state.error:
            row.set_subtitle(state.error)
        else:
            row.set_subtitle(self.locale_manager.get("settings.idle"))
        return False  # run once (GLib.idle_add)


def _int(value, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _float(value, default: float) -> float:
    try:
        return max(0.2, float(str(value).strip()))
    except (TypeError, ValueError):
        return default
