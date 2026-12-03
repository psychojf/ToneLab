# Accessibility Statement

AT5 Tone Lab should be usable by every guitarist who edits AmpliTube presets. This page says plainly what works today, what does not, and what to use instead, so nobody has to find the gaps by trial and error.

## Status

AT5 Tone Lab has not been formally audited. Measured against WCAG 2.2 level AA as applied to desktop software (WCAG2ICT), it **does not conform**. The main barrier is that the window cannot be used with a screen reader. The command line, `at5core.py`, is plain text and does not have that barrier.

This statement covers release V1.0 on Windows 10 and 11, and was written on 2026-12-03.

## What works

### Keyboard

- **Tab and Shift+Tab** move through the Source list, Compare, Batch, the library list, the tabs, the toolbar buttons, the Lint and History lists with their buttons, and every parameter of the selected block: each knob has a text box beside it, and on/off switches and choice lists are standard controls.
- **The library is keyboard-driven.** The arrow keys move through the presets, and the preset under the cursor opens.
- **Every knob can be typed.** Type a value in the box next to the slider and press Enter.
- **The gear picker is keyboard-driven.** Type to filter, Up and Down to choose, Enter to pick.
- **Shortcuts** cover the main commands: Ctrl+F search, Ctrl+S save, Ctrl+Z and Ctrl+Y undo and redo, Ctrl+D fork, Ctrl+B bypass the selected block, Alt+Left and Alt+Right move it, Ctrl+1 to Ctrl+4 the tabs, F5 rescan, F1 help.
- **Dialogs:** Esc closes every dialog, and Enter confirms the prompts, the gear picker and the save review. The compare window closes with Alt+F4, and in the batch preview Tab reaches Apply.
- **Lint takes you to the problem.** Selecting a finding and pressing *Show* selects its block in the chain, without the mouse.

### Colour and contrast

- **Colour is never the only signal.** Each block shows its gear name and its section (AmpA, CabB, StompB1...), which tells its kind. A bypassed block also has its Bypass box ticked in its parameters. The blocks outlined in red in a comparison are listed in a table under it. Lint severity is written out in the line under the list and in the pane's header ("4 warnings, 1 info"). The library's lint column uses letters (E for errors, W for warnings). The factory range of a knob is also written next to it ("factory 0 - 7.472"), and AmpliTube's state is written in the status bar ("AmpliTube: not running").
- **Main text has high contrast.** Body text is 11:1 to 16:1 against its background, and dimmed labels are at least 5.5:1, above the 4.5:1 that WCAG AA asks for.

### Display

- The window, and each divider inside it, can be resized and dragged. The layout is remembered between sessions.
- Nothing moves, blinks or flashes. Nothing is signalled by sound alone, and nothing has a time limit.
- Nothing is written to a preset without a review window first, and every saved version can be restored, so a mistake made with the keyboard or the mouse can always be undone.

## Known limitations

| Limitation | Effect | What to do instead |
|---|---|---|
| **No screen reader support.** Tkinter does not expose its controls to Windows accessibility interfaces: seen through UI Automation, the window is a set of unnamed panes, so screen readers such as Narrator, NVDA or JAWS find nothing to read but the window title. | The window cannot be used without sight. | Use the command line (below). |
| **The menu bar needs the mouse.** Alt+F and the other Alt+letter keys do not open the menus. | Commands found only in the menus cannot be reached from the keyboard. | Most menu commands have a shortcut or a button. Those without: *Compare* and *Batch* are buttons above the library, reachable with Tab. |
| **Selecting a block in the chain needs the mouse.** The chain is a drawing, not a set of controls, and there is no key to move from block to block. | Without a mouse, a block's parameters can be reached only through a lint finding (*Show*). | Use the command line `set` command to change a parameter. |
| **Tooltips appear on hover only.** | Their extra detail cannot be read from the keyboard. | The help window (F1) explains everything the tooltips do. |
| **Some text is below 4.5:1 contrast.** These are the placeholder hint in the empty search box (2.4:1), white text on green cab blocks (4.4:1), labels on bypassed blocks (4.4:1), and disabled buttons. | Harder to read for people with low vision. | The block names are repeated in the parameter header when the block is selected. |
| **One dark colour theme, fixed.** The colours do not follow Windows contrast themes or light mode. | People who need a high-contrast or light theme do not get one. | None in the window. The command line follows your terminal's colours. |
| **No text size setting of its own.** The program does not declare itself DPI-aware, so Windows enlarges the whole window when display scaling is above 100% (Settings, Display, Scale). | Text grows with Windows scaling, but can look slightly soft. | Raise Windows display scaling. |

## The command line

`at5core.py` does the work of the window as plain text in a terminal. Screen readers, braille displays, terminal zoom and your own colour scheme all work with it.

| To | Type |
|---|---|
| Find presets | `python at5core.py search "amp:mesa is:lint"` |
| Read a preset's chain, block by block | `python at5core.py show "Modern Rhythm"` |
| See what looks wrong | `python at5core.py lint "Modern Rhythm"` |
| Apply a fix | `python at5core.py lint "Modern Rhythm" --fix R04` |
| Change a parameter | `python at5core.py set "Modern Rhythm" AmpA.Ch3Gain_MesaDualRectifier=7` |
| Compare two presets | `python at5core.py diff "High Gain" "Boosted Gain"` |
| List the saved versions, with their ids | `python at5core.py history "Modern Rhythm"` |
| Put a version back | `python at5core.py restore "Modern Rhythm" 206b978c` |
| Copy a preset under a new name | `python at5core.py fork "Modern Rhythm" --name "Modern Rhythm 2"` |

`python at5core.py --help`, and `--help` after any command, list every option. The command line needs Python 3.12 or newer, and nothing else.

## How this was checked

- **Keyboard:** the Tab order walked through in the running window, with no preset open and with a block selected. Alt+letter tested with real key presses.
- **Screen readers:** the window's UI Automation tree inspected. It holds unnamed panes only.
- **Contrast:** every text and background colour pair in the code measured with the WCAG 2 contrast formula.
- **Colour:** each colour signal checked for a text equivalent.

## Feedback

If something here stops you from using AT5 Tone Lab, or this statement is wrong, please [open an issue](https://github.com/psychojf/ToneLab/issues/new/choose) with "Accessibility" in the title. Say what you were trying to do and what you use (keyboard only, a screen reader, magnification, display scaling...). Reports like this are treated as bugs, not feature requests.

The known limitations above are the first candidates for fixing. Keyboard access to the menus and to the chain are the next steps.
