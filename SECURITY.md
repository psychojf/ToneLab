# Security Policy

## Reporting a Vulnerability

If you discover a security issue, please report it privately.

Use GitHub's private vulnerability reporting: the **Security** tab of this repository, then **Report a vulnerability**. The report reaches the maintainer only.

Do not include security-sensitive details in a public issue.

## What to Include

- A clear description of the vulnerability
- Steps to reproduce the issue, with the preset file involved if there is one
- The version of AT5 Tone Lab (the release tag) and of Windows
- Any proof-of-concept needed to reproduce it

## Response Process

- The report will be acknowledged as soon as possible.
- You will be kept informed of the next steps until the issue is resolved.
- Once a fix is available, it is published as a new release, and the release notes say what was fixed.

## Supported Versions

Only the latest release is maintained.

## Scope

AT5 Tone Lab runs locally and offline. It needs no account, opens no network connection, and runs no code from the files it reads.

What it reads and writes:

- `.at5p` preset files in AmpliTube's Presets folder and in the folders named in `tonelab_config.json`. They are parsed as XML with Python's standard library. A preset is written only after the user has reviewed the change, through a temporary file that replaces the original in one step.
- Its own files beside the program: `tonelab_config.json`, the `data` folder, two SQLite databases, the `versions` folder and `tonelab_ui.json`.

It starts one other program: Windows' `tasklist`, to tell whether AmpliTube is running.

The release `.exe` is built with PyInstaller from the sources in this repository, and it is not code-signed. If you would rather not trust a binary, run it from source: it needs nothing but Python.
