@echo off
title Run By Nobody — Sovereign 3-Agent Fleet (Argus Core, Aethel, Chronos)
cd /d "%~dp0"
echo Starting Run By Nobody 3-Agent Fleet Daemon...
echo Press Ctrl+C to stop cleanly.
echo.
python -u cli.py listen --all --sleep 20
pause
