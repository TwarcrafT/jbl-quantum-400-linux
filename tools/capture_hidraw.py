#!/usr/bin/env python3
"""Capture raw HID reports from both wheels (needs sudo).

Run:  sudo python3 tools/capture_hidraw.py
Turn the BALANCE wheel when prompted, then the MASTER wheel.
"""

import os
import select
import time

DEV = "/dev/hidraw0"  # usb-JBL_Quantum_400-if05-hidraw
WINDOW = 6


def capture(label: str, seconds: int) -> dict[int, list[bytes]]:
    print(f"\n===== {label}: turn it NOW ({seconds}s) =====", flush=True)
    fd = os.open(DEV, os.O_RDONLY | os.O_NONBLOCK)
    seen: dict[int, list[bytes]] = {}
    last: dict[int, bytes] = {}
    end = time.monotonic() + seconds
    try:
        while time.monotonic() < end:
            if not select.select([fd], [], [], 0.2)[0]:
                continue
            try:
                data = os.read(fd, 4096)
            except BlockingIOError:
                continue
            if not data:
                continue
            rid = data[0]
            if last.get(rid) != data:
                last[rid] = data
                seen.setdefault(rid, []).append(data)
                print(f"  id=0x{rid:02x} len={len(data)} hex={data.hex()}", flush=True)
    finally:
        os.close(fd)

    print(f"----- {label}: changes -----", flush=True)
    for rid, reports in seen.items():
        if len(reports) < 2:
            continue
        width = max(len(r) for r in reports)
        changed = []
        for i in range(width):
            values = {r[i] for r in reports if i < len(r)}
            if len(values) > 1:
                changed.append((i, min(values), max(values), len(values)))
        if changed:
            print(
                f"  id=0x{rid:02x} n={len(reports)} "
                + " ".join(f"byte{i}={lo}..{hi}({n})" for i, lo, hi, n in changed),
                flush=True,
            )
    return seen


def main() -> None:
    print("CAPTURE HIDRAW START", time.strftime("%H:%M:%S"), flush=True)
    capture("BALANCE wheel (game/chat)", WINDOW)
    capture("MASTER volume wheel", WINDOW)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
