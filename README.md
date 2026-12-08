# JBL Quantum 400 Game/Chat wheel driver for Linux

A userspace driver for the **game/chat balance wheel** of the JBL Quantum 400
headset. It reproduces what JBL Quantum Engine does on Windows: one wheel
fades either the Game or the Chat channel while the other channel stays at
its normal level.

No kernel module is required.

## Why this exists

The headset has two physical wheels:

* **Master volume** is handled in USB Audio hardware - Linux already sees it
  as a normal sink volume and it needs no driver.
* **Game/Chat balance** does *not* send `KEY_VOLUMEUP`/`KEY_VOLUMEDOWN`.
  It sends a vendor HID report on `hidraw`:

  ```
  report ID 0x10, 1 data byte: 0x00 .. 0x10   (17 positions, center 0x08)
  ```

In the `pro-audio` card profile the headset exposes **two native sinks**
(`hw:0,0` and `hw:0,1`) - the actual hardware Game and Chat channels. The
driver switches the card to that profile and controls those two sinks
directly. No virtual sinks and no loopback mixers are used, so there is no
extra attenuation of the other channel.

## Attenuation model (audio taper)

* Fading is done with the **hardware ALSA controls** `PCM,0` and `PCM,1`
  (`amixer -c Q400 set PCM,0 <level>`). The PipeWire/PulseAudio volume
  sliders stay at a fixed 100%, so **nothing changes on screen** - exactly
  like the Windows implementation.
* The taper is a cosine (equal-power) curve with a small dead zone at the
  center. With the defaults, the first two wheel clicks change nothing,
  and the level then goes roughly `0, -1, -2, -4, -7, -13, -50 dB`.
  `fade_min_db`, `fade_curve` and `dead_zone_percent` are configurable.

Mapping: `0x00` = Game muted / Chat normal, `0x08` = both normal,
`0x10` = Game normal / Chat muted (all directions configurable).

## Tested on

| Component | Version / detail |
| --- | --- |
| Headset | JBL Quantum 400, USB `0ecb:2039`, firmware 0.01 |
| OS | CachyOS Linux (Arch-based, rolling), x86_64 |
| Kernel | `7.3.6-1-cachyos` |
| Audio | PipeWire `1.6.11` with `pipewire-pulse` (PulseAudio protocol 35) |
| Session manager | WirePlumber (ALSA rules supported) |
| Python | `3.14.10` (uses only the standard library) |
| Services | `systemd --user`, KDE Wayland session |
| Apps used during testing | `legcord` (Discord client), `deadlock.exe` (Wine), Firefox |
| ALSA card id | `Q400` (card 0), controls `PCM,0` / `PCM,1`, range 0..55 (1 unit = 1 dB, 50 = 0 dB) |

The USB HID report layout was captured with `tools/capture_hidraw.py` on this
exact device. Other headsets will need their own report ID/byte verified.

## Requirements

* PipeWire with `pipewire-pulse`, WirePlumber, `pactl`, `amixer`, Python 3.11+
  (for `tomllib`).
* The user must be in the `audio` group (the udev rule uses it for hidraw
  access).

## Installation

```bash
git clone https://github.com/TwarcrafT/jbl-quantum-400-linux.git
cd jbl-quantum-400-linux
./install.sh
```

The installer:

1. installs `/etc/udev/rules.d/99-jbl-quantum-400.rules` (needs sudo once)
   and triggers an `add` event, so **no replugging is needed**;
2. installs a WirePlumber rule so the sinks show up as `JBL Game` and
   `JBL Chat` instead of `Quantum 400 Pro`;
3. installs and starts the `jbl400-driver.service` user service.

## Verification

```bash
systemctl --user status jbl400-driver.service
journalctl --user -u jbl400-driver.service -f
pactl list short sinks | grep JBL
```

Turn the wheel; the log should show e.g.:

```
[jbl400] balance +12 -> Game 0 dB, Chat -1 dB (UI unchanged)
[jbl400] balance +50 -> Game 0 dB, Chat -12 dB (UI unchanged)
[jbl400] balance +100 -> Game 0 dB, Chat -50 dB (UI unchanged)
```

`pactl get-sink-volume` for both sinks should keep showing 100%.

## Configuration

Edit `config.toml`, then `systemctl --user restart jbl400-driver.service`.

| Option | Meaning |
| --- | --- |
| `driver.master_volume_percent` | Fixed value of the system sliders (100). |
| `driver.fade_min_db` | Attenuation at the extreme position (-50 dB). |
| `driver.fade_curve` | `audio` (cosine, recommended), `quadratic` or `linear`. |
| `driver.dead_zone_percent` | Dead zone around the center (12% ~ one click). |
| `driver.invert_wheel` | Reverse wheel direction. |
| `driver.swap_channels` | Swap `pro-output-0` / `pro-output-1`. |
| `driver.hid_device` | hidraw path (empty = auto). |
| `driver.route_apps` | Automatically move streams to the right channel. |
| `apps.chat`, `apps.game` | `application.name` substrings for routing. |
| `apps.unmatched_to_game` | Where unmatched streams go. |

The channel order in `[[channel]]` matters: first = Game, second = Chat.
Wheel position is saved in `~/.local/state/jbl400-driver/balance`.

## Usage

1. Set the game to `JBL Game` (`pro-output-0`) or let the daemon move it.
2. Set Discord to `JBL Chat` (`pro-output-1`) or let the daemon move it.
3. Turn the balance wheel to fade one channel; the other stays untouched.
4. Use the master wheel for overall volume (hardware, no driver involved).

## Troubleshooting

* **No HID access** - check `ls -l /dev/hidraw0` (`root audio`, `rw-rw----`)
  and `id -nG` (must include `audio`). Re-run `./install.sh`.
* **Direction reversed** - `invert_wheel = true`.
* **Game and chat swapped** - `swap_channels = true`.
* **Too aggressive / too gentle** - tune `fade_min_db` and `dead_zone_percent`.
* **Sinks are not renamed** - WirePlumber config was not loaded; the
  installer restarts it. Check `~/.config/wireplumber/wireplumber.conf.d/`.
* **Headset unplugged at startup** - the daemon retries HID and sinks every
  2 seconds.

## Debugging tools

```bash
sudo python3 tools/capture_hidraw.py   # raw 0x10 reports from both wheels
python3 tools/dump_events.py           # EV_KEY events (Consumer Control)
python3 tools/capture_range.py         # EV_KEY min/max over 7 seconds
```

To adapt this to another headset, capture its reports first and change
`REPORT_BALANCE`, `RAW_MIN/RAW_CENTER/RAW_MAX`, the card id and the sink
names accordingly.

## Files

* `jbl400_driver.py` - the daemon
* `config.toml` - configuration
* `99-jbl-quantum-400.rules` - udev rule
* `jbl400-driver.service` - systemd user service
* `jbl400-wireplumber-names.conf` - friendly sink names
* `install.sh` - installer
* `tools/` - HID diagnostics
* `README.pl.md` - Polish documentation

## License

MIT - see [LICENSE](LICENSE).
