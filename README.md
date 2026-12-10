# Codex Usage Monitor

A small background app that displays **Codex usage consumed** in the five-hour
and weekly windows. The Python/PyQt6 window and system tray icon run natively on
Windows. Usage is retrieved from Codex running inside WSL.

## Current status

The beta implementation includes the GUI, asynchronous usage retrieval, scheduled
refreshes, and tray controls. Windows-to-WSL usage retrieval has been verified
using the standalone connection probe. Native Windows GUI and tray validation
remain outstanding.

## Requirements

- Windows with WSL and a configured Linux distribution.
- Python 3.10 or later installed on **Windows**.
- Codex installed and signed in inside WSL, with an app-server version supporting
  `account/rateLimits/read`.
- An account response containing both the five-hour and weekly usage windows.

PyQt6 is installed with the project dependencies. No separate Windows Codex
installation or copy of the WSL authentication token is required.

## Install and configure

From Windows PowerShell in the repository folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe run.py
```

No connection flags are needed for the default setup. The app uses WSL's default
distribution and that distribution's default Linux user. It looks for `codex` on
the login shell's PATH, then checks `~/.local/bin/codex` and
`~/.npm-global/bin/codex`. Codex must already be installed and signed in there.

If you installed dependencies into the Python selected by `py`, you can launch
with `py run.py`. The package entry point `python -m usage_monitor` also works
after installation. A clone alone does not install Python, PyQt6, WSL, or Codex.

### Optional connection overrides

Find your distribution with `wsl.exe --list --verbose`. Inside that distribution,
run `whoami` to find your Linux username and `command -v codex` to find the Codex
executable path.

Set these PowerShell variables to your own values. The values below are examples:

```powershell
$WslDistro = "Ubuntu"
$WslUser = "your-linux-user"
$CodexPath = "/home/your-linux-user/.local/bin/codex"
```

All three options are optional and can be used independently. Options apply to
the current launch and are not saved. Use `--codex-path` if a custom installation
is not discovered through the login shell or standard user installation paths.

### Verify the connection

```powershell
.\.venv\Scripts\python.exe tools/probe_wsl_usage.py
```

A successful probe prints both consumed percentages and `PASS`. The probe uses
only Python's standard library and can also run with `py` before installation.
It accepts the same optional connection overrides as the app.

### Launch the app

```powershell
cd \\wsl.localhost\Ubuntu\home\your-linux-user\usage_monitor_path
```

```powershell
.\.venv\Scripts\python.exe -m usage_monitor
```

For a console-free launch:

```powershell
.\.venv\Scripts\pythonw.exe -m usage_monitor
```

To select a different WSL installation, append any of the optional flags:

```powershell
.\.venv\Scripts\python.exe run.py --distro $WslDistro --user $WslUser --codex-path $CodexPath
```

An installed `codex-usage-monitor.exe` entry point is also available in
`.venv\Scripts\` and accepts the same options. There is no standalone installer
or automatic launch at login.

## Behavior

- Two bars display `5-hour usage (Resets in …) - ??%` and
  `Weekly usage (Resets in …) - ??%`, replacing `??`
  with the consumed percentage when data is available. **25% means 25% used.**
- Usage refreshes immediately on startup, then every five minutes, including
  while the window is hidden.
- **Refresh** fetches usage immediately. Manual refresh has a five-second cooldown
  starting when clicked, and is disabled while a request is in flight. Scheduled
  five-minute refreshes continue independently.
- Reset countdowns use the server's `resetsAt` timestamps and tick locally without
  extra requests. Missing reset times show `unknown`; expired times show `0s`
  until new data arrives. A countdown reaching zero does not clear consumption.
- Closing the window with **X** hides it to the Windows system tray. Click the
  tray icon or select **Show usage** to restore it.
- Select **Exit** from the tray or **App** menu to quit. If the tray is unavailable,
  the window stays accessible and **App → Exit** remains available.
- With no successful reading, titles show `??%` and the bars are disabled.
- Failed refreshes retain the previous values and their last successful local-time
  timestamp, marked **Stale**. Both windows must validate before values are replaced.
- Requests have a 30-second deadline. After failure, the next scheduled refresh
  attempts to reconnect. Usage values are not saved across app launches.

## How it works

The app launches `codex app-server --listen stdio://` through `wsl.exe`, using the
selected distribution, user, and executable. It exchanges newline-delimited JSON
and requests `account/rateLimits/read` after initialization. Usage is selected
from the Codex bucket by window duration, rather than primary/secondary ordering.

Qt's asynchronous process signals keep polling from blocking the GUI. The
app-server connection stays open between refreshes and is closed on exit.
Invoking WSL can start the selected distribution.

Codex uses its existing WSL login. The monitor does not copy or modify its
authentication files. Raw server diagnostics are not displayed or logged by the
monitor, and tests use synthetic data rather than credentials.

## Troubleshooting

If usage is unavailable, run the connection probe first. Check that:

- The distribution appears in `wsl.exe --list --verbose`.
- The Linux username and absolute Codex executable path are correct.
- Codex runs and is signed in as that user inside WSL.
- WSL can reach the service and Codex returns both required usage windows.

The GUI deliberately shows generic connection errors rather than raw server
responses. After resolving an issue, wait for the next refresh or restart the app.

## Development and testing

Install development tooling in the Windows virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

Tests cover percentage parsing, window selection, stale-state preservation,
process communication, timeouts, refresh scheduling, and window/tray behavior.
Qt tests use an offscreen GUI and a local fake process; they skip when PyQt6 is
not installed. No coverage threshold is configured.

Validation recorded so far: fifteen parsing/state and configuration tests passed; eight Qt tests were
skipped because PyQt6 was unavailable. Ruff checks have not yet been run
successfully. Before release, run the full suite and check the actual Windows
window, close-to-tray, restore, hidden refresh, and Exit behavior. Offscreen tests
cannot verify Windows Explorer's tray integration.

## Project layout

```text
src/usage_monitor/
  app.py               Window, tray controls, and refresh scheduling
  backend.py           Asynchronous WSL/Codex protocol client
  config.py            Shared WSL defaults and executable discovery
  usage.py             Usage validation and last-successful state
  __main__.py          Module entry point
tests/                 Unit and offscreen Qt tests
tools/
  probe_wsl_usage.py   Standalone connection diagnostic
run.py                 Source-checkout launcher
pyproject.toml         Package, dependency, and Ruff configuration
```
