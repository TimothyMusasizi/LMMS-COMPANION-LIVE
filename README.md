# LMMS Companion Live

LMMS Companion Live is a Linux-oriented live MIDI companion for LMMS. It provides a virtual MIDI looper, bar-quantized section switching, live two-beat harmony analysis, generated bass and strings accompaniment, and MIDI export into configurable song sections.

## Features

- Virtual MIDI input and output ports for LMMS and PipeWire routing
- Preloaded MIDI section playback from `song_config.json`
- Bar-aligned section queuing, looping, transitions, pause, and stop controls
- Live MIDI performance capture
- Tempo and 2-beat harmony detection
- Mood classification for minor, suspended, and major material
- Bass and strings accompaniment with 10 agility levels
- Export of generated accompaniment as standard 480-PPQN MIDI files
- Optional save-to-section workflow for generated accompaniment

## Project files

| File | Purpose |
|---|---|
| `looper.py` | Interactive terminal controller and MIDI engine |
| `analyzer.py` | Captures note durations, estimates tempo, detects harmony, and merges repeated chords |
| `accompanist.py` | Generates bass and strings MIDI from analyzed progression |
| `bridge.py` | Minimal standalone MIDI clock and keyboard-thru demonstration |
| `song_config.json` | BPM, meter, section names, MIDI paths, looping, and transitions |
| `songs/*.mid` | Preloaded performance sections |

## Requirements

- Linux with ALSA or PipeWire MIDI support
- Python 3.10 or newer
- LMMS
- A MIDI keyboard or MIDI controller
- Python packages from `requirements.txt`

## Installation

Create an isolated environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

Verify Mido can use a MIDI backend:

```bash
python3 -c "import mido, numpy; print(mido.backend); print('Dependencies OK')"
```

## Running

Start from the project directory:

```bash
source .venv/bin/activate
python3 looper.py
```

The looper creates these virtual Mido ports:

- `Companion_Out` — sends MIDI clock and section notes to LMMS
- `Companion_In` — receives notes from a keyboard or controller

If a virtual port is not visible in LMMS or PipeWire, create or refresh the relevant ALSA/PipeWire MIDI connection and ensure no prior instance owns the port names.

## Controls

| Key | Action |
|---|---|
| `1`–`6` | Queue a configured section |
| `r` | Start recording setup, stop capture, or analyze capture |
| `1`–`9` | Choose accompaniment agility 1–9 during setup |
| `0` | Choose agility 10 during setup |
| `Esc` or `r` | Cancel recording/setup or save mode |
| `9` | Replay generated accompaniment after recording |
| `s` | Prompt to save generated accompaniment into a section slot |
| `x` | Stop playback |
| Space | Pause or resume |
| `q`, `Q`, or Ctrl+C | Quit |

## Recording workflow

1. Press `r`.
2. Press `1`–`9` for agility, or `0` for agility 10.
3. Play a progression into `Companion_In`.
4. Press `r` to stop capture and analyze.
5. The generated accompaniment is loaded into slot `9` and begins playback.
6. Press `s`, then press a configured section key to export and assign the generated MIDI.

## Song configuration

Example:

```json
{
  "bpm": 100,
  "beats_per_bar": 4,
  "sections": {
    "1": {
      "name": "Intro",
      "file": "songs/intro.mid",
      "loop": true,
      "next": null
    }
  }
}
```

Paths may be absolute or relative to `song_config.json`. Missing files are skipped with no section created for that key.

Section behavior:

- `loop: true` restarts the section after `total_ticks`
- `loop: false` ends the section or follows `next` if it names another available key
- `next` is used only after a non-looping section finishes

## Standalone bridge

The standalone clock demonstration can be started with:

```bash
python3 bridge.py
```

It opens the same virtual port names and outputs MIDI clock plus a basic C2 test bass note. It is not required by `looper.py`.

## MIDI routing in LMMS

1. Open LMMS MIDI preferences.
2. Enable `Companion_Out` as an input for routing external MIDI clock/events.
3. Connect `Companion_In` to the keyboard/controller source when desired.
4. Configure LMMS instrument tracks for channels 1–5 if matching the companion output:
   - Channel 1 is section MIDI data as authored
   - Channel 4 is strings accompaniment
   - Channel 5 is bass accompaniment

## Limitations

- Harmony analysis is heuristic and works best with sustained, clearly voiced chords.
- Tempo estimation expects distinguishable note onsets and can be octave-folded or inaccurate for very irregular timing.
- MIDI recording is not synchronized to a captured bar start; it begins with the first detected event.
- `bridge.py` and `looper.py` cannot normally run simultaneously because they share virtual port names.
- The terminal UI assumes Linux TTY APIs and is not a graphical application.
- Section export uses one MIDI track and rewrites timing to 480 PPQN.

## Troubleshooting

### Virtual port already in use

Stop duplicate Python instances, then restart `looper.py`.

### MIDI keyboard is not captured

Confirm the keyboard is connected to `Companion_In` and that `r` has entered recording setup and then started capture.

### Missing section file

Check the exact path in `song_config.json`. Relative paths are resolved from the configuration directory.

### LMMS does not receive clock or notes

Refresh MIDI device lists in LMMS and verify `Companion_Out` is connected to an enabled LMMS MIDI track/input.

## Development checks

```bash
python3 -m compileall -q -f *.py
python3 bridge.py
python3 looper.py
```

## Repository

https://github.com/TimothyMusasizi/LMMS-COMPANION-LIVE

## Future alternatives

See [Better Alternatives and Future Improvements](docs/ALTERNATIVES.md) for GUI, MIDI transport, analysis, accompaniment, state-management, and testing options.
