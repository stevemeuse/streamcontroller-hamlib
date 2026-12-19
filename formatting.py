"""Turning radio values into key text, and key settings into radio values.

No StreamController or GTK imports, so this is tested directly (tests/test_formatting.py).
"""

from __future__ import annotations

# Modes offered in the key settings. Hamlib accepts more; these are the common ones.
# "" means "leave the mode alone" for a frequency preset.
MODES = ["USB", "LSB", "CW", "CWR", "AM", "FM", "PKTUSB", "PKTLSB", "RTTY", "RTTYR", "PKTFM"]

# How close the radio must be to a preset for its key to light up, in Hz. Wide enough
# for a VFO that was nudged a little, narrow enough that adjacent FT8/FT4 spots differ.
PRESET_MATCH_HZ = 500


def format_mhz(hz: int | None) -> str:
    """14074000 -> "14.074.00", the way most radios show it (kHz grouping, 10 Hz).

    Below 1 MHz, e.g. 475 kHz, -> "0.475.00". None -> "—".
    """
    if hz is None:
        return "—"
    hz = int(round(hz / 10)) * 10
    mhz, rest = divmod(hz, 1_000_000)
    khz, sub = divmod(rest, 1000)
    return f"{mhz}.{khz:03d}.{sub // 10:02d}"


def format_preset(hz: int) -> str:
    """A short label for a preset key: 14074000 -> "14.074", 50313500 -> "50.3135"."""
    text = f"{hz / 1_000_000:.6f}".rstrip("0")
    whole, _, frac = text.partition(".")
    return f"{whole}.{frac.ljust(3, '0')}"


def parse_khz(text: str) -> int | None:
    """What a user types in the preset settings, in kHz, -> Hz. None if it isn't a number.

    Accepts "14074", "14074.5", "14,074.000" and a trailing "kHz". Rejects zero and
    anything above 100 GHz.
    """
    cleaned = text.strip().lower().removesuffix("khz").strip().replace(",", "").replace(" ", "")
    if not cleaned:
        return None
    try:
        khz = float(cleaned)
    except ValueError:
        return None
    hz = int(round(khz * 1000))
    if hz <= 0 or hz > 100_000_000_000:
        return None
    return hz


def parse_passband(text: str) -> int:
    """Passband in Hz from settings; blank or bad -> 0 (the rig's default for the mode)."""
    try:
        return max(0, int(float(str(text).strip() or 0)))
    except ValueError:
        return 0


def near(a: int | None, b: int | None, tolerance: int = PRESET_MATCH_HZ) -> bool:
    return a is not None and b is not None and abs(a - b) <= tolerance


# ---- plugin settings (Settings > Plugins > Hamlib) ---------------------------------
# Each returns the value to use, or None if the text isn't valid yet; the settings page
# then marks the row in red and saves nothing, so a half-typed port never reconnects
# the plugin somewhere wrong.

MIN_POLL_INTERVAL = 0.2  # seconds; faster than this would crowd a shared rigctld
MAX_POLL_INTERVAL = 60.0


def parse_host(text: str) -> str | None:
    """A host name or address: no spaces, not empty."""
    host = str(text).strip()
    if not host or any(c.isspace() for c in host):
        return None
    return host


def parse_port(text) -> int | None:
    """A TCP port, 1–65535."""
    try:
        port = int(str(text).strip())
    except ValueError:
        return None
    return port if 1 <= port <= 65535 else None


def parse_poll_interval(text) -> float | None:
    """Seconds between polls, 0.2–60."""
    try:
        seconds = float(str(text).strip())
    except ValueError:
        return None
    return seconds if MIN_POLL_INTERVAL <= seconds <= MAX_POLL_INTERVAL else None
