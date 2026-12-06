#!/usr/bin/env python3
"""Two small experiments on the AULA L99 screen. Quit L99 Studio first
(right-click the tray icon -> Quit) so only one program talks to the keyboard.

  python3 tools/screen_tests.py map-stats
      Sends ONE normal stats update through the keyboard (the same command
      L99 Studio sends every few seconds) with easy-to-spot test values, then
      READS the screen's live data area to see where each value landed.
      Nothing is written to the screen directly. Restart L99 Studio afterwards
      and the real values come back.

  python3 tools/screen_tests.py name-test ["HI L99 !"]
      Writes 8 characters over the device name "AULA L99" in the screen's
      working memory (RAM, never flash), waits while you look at
      Settings -> About, then puts "AULA L99" back. Unplugging the cable also
      resets it. It refuses to run unless the name currently reads "AULA L99".

  python3 tools/screen_tests.py name-length-test [60]
      Like name-test, but writes a longer "ruler" (A23456789B23456789C…) into the
      name area (0x004A-0x0089, everything before the version text) to find out
      how many characters the About page shows. Restores the exact old contents.

  python3 tools/screen_tests.py live-redraw
      Counts TICK 1, TICK 2, ... in the name once a second for 15 s while the
      About page stays open, to see whether the page redraws by itself.

  python3 tools/screen_tests.py stats-write-test
      Writes CPU load 77 and GPU load 99 straight into the screen's working
      memory (0x0106 and 0x0108, found by map-stats), waits while you look at
      the stats page, then puts the old values back.

  The name area and those two stats are the only places this script ever writes.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from screen_probe import Port, crc16, find_screen, parse, read_body  # noqa: E402

LIVE_AREAS = [(0x0000, 0x10000)]     # all of it: the stats aren't next to the clock


def frame(body: bytes) -> bytes:
    """5A A5 <len> <body> <crc16 over body, little-endian> (the variant the L99 answered)."""
    return bytes([0x5A, 0xA5, len(body) + 2]) + body + crc16(body).to_bytes(2, "little")


def read_words(port: Port, addr: int, count: int) -> list[int] | None:
    body = read_body(addr, count)
    return parse(port.ask(frame(body), 0.3, 3 + len(body) + 2 * count + 2), body, count)


def read_area(port: Port, start: int, end: int) -> dict[int, int]:
    out = {}
    print(f"  reading {start:#06x}-{end:#06x}…", flush=True)
    for a in range(start, end, 8):
        words = read_words(port, a, 8)
        if words:
            out.update({a + i: w for i, w in enumerate(words)})
    return out


# ------------------------------------------------------------------ map-stats
TEST = dict(cpu_load=11, cpu_temp=22, gpu_load=33, gpu_temp=44,
            air_temp=55, day_high=66, night_low=77, condition=3, humidity=88)


def map_stats() -> int:
    from l99studio import keyboard as K
    from aula_l99_hacky.device import HidrawTransport
    from aula_l99_hacky import protocol as P

    import subprocess
    if subprocess.run(["pgrep", "-f", "-m1", "python.*-m l99studio"], capture_output=True).stdout.strip():
        print("L99 Studio is still running (maybe in the tray). Quit it first, so it doesn't overwrite the test.")
        return 1
    conn = K.detect()
    if not conn.cable or conn.problem:
        print(conn.problem or "Plug the keyboard in with the USB cable first.")
        return 1
    if not conn.screen:
        print("The screen's serial port isn't there. Is the cable plugged in?")
        return 1

    port = Port(conn.screen)
    try:
        before = {}
        for s, e in LIVE_AREAS:
            before.update(read_area(port, s, e))
        print("Sending one stats update through the keyboard with test values:")
        print("   " + ", ".join(f"{k}={v}" for k, v in TEST.items()))
        print("Keeps sending them every 2 s for 20 s. WATCH THE STATS PAGE and note what it shows.")
        with HidrawTransport(conn.path, timeout_seconds=1.0) as t:
            link = K.Link(t, conn)
            for i in range(10):
                link.set_clock(P.MonitorData(**TEST))
                print(f"\r  sent {i + 1}/10", end="", flush=True)
                time.sleep(2)
        print()
        after = {}
        for s, e in LIVE_AREAS:
            after.update(read_area(port, s, e))
    finally:
        port.close()

    print("\nWhat changed in the screen's memory (the clock ticking aside):")
    for a in sorted(after):
        if before.get(a) != after[a] and (a & 0x0FFF) != 0x0007:
            names = [k for k, v in TEST.items() if v == after[a]]
            tag = f"   <- {names[0]}" if names else ""
            print(f"  {a:#06x}: {before.get(a, 0):5d} -> {after[a]:5d}{tag}")
    print("\nWhere each test value is now:")
    for k, v in TEST.items():
        spots = [f"{a:#06x}" for a in sorted(after) if after[a] == v]
        print(f"  {k:10s} {v:3d}: {', '.join(spots) or 'not found'}")
    print("\nDone. Start L99 Studio again and the real values replace the test ones.")
    return 0


# ------------------------------------------------------------------ name-test
NAME_ADDR = 0x004A          # "AULA L99", 4 words = 8 characters
ORIGINAL = b"AULA L99"


def to_words(b: bytes) -> list[int]:
    return [(b[i] << 8) | b[i + 1] for i in range(0, len(b), 2)]


def write_name(port: Port, text: bytes) -> list[int] | None:
    assert len(text) == 8
    body = bytes([0x10]) + NAME_ADDR.to_bytes(2, "big") + b"".join(
        w.to_bytes(2, "big") for w in to_words(text))
    assert body[1:3] == NAME_ADDR.to_bytes(2, "big") and len(body) == 11   # this spot only
    port.ask(frame(body), 0.4)          # an ACK isn't trusted; we read back instead
    return read_words(port, NAME_ADDR, 4)


def name_test(text: str) -> int:
    t = text.encode("ascii", "replace")[:8].ljust(8)
    if any(not 32 <= c < 127 for c in t):
        print("Use plain letters, numbers and symbols only.")
        return 1
    dev = find_screen()
    port = Port(dev.path)
    wrote = False
    try:
        current = read_words(port, NAME_ADDR, 4)
        if current is None:
            print("The screen didn't answer the read. Nothing was written.")
            return 1
        if current != to_words(ORIGINAL):
            print(f"The name doesn't read 'AULA L99' right now ({current}). "
                  "Not writing anything. Replug the cable and try again.")
            return 1
        print(f"Backup: 'AULA L99'. Writing '{t.decode()}' to the screen's working memory…")
        wrote = True
        got = write_name(port, t)
        if got == to_words(t):
            print("The screen accepted it (read back OK).")
        else:
            print(f"Read back {got}, not what was written. Restoring and stopping.")
            return 1
        print("\nNow open Settings -> About on the keyboard (leave the page and come back if")
        print("it was already open). Does it show the new text?")
        input("Press Enter here when you've looked, and the original name goes back… ")
    except KeyboardInterrupt:
        print()
    finally:
        try:
            if wrote:          # only ever puts back what was there
                back = write_name(port, ORIGINAL)
                print("Restored 'AULA L99'." if back == to_words(ORIGINAL) else
                      "Couldn't confirm the restore. Unplug the cable for 5 seconds to reset it.")
        finally:
            port.close()
    return 0


# ------------------------------------------------------------- name-length-test
NAME_END = 0x008A            # "V1.06" starts here; the name area is 0x004A..0x0089 (128 bytes)


def ruler(n: int) -> bytes:
    """A23456789B23456789C2… : each block of 10 starts with a letter, so you can
    read off exactly how many characters are visible."""
    out = ""
    for i in range(n):
        out += chr(ord("A") + i // 10) if i % 10 == 0 else str((i % 10) + 1 if i % 10 < 9 else 0)
    return out.encode()


def write_name_area(port: Port, words: list[int]) -> None:
    assert len(words) <= NAME_END - NAME_ADDR
    for off in range(0, len(words), 8):                       # 8 words per write
        chunk = words[off:off + 8]
        addr = NAME_ADDR + off
        assert NAME_ADDR <= addr and addr + len(chunk) <= NAME_END   # never past the name area
        body = bytes([0x10]) + addr.to_bytes(2, "big") + b"".join(w.to_bytes(2, "big") for w in chunk)
        port.ask(frame(body), 0.3)


def name_length_test(n: int) -> int:
    n = max(9, min(n, 2 * (NAME_END - NAME_ADDR) - 2))      # always leave room for a 0 terminator
    total = NAME_END - NAME_ADDR
    port = Port(find_screen().path)
    backup = None
    try:
        backup = read_words(port, NAME_ADDR, 8)
        rest = []
        for a in range(NAME_ADDR + 8, NAME_END, 8):
            rest += read_words(port, a, min(8, NAME_END - a)) or [None]
        if backup is None or None in rest or backup[:4] != to_words(ORIGINAL):
            print("Couldn't read the name area cleanly, or it doesn't start with 'AULA L99'. Not writing.")
            backup = None
            return 1
        backup = (backup + rest)[:total]
        if any(backup[4:]):
            print("Note: the space after the name isn't empty; it will be restored exactly.")
        text = ruler(n)
        data = text + b"\0" * (2 * total - len(text))
        print(f"Writing a {n}-character ruler to the name:\n  {text.decode()}")
        write_name_area(port, to_words(data))
        print("\nOpen Settings -> About (leave and come back if it was open).")
        print("Tell me the LAST few characters you can see, and whether it wraps to a second line.")
        input("Press Enter when you've looked, and 'AULA L99' goes back… ")
    except KeyboardInterrupt:
        print()
    finally:
        try:
            if backup:
                write_name_area(port, backup)
                ok = read_words(port, NAME_ADDR, 4) == to_words(ORIGINAL)
                print("Restored 'AULA L99'." if ok else "Couldn't confirm the restore; unplug the cable for 5 s.")
        finally:
            port.close()
    return 0


# -------------------------------------------------------------------- live-redraw
def live_redraw_test(seconds: int = 15) -> int:
    """Changes the name once a second while the About page stays open."""
    port = Port(find_screen().path)
    backup = None
    try:
        backup = read_words(port, NAME_ADDR, 8)
        if backup is None or backup[:4] != to_words(ORIGINAL) or any(backup[4:]):
            print("The name area doesn't look as expected. Not writing.")
            backup = None
            return 1
        input("Open Settings -> About on the keyboard and leave it open. Press Enter to start… ")
        for i in range(1, seconds + 1):
            text = f"TICK {i}".encode().ljust(16, b"\0")
            write_name_area(port, to_words(text))
            print(f"\r  showing 'TICK {i}'  ", end="", flush=True)
            time.sleep(1)
        print("\nDid the number count up on the screen by itself, without reopening the page?")
    except KeyboardInterrupt:
        print()
    finally:
        try:
            if backup:
                write_name_area(port, backup)
                ok = read_words(port, NAME_ADDR, 4) == to_words(ORIGINAL)
                print("Restored 'AULA L99'." if ok else "Couldn't confirm the restore; unplug the cable for 5 s.")
        finally:
            port.close()
    return 0


# ------------------------------------------------------------ stats-write-test
STAT_SLOTS = {0x0106: ("CPU load", 77), 0x0108: ("GPU load", 99)}   # found by map-stats


def write_word(port: Port, addr: int, value: int) -> int | None:
    assert addr in STAT_SLOTS and 0 <= value <= 0xFFFF           # these two spots only
    body = bytes([0x10]) + addr.to_bytes(2, "big") + value.to_bytes(2, "big")
    port.ask(frame(body), 0.3)
    got = read_words(port, addr, 1)
    return got[0] if got else None


def stats_write_test() -> int:
    import subprocess
    if subprocess.run(["pgrep", "-f", "-m1", "python.*-m l99studio"], capture_output=True).stdout.strip():
        print("L99 Studio is still running (maybe in the tray). Quit it first.")
        return 1
    port = Port(find_screen().path)
    backup: dict[int, int] = {}
    try:
        for addr in STAT_SLOTS:
            v = read_words(port, addr, 1)
            if v is None or v[0] > 100:
                print(f"{addr:#06x} doesn't look like a load value ({v}). Not writing anything.")
                return 1
            backup[addr] = v[0]
        print("Current: " + ", ".join(f"{STAT_SLOTS[a][0]} {v}%" for a, v in backup.items()))
        for addr, (name, value) in STAT_SLOTS.items():
            got = write_word(port, addr, value)
            print(f"Wrote {name} = {value} straight to the screen: read back {got}")
        print("\nLook at the stats page now (open it again if it was already open).")
        print("Does it show CPU 77 and GPU 99?")
        input("Press Enter when you've looked, and the old values go back… ")
    except KeyboardInterrupt:
        print()
    finally:
        try:
            for addr, v in backup.items():
                write_word(port, addr, v)
            if backup:
                print("Put the old values back.")
        finally:
            port.close()
    return 0


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "live-redraw":
        sys.exit(live_redraw_test())
    if len(sys.argv) >= 2 and sys.argv[1] == "name-length-test":
        sys.exit(name_length_test(int(sys.argv[2]) if len(sys.argv) > 2 else 60))
    if len(sys.argv) >= 2 and sys.argv[1] == "stats-write-test":
        sys.exit(stats_write_test())
    if len(sys.argv) >= 2 and sys.argv[1] == "map-stats":
        sys.exit(map_stats())
    if len(sys.argv) >= 2 and sys.argv[1] == "name-test":
        sys.exit(name_test(sys.argv[2] if len(sys.argv) > 2 else "HI L99 !"))
    print(__doc__)
    sys.exit(1)
