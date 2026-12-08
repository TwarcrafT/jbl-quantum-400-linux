#!/usr/bin/env python3
"""7-second measurement of the wheel's EV_KEY range (event device access)."""

import collections
import os
import select
import struct
import time

E = struct.Struct("llHHI")
NAME = {113: "MUTE", 114: "VOL_DOWN", 115: "VOL_UP"}
DEV = "/dev/input/by-id/usb-JBL_Quantum_400-event-if05"

fd = os.open(DEV, os.O_RDONLY | os.O_NONBLOCK)
print("CAPTURE START", time.strftime("%H:%M:%S"), flush=True)
counts = collections.Counter()
vals = collections.defaultdict(list)
first = last = None
buf = b""
end = time.monotonic() + 7
try:
    while time.monotonic() < end:
        if not select.select([fd], [], [], 0.2)[0]:
            continue
        try:
            data = os.read(fd, 8192)
        except BlockingIOError:
            continue
        buf += data
        while len(buf) >= E.size:
            raw, buf = buf[: E.size], buf[E.size :]
            _s, _u, typ, code, value = E.unpack(raw)
            if typ == 1 and value:
                now = time.monotonic()
                first = first or now
                last = now
                counts[code] += 1
                vals[code].append(value)
                print(
                    f"{time.strftime('%H:%M:%S')} {NAME.get(code, code)} value={value}",
                    flush=True,
                )
finally:
    os.close(fd)

print("--- SUMMARY ---")
for code in counts:
    print(
        f"{NAME.get(code, code)}: n={counts[code]} "
        f"min={min(vals[code])} max={max(vals[code])}"
    )
print(f"window={round(last - first, 2) if first and last else 0}s", flush=True)
