# Contributing to AT5 Tone Lab

Thank you for your interest in contributing. Bug reports, ideas and pull requests are all welcome.

## How to Contribute

1. Open an issue if you want to:
   - Report a bug (attach the `.at5p` preset involved if you can: they are plain XML)
   - Suggest a new feature or a new lint rule
   - Ask for help or clarification

2. If you want to contribute code:
   - Fork the repository
   - Create a branch with a descriptive name, e.g. `fix/cab-speaker-names` or `feature/lint-r11`
   - Make your changes in the fork
   - Submit a pull request back to this repository

## Code Style

- Follow the existing style of `at5core.py` and `at5_tone_lab.py`.
- `at5core.py` is the engine: it never imports Tkinter and prints nothing outside its command line. `at5_tone_lab.py` is the interface on top of it. Keep that split.
- Keep code simple and readable. Docstrings and comments say why, not what.
- In the interface, every pane is a small class registered with `@register` in one of the lists at the top of `at5_tone_lab.py`. A new pane or tab should follow that pattern rather than being wired into `MainWindow` by hand.
- Never write a preset file other than through `Store.save` (it writes atomically and records the version in the history).

## Presets are the user's data

- Nothing may be written to a preset without being shown first.
- A fix marked `auto` must never lose a value the user set. If it deletes anything, it is `asks first`.
- The file must stay loadable by AmpliTube: keep the attribute names, the order of the sections and the GUID formats (mics with dashes, speakers without) as AmpliTube writes them.

## Testing

- The test suite is not part of this repository: its fixtures are preset files that are not ours to publish.
- Before opening a pull request, run `python at5_tone_lab.py --selftest` (it opens the window on your library, opens one of your presets and exits with 0), and try your change on a copy of a few of your presets.
- In the pull request, explain how to reproduce the problem or check the fix. For a change to how a preset is written, attach the preset before and after, or the output of `python at5core.py diff`.

## Dependencies

- AT5 Tone Lab runs on the Python standard library alone. Please keep it that way: a new dependency needs a very good reason, and has to go in `requirements.txt` and `README.md`.

## Data Files

- `data/catalog.json` and `data/param_schema.json` are generated from an AmpliTube 5 install (its gear manifests and its factory presets). Do not edit them by hand.
- Hand corrections go in `data/schema_overrides.json`: display scales, renamed parameters, notes.

## GitHub Workflow

- Keep pull requests focused and small whenever possible.
- Rebase or merge from `main` if it has moved significantly.
- Include a short summary of your changes and the problem they solve.

## Documentation

- Update `README.md`, `HOW_TO.txt` and the in-app help (`HELP` in `at5_tone_lab.py`) for any user-facing change.

## Code of Conduct

By contributing, you agree to follow the project's [Code of Conduct](CODE_OF_CONDUCT.md).
