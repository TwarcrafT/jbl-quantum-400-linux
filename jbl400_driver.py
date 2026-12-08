#!/usr/bin/env python3
"""JBL Quantum 400 Game/Chat wheel driver (userspace, no kernel module).

The balance wheel does not emit VOL_UP/DOWN keys. It sends a vendor HID
report through hidraw: ID 0x10 with one data byte, 0x00..0x10 (17 positions,
center = 0x08). The master volume wheel is handled in hardware by USB Audio.

In the "pro-audio" profile the card exposes two native sinks (hw:0,0 and
hw:0,1) - the hardware Game and Chat channels. This daemon switches the card
to that profile and controls those sinks directly, without virtual mixers or
loopbacks (which caused extra attenuation).
"""

from __future__ import annotations

import argparse
import math
import os
import re
import select
import signal
import subprocess
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

HID_BY_ID = "/dev/input/by-id/usb-JBL_Quantum_400-if05-hidraw"
CARD = "alsa_card.usb-JBL_Quantum_400-00"
CARD_ALSA = "Q400"
PRO_PROFILE = "pro-audio"
STATE_PATH = Path.home() / ".local/state/jbl400-driver/balance"

REPORT_BALANCE = 0x10
RAW_MIN, RAW_CENTER, RAW_MAX = 0, 8, 16

_verbose = False


def log(msg: str, *, verbose: bool = False) -> None:
    if verbose or _verbose:
        print(f"[jbl400] {msg}", flush=True)


class PactlError(RuntimeError):
    pass


def pactl(*args: str, check: bool = True) -> str:
    proc = subprocess.run(
        ["pactl", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    if check and proc.returncode != 0:
        raise PactlError(f"pactl {' '.join(args)}: {proc.stderr.strip()}")
    return proc.stdout


# --------------------------------------------------------------------------- #
# config
# --------------------------------------------------------------------------- #


@dataclass
class Channel:
    name: str
    description: str


@dataclass
class Config:
    channels: list[Channel]
    master_volume_percent: int = 100
    fade_min_db: int = -50
    fade_curve: str = "audio"
    dead_zone_percent: int = 12
    invert_wheel: bool = False
    swap_channels: bool = False
    hid_device: str = ""
    route_apps: bool = True
    chat_apps: list[str] = field(default_factory=list)
    game_apps: list[str] = field(default_factory=list)
    unmatched_to_game: bool = True
    poll_interval: float = 0.5


def load_config(path: Path) -> Config:
    with path.open("rb") as fh:
        raw = tomllib.load(fh)

    drv = raw.get("driver", {})
    channels = [
        Channel(name=c["name"], description=c.get("description", c["name"]))
        for c in raw.get("channel", [])
    ]
    if len(channels) != 2:
        raise ValueError("config.toml needs exactly two [[channel]] sections")

    apps = raw.get("apps", {})
    return Config(
        channels=channels,
        master_volume_percent=int(drv.get("master_volume_percent", 100)),
        fade_min_db=int(drv.get("fade_min_db", -50)),
        fade_curve=str(drv.get("fade_curve", "audio")).lower(),
        dead_zone_percent=int(drv.get("dead_zone_percent", 12)),
        invert_wheel=bool(drv.get("invert_wheel", False)),
        swap_channels=bool(drv.get("swap_channels", False)),
        hid_device=str(drv.get("hid_device", "")),
        route_apps=bool(drv.get("route_apps", True)),
        chat_apps=[str(x) for x in apps.get("chat", [])],
        game_apps=[str(x) for x in apps.get("game", [])],
        unmatched_to_game=bool(apps.get("unmatched_to_game", True)),
        poll_interval=float(drv.get("poll_interval", 0.5)),
    )


# --------------------------------------------------------------------------- #
# PulseAudio / PipeWire
# --------------------------------------------------------------------------- #


def sinks() -> dict[str, int]:
    result: dict[str, int] = {}
    for line in pactl("list", "short", "sinks").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            result[parts[1]] = int(parts[0])
    return result


def card_profile() -> str:
    text = pactl("list", "cards")
    for block in re.split(r"\n(?=Card #)", text):
        if re.search(rf"^\s+Name: {re.escape(CARD)}$", block, re.M):
            m = re.search(r"^\s+Active Profile:\s+(.+)$", block, re.M)
            return m.group(1).strip() if m else ""
    return ""


def set_card_profile(profile: str) -> None:
    pactl("set-card-profile", CARD, profile)


def ensure_pro_audio() -> str:
    """Switch the card to pro-audio and return the previous profile."""
    previous = card_profile()
    if previous != PRO_PROFILE:
        log(f"card profile: {previous} -> {PRO_PROFILE}")
        set_card_profile(PRO_PROFILE)
        for _ in range(30):
            names = sinks()
            if any("JBL_Quantum_400" in n and "pro-output" in n for n in names):
                break
            time.sleep(0.1)
    return previous


def resolve_channel_sinks(cfg: Config) -> None:
    """Resolve configured channels to the real pro-audio sinks if needed."""
    available = sinks()
    pro = sorted(
        n for n in available if "JBL_Quantum_400" in n and "pro-output" in n
    )
    if not pro:
        raise RuntimeError(
            "no JBL pro-audio sinks found - check the card profile (pactl list cards)"
        )
    for idx, ch in enumerate(cfg.channels):
        if ch.name not in available and idx < len(pro):
            log(f"channel {ch.description}: {ch.name} -> {pro[idx]}", verbose=True)
            ch.name = pro[idx]
    missing = [ch.name for ch in cfg.channels if ch.name not in sinks()]
    if missing:
        raise RuntimeError(f"missing sink: {', '.join(missing)}")


@dataclass
class SinkInput:
    index: int
    sink: str
    app: str
    media: str


def sink_inputs() -> list[SinkInput]:
    result: list[SinkInput] = []
    for block in re.split(r"\n(?=Sink Input #)", pactl("list", "sink-inputs")):
        m = re.search(r"Sink Input #(\d+)", block)
        if not m:
            continue
        sink = re.search(r"^\s+Sink:\s+(\S+)", block, re.M)
        app = re.search(r'application\.name = "([^"]*)"', block)
        media = re.search(r'media\.name = "([^"]*)"', block)
        result.append(
            SinkInput(
                index=int(m.group(1)),
                sink=sink.group(1) if sink else "",
                app=app.group(1) if app else "",
                media=media.group(1) if media else "",
            )
        )
    return result


def route_streams(cfg: Config) -> None:
    if not cfg.route_apps:
        return
    sink_map = sinks()
    by_index = {str(v): k for k, v in sink_map.items()}
    virtual = {c.name for c in cfg.channels}
    for stream in sink_inputs():
        name = (
            stream.sink if not stream.sink.isdigit() else by_index.get(stream.sink, "")
        )
        if name in virtual:
            continue
        app = stream.app.lower()
        target = ""
        for pattern in cfg.chat_apps:
            if pattern.lower() in app:
                target = cfg.channels[1].name
                break
        if not target:
            for pattern in cfg.game_apps:
                if pattern.lower() in app:
                    target = cfg.channels[0].name
                    break
        if not target and cfg.unmatched_to_game:
            target = cfg.channels[0].name
        if target and name != target:
            log(f"routing '{stream.app or stream.media}' -> {target}", verbose=True)
            pactl("move-sink-input", str(stream.index), target, check=False)


# --------------------------------------------------------------------------- #
# balance
# --------------------------------------------------------------------------- #


def load_balance() -> int:
    try:
        value = int(STATE_PATH.read_text().strip())
    except (OSError, ValueError):
        return 0
    return max(-100, min(100, value))


def save_balance(value: int) -> None:
    try:
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(f"{value}\n")
    except OSError as exc:
        log(f"cannot save balance: {exc}", verbose=True)


def alsa_index(channel_name: str) -> int:
    match = re.search(r"pro-output-(\d+)", channel_name)
    return int(match.group(1)) if match else 0


def hardware_db(fade_percent: int, cfg: Config) -> int:
    """Audio taper: flat at center, gentle first, strong near the end.

    The cosine (equal-power) curve has zero slope at 0, so the first wheel
    clicks barely change the level. dead_zone_percent adds one more click
    with no change at all.
    """
    x = max(0, min(100, fade_percent)) / 100.0
    dead = max(0, min(90, cfg.dead_zone_percent)) / 100.0
    t = max(0.0, min(1.0, (x - dead) / (1.0 - dead)))
    if cfg.fade_curve == "linear":
        db = cfg.fade_min_db * t
    elif cfg.fade_curve == "quadratic":
        db = cfg.fade_min_db * t * t
    else:  # audio / cosine taper
        amplitude = math.cos(t * math.pi / 2.0)
        db = 20.0 * math.log10(max(amplitude, 0.00316))
    return round(max(cfg.fade_min_db, min(0, db)))


def set_hardware_gain(cfg: Config, channel: Channel, fade_percent: int) -> int:
    """Change the hardware ALSA control - the system slider stays untouched."""
    db = hardware_db(fade_percent, cfg)
    index = max(0, min(55, 50 + db))  # ALSA: 50 = 0 dB, 1 jednostka = 1 dB
    try:
        subprocess.run(
            [
                "amixer", "-c", CARD_ALSA, "set",
                f"PCM,{alsa_index(channel.name)}", str(index),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError as exc:
        log(f"amixer failed: {exc}", verbose=True)
    return db


def init_ui_sinks(cfg: Config) -> None:
    """Keep the system sliders at a fixed level (like JBL Quantum Engine)."""
    level = f"{max(0, min(100, cfg.master_volume_percent))}%"
    for channel in cfg.channels:
        pactl("set-sink-volume", channel.name, level, check=False)
        pactl("set-sink-mute", channel.name, "0", check=False)


def apply_balance(cfg: Config, balance: int) -> None:
    """balance > 0 -> Chat wyciszany, balance < 0 -> Game wyciszany."""
    game_db = set_hardware_gain(cfg, cfg.channels[0], max(0, -balance))
    chat_db = set_hardware_gain(cfg, cfg.channels[1], max(0, balance))
    log(f"balance {balance:+d} -> Game {game_db} dB, Chat {chat_db} dB (UI unchanged)")


def raw_to_balance(raw: int, invert: bool) -> int:
    if not RAW_MIN <= raw <= RAW_MAX:
        raise ValueError(f"raw wheel value {raw} out of range")
    if invert:
        raw = RAW_MIN + RAW_MAX - raw
    return round((raw - RAW_CENTER) * 100 / (RAW_MAX - RAW_CENTER))


def raw_values(data: bytes) -> list[int]:
    values: list[int] = []
    i = 0
    while i < len(data) - 1:
        if data[i] == REPORT_BALANCE and RAW_MIN <= data[i + 1] <= RAW_MAX:
            values.append(data[i + 1])
            i += 2
            continue
        i += 1
    return values


# --------------------------------------------------------------------------- #
# HID raw
# --------------------------------------------------------------------------- #


def find_hid_device(cfg: Config) -> str:
    if cfg.hid_device:
        return cfg.hid_device
    if os.path.exists(HID_BY_ID):
        return HID_BY_ID
    matches = sorted(set(Path("/dev/input/by-id").glob("*JBL_Quantum_400*hidraw")))
    if matches:
        return str(matches[0])
    raise FileNotFoundError("JBL Quantum 400 hidraw device not found")


def open_hid(path: str) -> int:
    return os.open(path, os.O_RDONLY | os.O_NONBLOCK)


# --------------------------------------------------------------------------- #
# main loop
# --------------------------------------------------------------------------- #


def run(cfg: Config, no_hid: bool = False) -> int:
    previous_profile = ensure_pro_audio()
    resolve_channel_sinks(cfg)
    if cfg.swap_channels:
        cfg.channels[0], cfg.channels[1] = cfg.channels[1], cfg.channels[0]
        log("channels swapped (swap_channels = true)", verbose=True)
    log(f"Game: {cfg.channels[0].name}")
    log(f"Chat: {cfg.channels[1].name}")
    time.sleep(0.2)
    route_streams(cfg)
    init_ui_sinks(cfg)
    apply_balance(cfg, load_balance())

    fd = -1
    next_hid_try = time.monotonic()
    buffer = b""
    if no_hid:
        log("HID disabled (--no-hid)")

    last_route = time.monotonic()
    stopping = False

    def stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        while not stopping:
            now = time.monotonic()
            if fd < 0 and not no_hid and now >= next_hid_try:
                try:
                    path = find_hid_device(cfg)
                    fd = open_hid(path)
                    buffer = b""
                    log(f"listening on {path}")
                except OSError as exc:
                    log(f"HID unavailable: {exc}; retrying in 2 s", verbose=True)
                    next_hid_try = now + 2.0

            readable, _, _ = select.select(
                [fd] if fd >= 0 else [], [], [], cfg.poll_interval
            )
            if readable:
                try:
                    data = os.read(fd, 4096)
                except BlockingIOError:
                    data = b""
                buffer += data
                for raw in raw_values(buffer):
                    balance = raw_to_balance(raw, cfg.invert_wheel)
                    save_balance(balance)
                    apply_balance(cfg, balance)
                buffer = b""

            now = time.monotonic()
            if now - last_route >= max(cfg.poll_interval, 0.5):
                route_streams(cfg)
                last_route = now
    finally:
        if fd >= 0:
            os.close(fd)
        if previous_profile and previous_profile != PRO_PROFILE:
            log(f"restoring card profile {previous_profile}", verbose=True)
            set_card_profile(previous_profile)
        log("stopped")
    return 0


def main() -> int:
    global _verbose
    parser = argparse.ArgumentParser(description=__doc__)
    default_config = Path(__file__).with_name("config.toml")
    parser.add_argument("--config", type=Path, default=default_config)
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--no-hid", action="store_true")
    args = parser.parse_args()

    _verbose = args.verbose
    try:
        cfg = load_config(args.config)
    except Exception as exc:
        print(f"[jbl400] config error: {exc}", file=sys.stderr)
        return 2

    try:
        return run(cfg, no_hid=args.no_hid)
    except (PactlError, RuntimeError, OSError, ValueError) as exc:
        print(f"[jbl400] error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
