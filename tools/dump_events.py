#!/usr/bin/env python3
"""Dump raw EV_KEY events from the JBL Quantum 400 Consumer Control node.

Requires access to /dev/input/event* (the udev rule grants it after install,
or run with sudo). Turn the wheel / press mute while this is running.
"""

import argparse
import os
import struct
import sys

EVENT = struct.Struct("llHHI")
NAMES = {113: "KEY_MUTE", 114: "KEY_VOLUMEDOWN", 115: "KEY_VOLUMEUP"}
DEFAULT = "/dev/input/by-id/usb-JBL_Quantum_400-event-if05"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("device", nargs="?", default=DEFAULT)
    args = ap.parse_args()

    try:
        fd = os.open(args.device, os.O_RDONLY | os.O_NONBLOCK)
    except OSError as exc:
        print(f"Cannot open {args.device}: {exc}", file=sys.stderr)
        print("Install the udev rule (install.sh) or use sudo.", file=sys.stderr)
        return 1

    print(f"Listening on {args.device} ... (Ctrl+C to exit)")
    try:
        while True:
            try:
                data = os.read(fd, 4096)
            except BlockingIOError:
                continue
            for off in range(0, len(data) - EVENT.size + 1, EVENT.size):
                _s, _u, typ, code, value = EVENT.unpack_from(data, off)
                if typ == 1:
                    print(f"  EV_KEY {NAMES.get(code, code)} value={value}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        os.close(fd)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
