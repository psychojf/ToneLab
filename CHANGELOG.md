# Changelog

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
