# Changelog

## V1.1 - 2026-12-08

- Cabs: right-click to replace a cab, load a `.wav` impulse response as a Custom IR (mono or stereo, any sample rate, resampled to 44.1 kHz), or export a Custom IR to a `.wav`. Standard library only
- Mixer tab: the preset's Input and Output levels in dB
- History: Ctrl+click two versions to compare them with each other
- Lint R08 is quieter: a minimum margin per kind of value (knob, dB, Hz, ms), so a factory range that is a single value no longer flags every change; real ranges for 6 Band EQ, 7 Band Graphic, Parametric EQ 3, Pre EQ 3 and White 2A
- Lint R11: slots of AmpliTube's MIDI Program Change list that point to a missing preset, counted in the status bar and in `python at5core.py lint pc`
- Search: TONEX capture names are found by plain words; `is:tonex` includes the TONEX Stomp
- Fix: AmpliTube detection failed when Python ran in UTF-8 mode on a non-English Windows

## V1.0 - 2026-12-03

First public release.

- Library of every preset AmpliTube 5 can load, with search terms for gear, chain layout, tags, parameters and lint (`amp:`, `cab:`, `fx:`, `mic:`, `ir:`, `chain:`, `src:`, `tag:`, `is:`, `p:`)
- Signal chain drawn as AmpliTube routes it, edited in place: select, bypass, add, move, replace and remove gear
- Parameters against the factory presets: the 5th to 95th percentile range and the median of every knob, linear gains in dB, mics and speakers picked by name
- Mixer, Meta and XML tabs
- Lint rules R01 to R10, each finding saying whether its fix is automatic, asks first, or is done by hand; Fix all auto
- Review of every change before a save; every saved version kept, with diff, restore, fork and keep
- Compare two presets: both chains side by side and every parameter that differs
- Batch operations on selected presets, previewed before anything is written
- Warning when AmpliTube is running, since it keeps the loaded preset in memory
- Command line in `at5core.py`: index, search, show, lint, diff, set, history, restore, fork, schema
