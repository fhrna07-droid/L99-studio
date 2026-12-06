# AULA L99 touchscreen: live memory map (stock firmware)

**Short version:** on the **stock** L99 screen firmware, the PC can read and write the screen's
working memory (RAM) over its own USB serial port, **without flashing anything**. The screen redraws
from that memory instantly. That's enough to:

- write your own numbers into the stats page, once a second, without going through the keyboard;
- show live, scrolling text on the **Settings → About** page (L99 Studio puts the song title there).

All writes go to RAM: no flash wear, nothing permanent, and unplugging the cable resets everything.

These findings were made on one keyboard. Please test on yours and report differences.

| | |
|---|---|
| Keyboard | AULA L99, USB cable |
| Screen firmware | **V1.06** (Settings → About) |
| Screen USB device | `EEEF:268A`, shows up as `/dev/ttyACM0` |
| Host | Bazzite (Fedora atomic), Python 3 |
| Date | December 2026 |

---

## 1. Protocol (confirmed on hardware)

The framing comes from [softce/aula-l99-research](https://github.com/softce/aula-l99-research)
(`docs/protocol.md`), which documented it for a *modified* screen image. What's new here is that the
**stock** firmware answers it too.

- Serial: 115200 baud, 8N1, raw mode. DTR and RTS were cleared (as the research tool does).
- Frame: `5A A5 <len> <body> <crc16>`
  - `len` = length of body + 2
  - `crc16` = CRC-16/MODBUS (reflected poly `0xA001`, init `0xFFFF`), computed **over the body only**,
    stored **little-endian**. This variant answered on the first try.
- Read body: `03 <addr BE16> <count BE16>`. The reply echoes the request body, followed by `count` big-endian words.
- Write body: `10 <addr BE16> <word BE16> ...` (up to 8 words per frame worked). The ACK isn't trusted:
  we verify every write by reading it back.
- Addresses are **16-bit word addresses**. All 65,536 of them answered a read.

Real exchange (read 1 word at `0x0000`):

```
sent:  5a a5 07 03 00 00 00 01 a1 c0
reply: 5a a5 09 03 00 00 00 01 00 0b 38 07     -> word 0x0000 = 0x000b
```

Reading all of memory, 8 words per request, takes about a minute per pass.

---

## 2. What we know (verified)

| Address | Meaning | Notes |
|---|---|---|
| `0x004A`–`0x0051` | **About page, "Model" value** (`AULA L99`) | ASCII, 2 chars per word, big-endian, 0-terminated. Writable. **14 characters visible** on one line, then cut off (no wrap, no scroll). **Redraws live** while the page is open. |
| `0x008A`… | **About page, "Version" value** (`V1.06`) | Same format. The space between `0x004E` and `0x0089` is all zero. L99 Studio writes the artist here with the same 8-word format; the tests above only exercised the Model value. |
| `0x0101` | Stats page: **weather icon** | The keyboard's condition code. |
| `0x0103` | Stats page: **outside temperature** | Signed, stored as one byte: `253` = −3 °C. |
| `0x0104` | Stats page: **humidity** % | |
| `0x0106` | Stats page: **CPU load** % | Direct write verified: the page showed the written value at once. |
| `0x0108` | Stats page: **GPU load** % | Direct write verified. |
| `0x2002`–`0x2007` | **Clock**: year (2 digits), month, day, hour, minute, second | Ticks by itself. |
| `0x7000`–`0x7047` | **Exact copy** of `0x2000`–`0x2047` | Purpose unknown (working copy / display copy?). |

**How the stats values were mapped:** we sent a stats update through the keyboard (the normal
HID command L99 Studio uses) with marker values (CPU 11, CPU temp 22, GPU 33, GPU temp 44, outside 55,
high 66, low 77, condition 3, humidity 88), repeated every 2 s for 20 s, then compared all of memory
before and after.

**What the stock stats page shows:** CPU load, GPU load, outside temperature, humidity and the
weather icon. The keyboard protocol also carries CPU temperature, GPU temperature and the day's
high and low, but **none of those appear in screen memory or on screen**.

A single stats update through the keyboard did not reliably show up. Repeating it every 2 s did.

---

## 3. Full snapshot of non-zero memory

Stock firmware V1.06, stats page open, L99 Studio sending stats. Every other word was `0x0000`.
Right column: value in a second pass 12 s later, when it changed.

| Address | Hex | Decimal | As text | Changed to |
|---|---|---|---|---|
| `0x0000` | `0x000b` | 11 | | |
| `0x0003` | `0x0001` | 1 | | |
| `0x0006` | `0x0060` | 96 | | |
| `0x0008` | `0x0006` | 6 | | |
| `0x0009` | `0x0078` | 120 | | |
| `0x000a` | `0x05dc` | 1500 | | |
| `0x000b` | `0x0001` | 1 | | |
| `0x000c` | `0x0078` | 120 | | |
| `0x000d` | `0x012c` | 300 | | |
| `0x000e` | `0x0001` | 1 | | |
| `0x0013` | `0xffff` | 65535 | | |
| `0x0017` | `0xffff` | 65535 | | |
| `0x001b` | `0xffff` | 65535 | | |
| `0x001f` | `0xffff` | 65535 | | |
| `0x0023` | `0x0001` | 1 | | |
| `0x0026` | `0x0001` | 1 | | |
| `0x0028` | `0x0001` | 1 | | |
| `0x0029` | `0x0003` | 3 | | |
| `0x004a` | `0x4155` | | `AU` | |
| `0x004b` | `0x4c41` | | `LA` | |
| `0x004c` | `0x204c` | | ` L` | |
| `0x004d` | `0x3939` | | `99` | |
| `0x008a` | `0x5631` | | `V1` | |
| `0x008b` | `0x2e30` | | `.0` | |
| `0x008c` | `0x3600` | | `6` | |
| `0x00ab` | `0x0002` | 2 | | |
| `0x00bb` | `0x0001` | 1 | | |
| `0x00c2` | `0x0001` | 1 | | |
| `0x00cd` | `0x0003` | 3 | | |
| `0x00ce` | `0x0003` | 3 | | |
| `0x00cf` | `0x0001` | 1 | | |
| `0x00d0` | `0x0001` | 1 | | |
| `0x0100` | `0x0001` | 1 | | |
| `0x0102` | `0x001b` | 27 | | |
| `0x0103` | `0x00fd` | 253 (−3 °C) | | |
| `0x0104` | `0x0060` | 96 | | |
| `0x0106` | `0x0001` | 1 | | |
| `0x0108` | `0x0000` | 0 | | 1 |
| `0x0300` | `0x000d` | 13 | | |
| `0x0302` | `0x0001` | 1 | | |
| `0x0310` | `0x000a` | 10 | | |
| `0x2000` | `0x0013` | 19 | | |
| `0x2001` | `0x0025` | 37 | | |
| `0x2002` | `0x001a` | 26 (year) | | |
| `0x2003` | `0x000c` | 12 (month) | | |
| `0x2004` | `0x0006` | 6 (day) | | |
| `0x2005` | `0x0012` | 18 (hour) | | |
| `0x2006` | `0x0020` | 32 (minute) | | |
| `0x2007` | `0x001f` | 31 (second) | | 44 |
| `0x200b` | `0x000a` | 10 | | |
| `0x200d` | `0x0002` | 2 | | |
| `0x200f` | `0x000a` | 10 | | |
| `0x2010` | `0x003c` | 60 | | |
| `0x2040` | `0x019c` | 412 | | |
| `0x2041` | `0x005e` | 94 | | |
| `0x2042` | `0x0030` | 48 | | |
| `0x2043` | `0x005e` | 94 | | |
| `0x2044` | `0x0030` | 48 | | |
| `0x2045` | `0x0013` | 19 | | |
| `0x2046` | `0x6000` | 24576 | | |
| `0x2047` | `0x0600` | 1536 | | |
| `0x7000`–`0x7047` | | | | same as `0x2000`–`0x2047` (`0x7007`: 32 → 45) |

---

## 4. Open questions (help wanted)

- **`0x0000` = 11:** current page number? If writing it switches pages, the PC could open the right
  page itself (music page for the visualiser, About page for song text, numpad for the deck).
  Test: read `0x0000`–`0x0030` while tapping through pages, then try a reversible write.
- **`0x0006`–`0x0029`:** look like screen settings (96, 120, 1500, 300…): brightness, sleep timer,
  animation timing? Same method: change one setting on the screen, re-read, compare.
- **`0x0102` = 27, `0x0300`–`0x0310`, `0x00ab`–`0x00d0`, `0x2000`/`0x2001`, `0x200b`–`0x2010`,
  `0x2040`–`0x2047`:** unknown.
- **Why a copy at `0x7000`?**
- **Extended frames** (`5A A5 00 <len BE16> <addr BE32>`, per the softce research) have not been
  tried on the stock firmware. The screen controller (LT7689) has its own picture memory; if it's
  reachable, the PC might draw pixels live. Try reads only first.
- **Other firmware versions:** does V1.06 differ from other units?

---

## 5. Reproduce it yourself

Both scripts are in `tools/`. Quit L99 Studio first (tray → Quit) and use the USB cable.

```bash
python3 tools/screen_probe.py                  # READ-ONLY: answers? dumps all memory twice, diffs it
python3 tools/screen_tests.py map-stats        # sends marker stats via the keyboard, finds where they land
python3 tools/screen_tests.py name-test        # writes "HI L99 !" to the Model value, then restores it
python3 tools/screen_tests.py name-length-test # ruler text: how many characters are visible
python3 tools/screen_tests.py live-redraw      # counts TICK 1..15 while the About page stays open
python3 tools/screen_tests.py stats-write-test # writes CPU 77 / GPU 99 straight into 0x0106 / 0x0108
```

**Safety:** `screen_probe.py` can only send the read command. `screen_tests.py` only writes to the
About text area and two stats words, refuses to run if they don't look as expected, and restores the
old contents afterwards. Everything is RAM: unplug the cable for 5 seconds to reset it all. Nothing
here touches flash. Don't run these while a picture upload is in progress.

---

## 6. Credits

- [gavindi/Aula_L99_Linux](https://github.com/gavindi/Aula_L99_Linux): keyboard HID and screen
  upload protocols (bundled unchanged in `l99studio/vendor/`).
- [softce/aula-l99-research](https://github.com/softce/aula-l99-research): the `5A A5` runtime
  framing and CRC, documented for a modified screen image.
- This document: testing the runtime protocol against the **stock** firmware, the full memory dump,
  the stats and About-page addresses, and live text.

Not affiliated with AULA.
