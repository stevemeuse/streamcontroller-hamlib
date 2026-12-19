# Hamlib for StreamController

Control your radio from a Stream Deck through [Hamlib](https://hamlib.github.io/)'s
`rigctld`, in [StreamController](https://github.com/StreamController/StreamController)
on Linux. Works with any radio Hamlib supports, and shares `rigctld` politely with
WSJT-X, loggers and other programs that use the same radio.

![Thumbnail](store/thumbnail.png)

## Features

| Key | What it does |
|---|---|
| **Frequency Display** | Shows the VFO frequency in MHz to 1 kHz (`14.074`) and the mode. Read-only. |
| **Frequency Preset** | Tunes to a set frequency, optionally with a mode and passband. Lit green while the radio is there. |
| **Mode** | Sets the mode (USB, LSB, CW, PKTUSB, ...) and optionally the passband. Lit green while the radio is in that mode. |
| **PTT** | Transmits while held, or press on / press off. Red while the radio is transmitting. |

## Install

Not in the StreamController store (yet). From source:

```sh
git clone https://github.com/stevemeuse/streamcontroller-hamlib.git
cd streamcontroller-hamlib
make install    # links this folder into StreamController's plugin folder
make restart    # restarts StreamController so it loads the plugin
```

`make install` assumes the Flatpak build of StreamController
(`~/.var/app/com.core447.StreamController/data/plugins/`). `make uninstall` removes the link.

You need `rigctld` running for your radio, for example for an Elecraft K3 on a USB serial
adapter:

```sh
rigctld -m 2029 -r /dev/ttyUSB0 -s 38400 -t 4532
```

(`rigctl -l` lists the model numbers.)

## Using it

1. **Settings > Plugins > Hamlib**: set the rigctld host and port (default
   `localhost:4532`) and the poll interval. Changes save as you type (a value shown in red
   isn't valid and isn't saved). The Status row shows whether the plugin is connected.
2. Add keys from the **Hamlib** group in the action list, then pick each key's settings
   in the panel on the right:
   - **Frequency Preset**: the frequency in kHz (`14074`, `7030.5`), a mode or *Keep
     current*, and a passband in Hz (blank for the radio's default).
   - **Mode**: the mode and passband.
   - **PTT**: *Transmit while held* (default) or *Press on, press off*, and a TX timeout
     for the toggle behaviour.

Keys whose radio is unreachable show **offline** in red. Labels shrink to fit the key
rather than scroll.

## How it talks to rigctld

- One TCP connection for all keys, in a background thread; keys never block
  StreamController.
- Only what visible keys need is polled: frequency, mode, PTT, each once per poll
  interval (1 s by default). With no Hamlib key on screen (another page, the
  screensaver, or none placed) the plugin hangs up and polls nothing.
- Extended protocol (`+f`, `+F 14074000`, ...). A query the radio refuses (such as
  `get_ptt` on a rig without PTT read-back) isn't asked again until the next reconnect.
- A press while `rigctld` can't be reached is dropped, not sent later.

### PTT safety

- *Transmit while held* is the default: releasing the key always sends PTT off.
- With *Press on, press off*, a TX timeout (default 120 s, 0 turns it off) sends PTT
  off if this key turned TX on and nothing has turned it off since.
- The key shows what the radio reports, so a transmitter left on by another program
  still shows red.
- PTT through rigctld uses whatever PTT method `rigctld` was started with (CAT by
  default; see `rigctld --ptt-type`).

## Building

Nothing to build: StreamController loads the Python source directly.

- `make thumbnail` re-renders `store/thumbnail.png` from `store/thumbnail.svg`, using
  StreamController's own Flatpak runtime (it has the SVG loader).
- `make logs` shows the plugin's recent lines from StreamController's log.

## Test

```sh
make test    # the rigctld client and formatting, without StreamController or a radio
make lint    # ruff
```

The client tests use a fake `rigctld`, plus Hamlib's real dummy rig (`rigctld -m 1`)
when `rigctld` is installed. Nothing in the tests talks to a real radio.

For a manual test without a radio, run `rigctld -m 1 -t 4632` and point the plugin at
port 4632.

## To do

- Tune up / down keys with a step setting
- Band keys (with per-band memory, as on the radio)
- VFO A/B and split
- Power and SWR read-outs
- Stream Deck+ dial for tuning

## Problems

Please report them as [GitHub issues](https://github.com/stevemeuse/streamcontroller-hamlib/issues).

## License

GNU GPL v3 or later; see [LICENSE](LICENSE).
