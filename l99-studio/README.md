# L99 Studio

A native Linux app for the **AULA L99**, made for **Bazzite** (works on any Fedora or Linux desktop).
It replaces AULA's Windows software for lighting, keyboard settings and the screen. The design is
clean white and blue, with a dark mode.

**New:** the stock L99 screen can be written to live, without flashing anything. The song you're
playing scrolls on the screen's About page, and the stats page updates every second with the numbers
you choose. How it works, the full memory map and the test tools: [`docs/SCREEN-MEMORY-MAP.md`](docs/SCREEN-MEMORY-MAP.md).

| Page | What you can do |
|---|---|
| **Home** | Connection status, a live picture of your keyboard's lighting, PC stats, weather, music |
| **Lighting** | All 20 built-in effects (colour, speed, brightness) · paint per-key colours on a drawn L99 · quick layouts (gradient, gamer, typist, frost) · saved profiles · **live effects** drawn by your PC (wave, aurora, ripple, starlight, scanner, breathe, rainbow) |
| **Keyboard** | Cable / 2.4 GHz status · sleep timer · response time · clock · stats and weather on the screen · **choose what each stats-page number shows** (CPU/GPU temperature, RAM…) · **direct updates every second** |
| **Screen** | Pictures and GIFs on the keyboard screen, with a preview first |
| **Deck** | The screen's numpad page becomes Stream-Deck buttons (apps, commands, media, key combos) |
| **Music** | Now playing + the **audio visualiser on the keyboard screen** + **live song title and artist on the screen** (Settings → About) + a now-playing picture for the photo frame |
| **Settings** | Light / dark / follow system, seven shades of blue, comfortable or compact spacing, animations, start page, home tiles, tray |

## Install on Bazzite

Everything installs in your home folder. No `rpm-ostree` layering is needed.

```bash
cd ~/Downloads/l99-studio          # wherever you put it
bash setup/install.sh              # add --autostart to start in the tray at login
sudo bash setup/install-permissions.sh
systemctl reboot
```

After the reboot, plug the keyboard in **with the USB cable** and open **L99 Studio** from the app menu.
For the Music page, install `playerctl`: `rpm-ostree install playerctl`, then reboot.

## Cable vs 2.4 GHz

| | USB cable | 2.4 GHz dongle |
|---|---|---|
| Effects, per-key colours, live effects, visualiser | ✓ | not yet |
| Sleep / response settings | ✓ | not yet |
| Clock | ✓ | ✓ |
| Stats + weather on the screen | ✓ | not yet |
| Pictures and GIFs on the screen | ✓ | cable only |

The dongle's commands for most features haven't been decoded by the community yet. L99 Studio tells
you this instead of sending guessed commands. Set things up on the cable: effects, colours and settings
are saved **on the keyboard** and keep working when you go wireless.

## Good to know

- Close AULA's app or other L99 tools while using L99 Studio. Two programs talking to the keyboard
  at once confuse it.
- **Effects marked "tested"** (hover over an effect) were confirmed on real L99 keyboards by the community.
  The others follow AULA's own list and should work, but haven't been confirmed yet.
- **Live effects and the visualiser** run from your PC while L99 Studio is open (also from the tray).
  When you stop them, your saved lighting comes back.
- **Screen uploads:** keep the cable in until the upload finishes. If an upload is interrupted, the
  screen can freeze until you restart the keyboard. If the screen still shows the old picture, restart it.
- **Song on the screen (live):** Music page → "Show the song on Settings → About". The title appears
  next to "Model" and the artist next to "Version", scrolling when longer than 14 characters. It's
  written to the screen's working memory only (no wear); turning it off, quitting or unplugging brings
  back "AULA L99". Plain letters only: the screen's font has no accents.
- **Stats page:** Keyboard page → "Keyboard stats page". Pick what each of the four numbers shows;
  tick "Update … directly" to refresh them every second over the screen's USB (cable only, RAM only).
- **Now-playing picture (photo frame):** draws album art, title and artist and uploads it as the photo
  frame. This writes to the screen's **flash**, which wears out, so automatic updates are spaced out
  and capped per day (default: one every 3 minutes, 60 a day). The live About-page text above is the
  better choice for everyday use.
- **Visualiser:** pick your speakers (everything you hear) or one app, then open the music page on the
  keyboard's screen.

## Troubleshooting

| Problem | Fix |
|---|---|
| "No permission…" | Run `sudo bash setup/install-permissions.sh`, then reboot. |
| "The keyboard didn't confirm…" | Close other keyboard apps and try again. |
| Screen "needs the cable" | The screen only shows up on the USB cable. |
| Deck can't find the L99 | Settings → Touch deck devices; tick the L99 entries. |

Run `bash run.sh` in a terminal to see messages.

## Screen research tools

`tools/screen_probe.py` (read-only) and `tools/screen_tests.py` are what found the memory map.
See [`docs/SCREEN-MEMORY-MAP.md`](docs/SCREEN-MEMORY-MAP.md) for what they do and how to run them safely.
Results from other L99 owners, especially other screen firmware versions, are very welcome.

## Credits and licence

L99 Studio is free software under the **GNU GPL v2** (see `COPYING`).
The keyboard and screen protocol code in `l99studio/vendor/` comes unchanged from the
[Aula_L99_Linux](https://github.com/gavindi/Aula_L99_Linux) project, which reverse-engineered it.
The screen's runtime framing (`5A A5`, CRC) was documented by
[aula-l99-research](https://github.com/softce/aula-l99-research); the stock-firmware memory map is new here.
Not affiliated with AULA.
