# JBL Quantum 400 Game/Chat Wheel Driver for Linux

Userspace daemon for the **Game/Chat balance wheel** on the **JBL Quantum 400** (`0ecb:2039`) headset. It reads raw HID reports from `hidraw` (report `0x10`, byte values `0x00`–`0x10`, center `0x08`) and fades one hardware channel while keeping the other at its normal level — without virtual sinks, loopbacks, or kernel modules.

## How It Works

- Switches the card to the `pro-audio` profile and uses native hardware sinks (`hw:0,0` and `hw:0,1`), renamed via WirePlumber to `JBL Game` and `JBL Chat`.
- Adjusts attenuation via ALSA mixer controls (`PCM,0` and `PCM,1` on card `Q400`), leaving PipeWire/PulseAudio sliders fixed at 100%.
- Uses a configurable cosine (equal-power) taper with a center dead zone instead of linear/UI volume changes.
- Master volume wheel works natively in hardware without the driver.

## Requirements

- PipeWire (`pipewire-pulse`), WirePlumber, `pactl`, `amixer`
- Python 3.11+ (standard library only)
- User in the `audio` group (`id -nG`)

## Installation

git clone https://github.com/TwarcrafT/jbl-quantum-400-linux.git
cd jbl-quantum-400-linux
./install.sh

`install.sh` installs the udev rule (`/etc/udev/rules.d/99-jbl-quantum-400.rules`), the WirePlumber sink-naming config, and enables the `jbl400-driver.service` user unit.

## Verification

systemctl --user status jbl400-driver.service
journalctl --user -u jbl400-driver.service -f
pactl list short sinks | grep JBL

Rotating the wheel should log dB changes on one channel while `pactl get-sink-volume` stays at `100%` for both sinks.

## Configuration

Edit `config.toml` and restart the service (`systemctl --user restart jbl400-driver.service`):

- **Curve & taper:** `fade_min_db`, `fade_curve` (`audio`, `quadratic`, `linear`), `dead_zone_percent`, `master_volume_percent`
- **Orientation & routing:** `invert_wheel`, `swap_channels`, `hid_device`, `route_apps`, `apps.chat`, `apps.game`, `apps.unmatched_to_game`

State is persisted in `~/.local/state/jbl400-driver/balance`.

## Troubleshooting

- **Permission denied on `hidraw`:** Verify `ls -l /dev/hidraw*` (`root:audio`, `rw-rw----`) and ensure your user is in the `audio` group, then re-run `./install.sh`.
- **Wrong direction or swapped channels:** Toggle `invert_wheel` or `swap_channels` in `config.toml`.
- **Sinks not renamed:** Check `~/.config/wireplumber/wireplumber.conf.d/` and restart WirePlumber.
- **Headset disconnected at boot:** The daemon retries device and sink lookup every 2 seconds.

## Diagnostics & Repository Layout

- `jbl400_driver.py` — daemon
- `config.toml` — configuration
- `install.sh` — setup script
- `99-jbl-quantum-400.rules`, `jbl400-wireplumber-names.conf`, `jbl400-driver.service` — system/user integration files
- `tools/` — HID/event capture scripts (`capture_hidraw.py`, `dump_events.py`, `capture_range.py`)

## License

MIT
