# Windows desktop and packaging

[繁體中文](windows-packaging.zh-TW.md)

## Run on Windows

Extract the whole Windows x64 ZIP to one folder and open **Wavegen Tool.exe**.
Windows needs neither Python nor Node.js to run the extracted application.
The package also includes the command-line `wavegen-tool.exe` and
`wavegen-tool-webui-launcher.exe` for opening the WebUI in your browser.
Keep `wavegen-tool-webui-host.exe` and the shared `_internal` folder next to
these executables. Each desktop or launcher session owns its local WebUI Host.

The desktop tries port 8030 first and may use an available port through 8129.
To select a fixed port, run the desktop from PowerShell with
`& './Wavegen Tool.exe' --port 8031`. The browser launcher also offers port
selection in its window. In the desktop, the Wavegen Tool menu lets you reopen
the window, return to controls after an interrupted quit, or retry shutdown.
If the display process closes unexpectedly on Windows, those actions are
available from the Wavegen tray icon. Review any output warning before leaving
an instrument unattended. If startup identity verification fails, retry safe shutdown
and restart; returning to controls is not permitted for an unverified Host.

Dry-run and Sim work without an instrument. For live work, explicitly select
the hardware resource and follow the [WebUI user guide](webui/USER_GUIDE.md).
System VISA requires a separately installed vendor runtime when that backend
is used. The bundled `@py` backend supports admitted TCPIP/LAN connections.
Product Live USB requires system VISA. Help is available offline in English
and Traditional Chinese.

## Build from source

On Windows x64, install 64-bit Python 3.13 with Tcl/Tk, Node.js 22.12 or later
in the 22 series, and uv. From the repository root:

```powershell
uv sync --python 3.13 --all-extras --locked --link-mode=copy
npm --prefix desktop ci
npm --prefix desktop start
```

Source desktop resolves Python from `.venv`. Set `WAVEGEN_DESKTOP_PYTHON`
to the full path of another interpreter that has this checkout and the
`webui` extra installed. For a specific source port, use
`npm --prefix desktop start -- --port 8031`.

| Command from the repository root | Output |
| --- | --- |
| `./scripts/build_windows_bundle.ps1` | `dist/wavegen-tool/` with the three Python executables and one shared `_internal` |
| `./scripts/build_desktop.ps1` | `dist/desktop/win-unpacked/` with Electron and the shared Windows bundle |
| `./scripts/build_release.ps1` | `release/<version>/` with the Windows x64 ZIP, wheel, source distribution, and `checksums.txt` |
| `./scripts/release-acceptance.ps1` | Release files and `.tmp_tests/packaging-acceptance.json` |

Use a fresh `release/<version>/` for each release build. The ZIP extracts to
`wavegen-tool-<version>/`. Full acceptance starts
from a clean committed checkout and builds once. It installs the wheel and
source distribution in separate environments, tests the extracted Windows
executables from a path with spaces and non-ASCII characters, and runs
the hardware-free suite. Keep the notice and license files with the Windows program.
Verify the SHA-256 hashes in `checksums.txt` against the delivered files.

## Native Windows review

On the same revision, open the extracted Electron and browser launchers. Check
the window and taskbar icons at normal and higher display scaling, resize the
window, switch themes and languages, and open both offline Help pages. Run a
Dry-run and a Sim operation. Toggle simulated output on to exercise the quit
warning, return to controls, then turn simulated output off and quit. Confirm
the owned Host port closes. Try an occupied fixed port and verify that the app
reports the startup failure. Perform these checks with simulation or dry-run
selected and without a connected instrument.

The **Build Windows** GitHub Actions workflow runs on demand. Select
`build_mode` (`bundle`, `desktop`, `release`, or `release-acceptance`); the
default is `release`. The `create_draft` option defaults to off. Creating a
draft requires an explicit request on `main`, `release-acceptance` mode,
and a passing acceptance report for the same commit and artifact hashes.
Complete the native Windows review before publishing, which remains a
separate action.
