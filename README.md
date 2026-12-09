# Codex Usage Monitor

A small **Windows-native Python/PyQt6 app** showing Codex usage consumed in the
five-hour and weekly windows. Codex and its login stay inside WSL. The GUI uses
`wsl.exe` and Codex's app-server JSON protocol; it never copies your OAuth token.

## Install and run on Windows

Requirements: Windows with WSL, Python 3.10+ installed **on Windows**, and Codex
installed and signed in inside your WSL distribution. The connection probe has
been confirmed working by the project owner in Windows PowerShell.

From PowerShell in this repository:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m usage_monitor
```

Defaults match the verified setup: Ubuntu, Linux user `leowe`, and Codex at
`/home/leowe/.local/bin/codex`. Override them when needed:

```powershell
.\.venv\Scripts\python.exe -m usage_monitor --distro Ubuntu --user leowe --codex-path /home/leowe/.local/bin/codex
```

For a console-free launch, use `.\.venv\Scripts\pythonw.exe -m usage_monitor`
or the installed `.\.venv\Scripts\codex-usage-monitor.exe` launcher. The same
options work for either launcher. No automatic startup is installed.

## Behavior

- The bars show **consumed**, not remaining, usage: 25% means one quarter used.
- Fetch on startup, then every five minutes. Background refresh continues while hidden.
- Close (`X`) hides to the Windows tray. Click the tray icon or choose **Show usage**
  to restore. Choose **Exit** from the tray or **App** menu to stop.
- If no tray is available, closing keeps the window accessible; use **App → Exit**.
- Unknown usage is `??%` with disabled bars. Failed updates retain the last values
  and their local-time timestamp, marked **Stale**. Values are not cached across launches.
- A fetch has a 30-second deadline. The next scheduled refresh reconnects after a failure.
  Both expected windows must be valid before a snapshot replaces the previous one.

## Connection troubleshooting

Run this from Windows PowerShell:

```powershell
py tools/probe_wsl_usage.py --distro Ubuntu --user leowe --codex-path /home/leowe/.local/bin/codex
```

If it fails, check `wsl.exe --list --verbose`, the configured executable path,
and your Codex login inside WSL. The GUI deliberately omits raw server errors,
which could contain private information. Invoking WSL can start the distribution;
the monitor keeps an app-server connection open until exit.

## Development and validation

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

Tests cover parsing and stale state plus offscreen Qt transport, timeouts,
refresh scheduling, and tray/window behavior. Qt tests use a fake local process,
not your credentials. They skip explicitly if PyQt6 is unavailable. To run the
pure Python tests without installation, set `PYTHONPATH=src` in your environment.

Before release, check the real Windows GUI: confirm both values, close and
restore from the tray, leave it hidden through a refresh, and select Exit.
Offscreen tests cannot verify Windows Explorer's tray integration. This coding
sandbox cannot access Windows interop or install PyQt6 from the package server,
so native validation must be performed on Windows.

Source lives in `src/usage_monitor/`; tests in `tests/`; the standalone connection
probe is in `tools/`. No coverage threshold is imposed for the beta.
