# AT5 Tone Lab

A desktop workbench for **AmpliTube 5** presets on Windows. It reads every `.at5p` preset AmpliTube can load, draws each one's signal chain, lets you edit any parameter against what the factory presets do with that knob, checks presets for mistakes (lint), compares two presets parameter by parameter, and keeps every version you save.

AmpliTube presets are plain XML, and AmpliTube's own browser shows you one preset at a time. Tone Lab shows the whole library, so you can find every preset that uses an amp, spot a preset that will load wrong, or fix the same thing in fifty presets at once, and it always shows you a change before writing it.

![The main window: the library, the signal chain of the open preset, the amp's knobs against the factory ranges](1.png)

> AT5 Tone Lab is an independent tool. It is not affiliated with, endorsed by or supported by IK Multimedia. AmpliTube is a trademark of IK Multimedia Production srl.

## Features

### The library

- **Every preset in one list.** Your own presets and the factory ones, with their chain layout and a lint badge on each row
- **Search that knows what a preset contains.** `amp:mesa`, `cab:"brit 8000"`, `fx:`, `mic:`, `ir:` (a custom IR file name), `chain:Chain12`, `tag:metal`, `p:Drive>7`, `is:lint`, `is:multiamp`, `is:tonex` (the TONEX amp or the TONEX Stomp), and `-` in front of any of them to exclude. Plain words also find a TONEX capture by its name
- **Source filter.** *mine* (your editable presets), *factory* (read-only, as AmpliTube installed them) or *workspace* (extra folders you add)

### The preset

- **The signal chain as AmpliTube routes it.** Input, Paths A, B and C, and Master, with each block coloured by kind (effect, amp, cab). A block outside the live path of the chain layout is greyed, so you see what you actually hear
- **Edit in place.** Click a block for its parameters. Double-click to bypass. Right-click to move, replace or remove it, or to add gear to a section
- **Every knob against the factory presets.** A green stretch under each slider shows where the factory presets keep that knob (5th to 95th percentile), with a tick and a button for their median
- **Gains in dB.** Linear gains are shown and typed in dB, not as AmpliTube's raw 0..1 values
- **Mics and speakers by name.** A cab's mics and speakers are picked by name (Dynamic 57, Brit V1...), and the preset still stores the GUID exactly as AmpliTube writes it
- **Cabs and Custom IRs.** Right-click a cab to replace it with another one, to load a `.wav` impulse response into it as a Custom IR (mono or stereo, any sample rate, resampled to 44.1 kHz and cut to the 2048 samples AmpliTube stores), or to export a Custom IR back to a `.wav`
- **Mixer, Meta and XML tabs.** The preset's Input and Output levels in dB and the studio mixer, the browser tags (Style, Type, Artist, keywords...) and the raw XML

### Lint: what looks wrong, and whether it can be fixed

![Lint: five findings on a preset, one selected, the line under the list saying what its fix does](3.png)

Each finding says how it gets fixed:

| Fix | Meaning |
|---|---|
| **auto** | Safe. *Fix all auto* applies every one of them, and nothing you set is lost |
| **asks first** | The fix deletes something, so it shows what it deletes and asks |
| **by hand** | No automatic fix. The line under the list says what to change |

| Rule | Finds | Fix |
|---|---|---|
| R01 | A file that cannot be read | by hand |
| R02 | Gear that is not in AmpliTube's catalogue | by hand |
| R03 | A parameter no factory preset has for that gear | auto when it has a factory name, otherwise asks first |
| R04 | Parameters the gear normally has are missing | auto |
| R05 | An amp carrying another amp's parameters | asks first |
| R06 | A Custom IR cab without its IR data, or with data of the wrong size | by hand |
| R07 | TONEX with its own cab and the cab section both on, or both off | auto |
| R08 | A value far outside the factory range | by hand |
| R09 | The same GUID as another preset file | auto |
| R10 | An empty Style or Type tag | by hand |
| R11 | A slot of AmpliTube's MIDI Program Change list (`ProgramChangePresetList.ik`) that points to a missing preset | by hand |

R11 is about the Program Change list, not about one preset: the status bar counts the broken slots, and its tooltip lists them.

### Saving, history, comparing

- **Nothing is written before Save, and every save shows what it writes.** Each change with its before and after, and a note you can attach
- **Every version is kept.** The History pane lists every saved version of the open preset. Diff one against the preset as it is now, or two against each other (Ctrl+click the second); restore or fork any of them. A restore is itself undoable
- **A baseline on first sight.** The first time Tone Lab sees one of your presets it records it as is, so even your first save can be undone
- **Factory presets are read-only.** Fork one (Ctrl+D) to work on a copy with its own GUID
- **Compare any two presets.** Both chains side by side, the blocks that differ outlined in red, and every parameter that differs in a table
- **Batch.** Fix a lint rule, copy a section of the open preset, or set a tag, on every preset you selected, previewed preset by preset before anything is written
- **AmpliTube is watched.** When AmpliTube is running it keeps the loaded preset in memory and its next save overwrites yours. The status bar says when it runs, and the save dialog warns you

## Screenshots

| | |
|---|---|
| ![A cab: speakers and mics picked by name](2.png) | ![The review before a save](4.png) |
| **A cab** - speakers and the room mic picked by name, the stored GUIDs untouched | **Save** - the three changes about to be written, before and after |
| ![Two factory presets compared](5.png) | ![The help window](6.png) |
| **Compare** - two presets side by side, what differs outlined in red, every changed parameter below | **Help (F1)** - everything that is not obvious, on one page |

## Download

Get `AT5-Tone-Lab.zip` from the [latest release](https://github.com/psychojf/ToneLab/releases/latest), unzip it into a folder of its own (your Documents or Desktop, not Program Files), and double-click `AT5 Tone Lab.exe`.

Keep the files of the zip together. The program reads `tonelab_config.json` and the `data` folder beside itself, and writes its index, its version history and its window layout there too.

Windows SmartScreen may warn about an unsigned program the first time: *More info*, then *Run anyway*.

## Setup

Tone Lab finds AmpliTube's presets through `tonelab_config.json`, beside the program:

```json
{
  "presets_dir": "~/Documents/IK Multimedia/AmpliTube 5/Presets",
  "user_dirs": ["."],
  "workspace_dirs": [],
  "house_rules": false
}
```

| Key | What it is |
|---|---|
| `presets_dir` | AmpliTube 5's Presets folder. `~` is your user folder, and `%VARIABLES%` are expanded. If your Documents folder is in OneDrive, use `~/OneDrive/Documents/IK Multimedia/AmpliTube 5/Presets` |
| `user_dirs` | The folders, relative to `presets_dir`, that hold **your** presets: those are editable. `"."` is the Presets folder itself (its own files, not its sub-folders), which is where AmpliTube saves yours. Every other folder is treated as factory and opened read-only. Add a sub-folder name if you keep your presets in one |
| `workspace_dirs` | Extra folders, outside AmpliTube, to list and edit as well. Relative paths start from the config file |
| `house_rules` | `true` adds three informational lint rules (H01 to H03), the author's own conventions. Leave it `false` |

If the Presets folder is not found, the program says so in a box at start.

## Requirements

- Windows 10 or 11
- AmpliTube 5, for the presets
- To run from source: Python 3.12 or newer (tested on 3.12 and 3.14). Tkinter ships with Python on Windows. Nothing else

## Running from Source

```
python at5_tone_lab.py
```

or double-click `AT5 Tone Lab.bat`, which starts it without a console window.

## Building the Executable

```
pip install -r requirements.txt
python -m PyInstaller --noconfirm --distpath . --workpath build "AT5 Tone Lab.spec"
```

The `.exe` lands in the project folder, next to `tonelab_config.json` and `data\`, which it reads at run time. To ship it, zip it with those two, `HOW_TO.txt` and `LICENSE`.

## Command Line

`at5core.py` is the whole engine, with no interface and no dependency, and it has a command line of its own:

```
python at5core.py search "amp:mesa is:lint"
python at5core.py show "Modern Rhythm"
python at5core.py lint "Modern Rhythm" --fix R04
python at5core.py lint pc
python at5core.py diff "High Gain" "Boosted Gain"
python at5core.py set "Modern Rhythm" AmpA.Ch3Gain_MesaDualRectifier=7
python at5core.py history "Modern Rhythm"
```

`python at5core.py --help` lists the rest: `index`, `restore`, `fork`, `schema`.

## Project Structure

```
at5_tone_lab.py       the Tkinter interface
at5core.py            preset model, catalogue, schema, lint, diff, index, version store, CLI
AT5 Tone Lab.spec     PyInstaller build
AT5 Tone Lab.bat      start from source without a console
tonelab_config.json   where the presets are
tonelab.ico           the icon
data/
  catalog.json          AmpliTube's gear: GUID, kind and name of every amp, cab, effect, mic and speaker
  param_schema.json     what the factory presets do with each gear's parameters: names, ranges, medians
  schema_overrides.json hand corrections to the schema: display scales, renamed parameters, notes
```

Written at run time, beside the program: `tonelab_index.sqlite` (the library index), `tonelab_journal.sqlite` and `versions\` (every saved version), `tonelab_ui.json` (window places, dividers and column widths).

## Data Sources

- `data/catalog.json`: gear names and GUIDs, read from the gear manifests that AmpliTube 5 installs
- `data/param_schema.json`: statistics computed from AmpliTube 5's factory presets

Neither holds any audio, impulse response or amp model data. Tone Lab reads and writes preset files, reads AmpliTube's Program Change list, and reads or writes a `.wav` only when you pick one for a Custom IR. It never touches AmpliTube itself, and it never goes online.

## Usage

See [HOW_TO.txt](HOW_TO.txt) for a walkthrough, or press F1 in the program.

## Accessibility

What works with the keyboard, colour and display scaling, the known gaps (the window is not usable with a screen reader yet), and the command-line alternative: [ACCESSIBILITY.md](ACCESSIBILITY.md).

## License

[MIT](LICENSE)
