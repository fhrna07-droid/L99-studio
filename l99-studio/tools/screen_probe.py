#!/usr/bin/env python3
"""READ-ONLY probe of the AULA L99 touchscreen's runtime memory.

What it does
  1. Finds the screen's USB serial port (EEEF:268A).
  2. Sends one tiny "read 1 word" request to see if the stock firmware answers
     the runtime protocol documented by softce/aula-l99-research (docs/protocol.md):
         5A A5 <len> <body> <crc16 LE>       body = 03 <addr BE16> <count BE16>
  3. If it answers, reads a range of memory twice, some seconds apart, and
     reports which words changed (live values like the clock / CPU) and any
     readable text it finds.
  4. Saves everything to screen-probe-result.json next to this script.

What it never does
  It only ever builds command 0x03 (read). There is no write command in this
  file, and nothing here touches flash. It does not upload anything.

Usage (keyboard on the USB cable; don't upload pictures while it runs):
    python3 tools/screen_probe.py                      # all of 0x0000-0xFFFF
    python3 tools/screen_probe.py --start 0x1000 --end 0x2000
Tip: leave L99 Studio running with "Clock and screen data" on, and put the
keyboard screen on its stats page, so there are live values to spot.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import termios
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "l99studio" / "vendor"))
from aula_l99_screen.device import find_screen  # noqa: E402

READ = 0x03                 # the only command this script can send
WORDS_PER_READ = 8


# ------------------------------------------------------------------ framing
def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


# The research gives the CRC parameters but not exactly which bytes it covers,
# so the first request tries the likely variants and remembers the one that works.
VARIANTS = {
    "crc-over-body": lambda body: bytes([0x5A, 0xA5, len(body) + 2]) + body + crc16(body).to_bytes(2, "little"),
    "crc-over-len+body": lambda body: (lambda head: head + crc16(head[2:]).to_bytes(2, "little"))(
        bytes([0x5A, 0xA5, len(body) + 2]) + body),
    "no-crc": lambda body: bytes([0x5A, 0xA5, len(body)]) + body,
}


def read_body(addr: int, count: int) -> bytes:
    body = bytes([READ]) + addr.to_bytes(2, "big") + count.to_bytes(2, "big")
    assert body[0] == READ          # read-only, always
    return body


# ---------------------------------------------------------------- transport
class Port:
    def __init__(self, path: str):
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        self.saved = termios.tcgetattr(self.fd)
        i, o, c, l, isp, osp, cc = termios.tcgetattr(self.fd)
        i &= ~(termios.IGNBRK | termios.BRKINT | termios.PARMRK | termios.ISTRIP | termios.INLCR
               | termios.IGNCR | termios.ICRNL | termios.IXON)
        o &= ~termios.OPOST
        l &= ~(termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN)
        c &= ~(termios.CSIZE | termios.PARENB)
        c |= termios.CS8
        cc[termios.VMIN], cc[termios.VTIME] = 0, 1     # reads return within 0.1 s
        termios.tcsetattr(self.fd, termios.TCSANOW, [i, o, c, l, termios.B115200, termios.B115200, cc])
        try:   # the research's own tool runs with DTR and RTS off
            fcntl.ioctl(self.fd, termios.TIOCMBIC, (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, sys.byteorder))
        except OSError:
            pass
        termios.tcflush(self.fd, termios.TCIOFLUSH)

    def ask(self, frame: bytes, wait: float = 0.25, expect: int = 0) -> bytes:
        """Send a frame and collect the reply. With `expect` (reply length in bytes)
        it returns as soon as a whole reply is in, instead of waiting out `wait`."""
        termios.tcflush(self.fd, termios.TCIFLUSH)
        os.write(self.fd, frame)
        out, end = b"", time.monotonic() + wait
        while time.monotonic() < end:
            chunk = os.read(self.fd, 512)
            if chunk:
                out += chunk
                end = max(end, time.monotonic() + 0.03)   # a reply may come in pieces
                i = out.find(b"\x5a\xa5")
                if expect and i >= 0 and len(out) - i >= expect:
                    break
        return out

    def close(self):
        try:
            termios.tcsetattr(self.fd, termios.TCSANOW, self.saved)
        finally:
            os.close(self.fd)


def parse(reply: bytes, body: bytes, count: int):
    """Return the list of words if `reply` answers `body`, else None."""
    i = reply.find(b"\x5a\xa5")
    while i >= 0:
        rest = reply[i + 2:]
        j = rest.find(body)            # the answer starts with our request body
        if 0 <= j <= 2:
            data = rest[j + len(body): j + len(body) + 2 * count]
            if len(data) == 2 * count:
                return [int.from_bytes(data[k:k + 2], "big") for k in range(0, len(data), 2)]
        i = reply.find(b"\x5a\xa5", i + 1)
    return None


# -------------------------------------------------------------------- probe
def scan(port, build, start, end, label):
    found, misses = {}, 0
    total = (end - start) // WORDS_PER_READ
    for n, addr in enumerate(range(start, end, WORDS_PER_READ)):
        body = read_body(addr, WORDS_PER_READ)
        expect = 3 + len(body) + 2 * WORDS_PER_READ + 2
        words = parse(port.ask(build(body), 0.15, expect), body, WORDS_PER_READ)
        if words is None:
            misses += 1
            if misses >= 40:
                print(f"\n  {label}: 40 reads in a row went unanswered at {addr:#06x}; stopping this pass.")
                break
            continue
        misses = 0
        for k, w in enumerate(words):
            found[addr + k] = w
        if n % 64 == 0:
            print(f"\r  {label}: {addr:#06x}  ({100 * n // max(total, 1)}%)", end="", flush=True)
    print(f"\r  {label}: done, {len(found)} words answered.            ")
    return found


def text_runs(mem: dict[int, int], min_len: int = 4):
    runs, cur, start = [], b"", None
    for addr in sorted(mem):
        hi, lo = mem[addr] >> 8, mem[addr] & 0xFF
        for b in (hi, lo):
            if 32 <= b < 127:
                if start is None:
                    start = addr
                cur += bytes([b])
            else:
                if len(cur) >= min_len:
                    runs.append((start, cur.decode()))
                cur, start = b"", None
    if len(cur) >= min_len:
        runs.append((start, cur.decode()))
    return runs


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only probe of the L99 screen's runtime memory.")
    ap.add_argument("--start", type=lambda v: int(v, 0), default=0x0000)
    ap.add_argument("--end", type=lambda v: int(v, 0), default=0x10000)
    ap.add_argument("--wait", type=float, default=12.0, help="seconds between the two passes")
    args = ap.parse_args()

    try:
        dev = find_screen()
    except FileNotFoundError as e:
        print(e)
        return 1
    print(f"Screen found on {dev.path}. This probe only reads; it never writes.\n")
    try:
        port = Port(dev.path)
    except OSError as e:
        print(f"Can't open {dev.path}: {e}\n(Close L99 Studio's Screen page uploads; check permissions.)")
        return 1

    result = {"port": dev.path, "variant": None, "first": {}, "second": {}}
    try:
        print("Step 1: does the screen answer a read request?")
        body = read_body(args.start, 1)
        build = None
        for name, make in VARIANTS.items():
            frame = make(body)
            reply = port.ask(frame, 0.5)
            print(f"  {name:18s} sent {frame.hex(' ')}  ->  {reply.hex(' ') or 'no reply'}")
            result.setdefault("handshake", []).append({"variant": name, "sent": frame.hex(), "reply": reply.hex()})
            if parse(reply, body, 1) is not None:
                build, result["variant"] = make, name
                break
        if build is None:
            print("\nThe stock screen did not answer the runtime read command.\n"
                  "That means live values can't be read or written on the stock firmware this way.\n"
                  "If the screen acts oddly now, unplug and replug the cable.")
            return 2
        print(f"  The screen answered ({result['variant']}).\n")

        print(f"Step 2: reading {args.start:#06x}-{args.end:#06x}, twice, {args.wait:.0f} s apart.")
        first = scan(port, build, args.start, args.end, "pass 1")
        time.sleep(args.wait)
        second = scan(port, build, args.start, args.end, "pass 2")
        result["first"] = {f"{a:#06x}": v for a, v in first.items()}
        result["second"] = {f"{a:#06x}": v for a, v in second.items()}
    finally:
        port.close()

    changed = [(a, first[a], second[a]) for a in sorted(first) if a in second and first[a] != second[a]]
    nonzero = sum(1 for v in first.values() if v)
    print(f"\nResults: {len(first)} words readable, {nonzero} non-zero, {len(changed)} changed between passes.")
    for a, x, y in changed[:60]:
        print(f"  {a:#06x}: {x:#06x} -> {y:#06x}   ({x} -> {y})")
    runs = text_runs(first)
    if runs:
        print("\nReadable text found:")
        for a, t in runs[:40]:
            print(f"  {a:#06x}: {t!r}")
    out = HERE / "screen-probe-result.json"
    out.write_text(json.dumps(result, indent=1))
    print(f"\nSaved everything to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
