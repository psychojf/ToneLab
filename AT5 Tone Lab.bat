@echo off
rem Launch AT5 Tone Lab from the sources, without a console window.
cd /d "%~dp0"
start "" pythonw at5_tone_lab.py
