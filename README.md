<p align="center"><img src="build/icon.svg" width="96" alt="HD500 Editor logo"></p>

# HD500 Editor

**A free, open editor for the Line 6 POD HD500 and HD500X** — now that the official software is no longer maintained, the community can keep this pedal alive.
Runs on Linux, Windows and macOS, talks to the pedal directly over USB, and goes beyond the original editor.

> **Fork: custom firmware for the POD HD Desktop (experimental).** This fork adds a firmware builder: from the
> official `.phf` you supply, it produces one with **your own IR cabs** (384-tap convolution on the DSP, 8 IRs per cab,
> one per mic position), **new effects written in SHARC assembly** (SDK with assembler, simulator and examples), and a
> USB command to audition IRs live. Line 6's DSP program and paid content are untouched. Verified in emulation only.
> 🇪🇸 Docs: [docs/firmware-propio.md](docs/firmware-propio.md) · SDK: [firmware/README.md](firmware/README.md) ·
> App: *File ▸ Custom firmware (HD Desktop)…* · CLI: `node tools/build-firmware.mjs firm.phf out.phf --ir "Name:a.wav"`

🇧🇷 [Leia em português](README.pt-BR.md)

![HD500 Editor](docs/img/editor.png)

## What you can do

- **Glass signal graph**: drag effects between *before/after the amp* and path **A / B**, see which input feeds which path.
- **Edit everything live**: every amp, cab and effect model (92 amps incl. the optional model packs · 22 cabs · 115 effects, each with its own illustration), all parameters, bypass, footswitch assignment, expression-pedal (EXP 1/2) assignment with heel/toe range.
- **Mixer panel**: level (Mute … +12 dB) and pan of paths A and B with live faders, plus the Trails switch — mirrored in real time when you turn the knobs on the pedal.
- **Input routing**: Guitar, Mic, Aux, Variax and combinations on Input 1 / Input 2, guitar impedance, tempo, Dynamic Tone (topology/class/mode).
- **Footswitch panel**: a virtual footswitch strip that mirrors the pedal in real time — step on FS5 and the block lights up on screen.
- **Preset sidebar** for all 8 sets × 64 presets, with bank groups and search across sets: rename sets, copy, swap, clear, drag-and-drop between slots, **export/import the whole library**, import/export official **`.h5e`** presets, automatic **backups** before every write.
- **Undo / redo**, inline preset naming, unsaved-changes tracking, light and dark glass themes, keyboard navigation and reduced-motion / solid-material fallbacks.
- **Advanced**: every preset setting by id, raw preset bytes, MIDI-assignment records, global pedal settings, and a *Learn* mode that shows which setting you just touched on the pedal — help us name the unknown ones!

## Status

| | Linux | Windows | macOS |
|---|---|---|---|
| Editor tested on hardware | ✅ | ✅ (Windows 10 VM, USB passthrough) | ✅ |
| USB audio (pedal as sound card) | ✅ kernel driver, works while the editor is open | ✅ with Line 6's official driver, but **not at the same time as the editor** (see below) | output only, via the separate [hd500-audio](https://github.com/linepix-idev/hd500-audio) package |
| Notes | udev rule (included); audio capture needs playback open at the same time (DAWs do this) | needs WinUSB on the control interface only (Zadig, guided by the app) | unsigned app; a signed audio driver needs an Apple Developer ID |

Everything marked ✅ was verified against a real POD HD500 (firmware 2.x). **POD HD500X**: tested on a real unit on Windows 10 with the full hardware suite (`npm run test:hw`, 28/28: editing, library, global settings, saving to memory, reconnection). Please open an issue with your results on other systems or firmware versions.

## Install

Step-by-step guides with each system's limitations (PDF): [Linux](docs/pdf/HD500-Editor-Linux-en.pdf) · [Windows](docs/pdf/HD500-Editor-Windows-en.pdf) · [macOS](docs/pdf/HD500-Editor-macOS-en.pdf). Em português: [Linux](docs/pdf/HD500-Editor-Linux-pt-BR.pdf) · [Windows](docs/pdf/HD500-Editor-Windows-pt-BR.pdf) · [macOS](docs/pdf/HD500-Editor-macOS-pt-BR.pdf).

**Linux** — download the `.deb` (recommended on Ubuntu/Debian: `sudo apt install ./HD500-Editor-<version>.deb`) or the `.AppImage` (needs `libfuse2`/`libfuse2t64`) from the Releases page. The `.deb` installs the udev rule for you. For the AppImage (or running from source) install the rule once:

```sh
sudo cp 99-line6-hd500.rules /etc/udev/rules.d/ && sudo udevadm control --reload
# then unplug and plug the pedal again
```

**Windows** — download `HD500-Editor-Setup-<version>.exe` (or the `-portable.exe`). The installer offers to open the bundled [Zadig](https://zadig.akeo.ie) at the end. The Line 6 driver owns the pedal's control interface. Use [Zadig](https://zadig.akeo.ie) to bind the *"POD HD500 (Interface 1)"* to **WinUSB**. **On Windows the pedal is either a sound card or editable here, not both:** Line 6's official audio driver (v4.2.7.6 recommended; 4.2.7.7 has reported issues) takes over the whole device and the editor then cannot connect; WinUSB (Zadig) lets the editor connect but removes the pedal's sound card. The app's connection assistant tells you which driver is active. To switch, run Zadig for the editor, or reinstall Line 6's driver for audio. *Verified on a Windows 10 VM with the real pedal.*

**macOS** — download `HD500-Editor-<version>-mac-arm64.dmg` (Apple Silicon) or `-x64.dmg` (Intel). The app is **not signed** (no Apple developer account), so macOS blocks it the first time: open the `.dmg`, drag the app to Applications, then **right-click the app → Open → Open**. If macOS says the app is “damaged”, run once in Terminal: `xattr -cr "/Applications/HD500 Editor.app"`. The editor connects to the pedal; USB audio output needs the separate hd500-audio package.

**From source** (Node.js ≥ 22):

```sh
git clone https://github.com/linepix-idev/hd500-editor.git && cd hd500-editor
npm install
npm run app        # desktop window (Electron)
npm start          # or: web UI at http://127.0.0.1:5230
HD500_DEMO=1 npm start   # no pedal? try it with a simulated one
```

## UI development

The interface uses local ES modules, inline SVG symbols and system fonts; it works offline without a build step. Open the library with **B**, search all presets with **L**, and use **Alt + arrows** on an effect to move it by keyboard. Library import/export and set actions live in the sidebar's **…** menu.

Use the simulated pedal for UI work:

```sh
HD500_DEMO=1 PORT=5231 node app/server.mjs
# With the demo running in another terminal:
node tests/ui-smoke.mjs /tmp/hd500-ui
HD500_DEMO=1 node tests/ui-pointer-demo.mjs /tmp/hd500-ui
node tests/screenshots.mjs docs/img
python3 tools/i18n/apply.py
```

Screenshots cover both themes at desktop, tablet and phone sizes; their contact sheet is written to `/tmp/hd500-ui/contact.png` (Pillow required). Design decisions, shortcuts and outstanding visual verification are documented in [UI notes](docs/ui-notes.md).

## Safety

- Edits only touch the pedal's **edit buffer**; nothing is written until you press **Save to pedal**.
- Before any write to the pedal's memory the previous content of the slot is saved in `backups/`. `node tools/restore.mjs <file.bin> <set> <preset>` writes a backup back.
- Switching presets discards unsaved edits — the editor asks first.
- Not affiliated with Line 6 / Yamaha Guitar Group. See [DISCLAIMER](DISCLAIMER.md).

## How it works

The HD500 is not a USB-MIDI device. It exposes a vendor-specific bulk endpoint pair carrying 64-byte packets with a small framing layer and 4 KB preset images. The protocol was reverse-engineered by analysing the last official editor (v2.27) and verified on hardware:

- [`docs/protocol.md`](docs/protocol.md) — transport, framing, commands
- [`docs/preset-format.md`](docs/preset-format.md) — the 4096-byte preset body and the `.h5e` file format
- [`docs/reverse-engineering.md`](docs/reverse-engineering.md) — how we did it, and how to continue

Prior public work by the *lpedit* project (POD HD500X) was a valuable starting point — see [NOTICE](NOTICE).

## Contributing

There is plenty to discover: names for the remaining preset settings, the MIDI-assignment records, L6 Link, Variax and the global settings. See [CONTRIBUTING.md](CONTRIBUTING.md) — a pedal and curiosity are all you need.

## License

MIT (see [LICENSE](LICENSE)). Model/parameter tables in `catalog/` derive from LGPL-3.0 data (see `catalog/NOTICE`).

## MCP (AI editing)
An included MCP server lets an AI assistant read and edit your preset live, safely (edit buffer only, snapshot first, explicit confirm to save). See [docs/mcp.md](docs/mcp.md).
