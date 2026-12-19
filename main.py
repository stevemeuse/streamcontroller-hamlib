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
from .formatting import parse_host, parse_poll_interval, parse_port  # noqa: E402
from .rigctld import DEFAULT_HOST, DEFAULT_POLL_INTERVAL, DEFAULT_PORT, RigctldClient, RigState  # noqa: E402

VERSION = "0.0.1"
GITHUB = "https://github.com/stevemeuse/streamcontroller-hamlib"
APP_VERSION = "1.5.0-beta.16"  # the StreamController version this was developed and tested on

SAVE_DELAY_MS = 1000  # settings page: save this long after the last keystroke

# Settings page rows: setting name -> parser returning the value, or None if not valid.
SETTING_PARSERS = {
    "host": parse_host,
    "port": parse_port,
    "poll_interval": parse_poll_interval,
}

KEY_ONLY = {
    Input.Key: ActionInputSupport.SUPPORTED,
    Input.Dial: ActionInputSupport.UNSUPPORTED,
    Input.Touchscreen: ActionInputSupport.UNSUPPORTED,
}


class HamlibPlugin(PluginBase):
    def __init__(self):
        super().__init__(use_legacy_locale=False)

        settings = self.get_settings()
        host, port, poll = _connection_settings(settings)
        self.client = RigctldClient(host=host, port=port, poll_interval=poll)
        # Keys register themselves; the client polls only what visible keys need.
        self._keys: weakref.WeakSet = weakref.WeakSet()
        self.client.set_wants_provider(self._visible_wants)
        self.client.add_listener(self._on_state)
        self.client.start()
        self._status_row = None
        self._pending_saves: dict[str, int] = {}  # setting name -> GLib timeout id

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

        # Each row saves itself SAVE_DELAY_MS after the last keystroke, on Enter, or when
        # it loses focus; there is no tick to press. Text that isn't valid yet is marked
        # in red and not saved (see formatting.parse_*).
        self._rows = {}
        for name, title, value in [
            ("host", "settings.host", settings.get("host", DEFAULT_HOST)),
            ("port", "settings.port", settings.get("port", DEFAULT_PORT)),
            ("poll_interval", "settings.poll_interval", settings.get("poll_interval", DEFAULT_POLL_INTERVAL)),
        ]:
            row = Adw.EntryRow(title=self.locale_manager.get(title))
            row.set_text(str(value))
            row.connect("changed", self._on_row_changed, name)
            row.connect("entry-activated", lambda _row, n=name: self._save_row(n))
            focus = Gtk.EventControllerFocus()
            focus.connect("leave", lambda _ctl, n=name: self._save_row(n))
            row.add_controller(focus)
            self._rows[name] = row
            group.add(row)

        self._status_row = Adw.ActionRow(title=self.locale_manager.get("settings.status"))
        group.add(self._status_row)
        self._show_status(self.client.state)
        return group

    def _on_row_changed(self, row, name: str) -> None:
        valid = SETTING_PARSERS[name](row.get_text()) is not None
        if valid:
            row.remove_css_class("error")
        else:
            row.add_css_class("error")
        # Restart the countdown: save once typing pauses, not on every keystroke.
        pending = self._pending_saves.pop(name, None)
        if pending:
            GLib.source_remove(pending)
        if valid:
            self._pending_saves[name] = GLib.timeout_add(SAVE_DELAY_MS, self._save_row, name)

    def _save_row(self, name: str) -> bool:
        pending = self._pending_saves.pop(name, None)
        if pending:
            GLib.source_remove(pending)
        row = self._rows.get(name)
        value = SETTING_PARSERS[name](row.get_text()) if row is not None else None
        settings = self.get_settings()
        if value is not None and settings.get(name) != value:
            settings[name] = value
            self.set_settings(settings)
            host, port, poll = _connection_settings(settings)
            self.client.configure(host, port, poll)
            self._show_status(self.client.state)
        return False  # run once (GLib.timeout_add)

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


def _connection_settings(settings: dict) -> tuple[str, int, float]:
    """Host, port and poll interval from saved settings, with defaults for bad values."""
    host = parse_host(settings.get("host", DEFAULT_HOST)) or DEFAULT_HOST
    port = parse_port(settings.get("port", DEFAULT_PORT)) or DEFAULT_PORT
    poll = parse_poll_interval(settings.get("poll_interval", DEFAULT_POLL_INTERVAL)) or DEFAULT_POLL_INTERVAL
    return host, port, poll
