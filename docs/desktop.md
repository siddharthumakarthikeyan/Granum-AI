# Granum desktop

The current source replaces the Qt window with a standalone Electron application. Python remains the
local engine for importing, dataset versions, compute and training. The installed application opens its
own window and bundles both runtimes. A browser is only used when explicitly requested with `--browser`.

## Desktop behavior

- Custom window chrome, restored size/position, one application instance and keyboard navigation.
- Native dataset-folder selection, followed by Granum's detected-split confirmation and preflight.
- Native export save dialogs, progress and unfinished-export handling.
- Startup and recovery screens with retry and diagnostic logs; reconnect starts the engine without
  reloading an already open workspace.
- Persistent workspace storage and the existing unsaved-edit prompt. Confirmed changes remain in the
  project directory; recovery drafts belong to the desktop profile and are not a backup.
- Closing a window does not cancel engine jobs. An idle Windows engine exits; Linux engines remain
  available for CLI work. `granum app stop` refuses active jobs and waits for idle shutdown.

The workspace has a revised navy/mint visual system, a recent-project launchpad, next actions based on
recorded data, project workflow shortcuts, clearer latest-run metrics and Compute discovery. Suggestions
are explained by actual state; they are not an automatic quality score or proof of model improvement.

## Installed Linux app

For Ubuntu/Debian x64, the primary package is `granum_<version>_amd64.deb`. Use the exact qualified
filename with `sudo apt install ./granum_<version>_amd64.deb`, then open Granum from the applications
menu or run `granum open`. The package installs `/opt/granum`, `/usr/bin/granum`, the application entry
and icon. It declares the desktop libraries it needs and installs Chromium's sandbox helper with the
permissions expected for a system package.

AppImage remains an alternative for hosts permitting the Chromium user-namespace sandbox. Ubuntu's
namespace restrictions can prevent a source/portable Electron runtime from launching. Use the installed
package for those hosts. Never disable Chromium's sandbox or change system-wide namespace protections
as a launch workaround.

Before replacement or removal, finish or cancel active work, close the window, and run `granum app stop`.
The package refuses to replace files while its engine, workers or desktop are running. Project data and
training add-ons live outside `/opt/granum` and are retained when the package is removed.

## Installed Windows app

`Granum-<version>-Setup.exe` installs for the current user under `%LOCALAPPDATA%\Programs\Granum`.
Start-menu entries open **Granum** and **Granum terminal**. The terminal shortcut adds Granum to that
terminal's PATH without changing the system PATH. PowerShell can also invoke its absolute launcher:

```powershell
& "$env:LOCALAPPDATA\Programs\Granum\granum.cmd" --help
```

Finish or cancel jobs, close the desktop and run `granum app stop` before upgrade/uninstall. The installer
checks processes instead of forcibly terminating them. Signing and fresh Windows desktop qualification
are still required before describing an artifact as customer-ready.

## Terminal and SDK

```bash
granum --help
granum app status
granum open --no-window
granum app stop
```

The Python CLI/SDK remains independent of Electron:

```bash
python -m pip install -e '.[service,images,pandas]'
python -m granum --help
```

Import, automation and service options are documented in [Service and CLI](service.md). Existing
`--project-root-url` and `GRANUM_SERVICE_PORT` settings are passed through to the native launcher.

## Source desktop and packaging

Build the renderer and stage the pinned Electron runtime into an empty directory:

```bash
cd web
npm ci
npm run build
cd ..
.venv/bin/python tools/desktop_runtime.py --output desktop/.runtime
.venv/bin/python -m granum open
```

This development path requires an existing `.venv` with Granum's service dependencies and a desktop
session that permits Chromium's sandbox. The runtime helper does not alter host security settings.
`--offline` reuses already cached archives and checksums. Restage the shell after changing `desktop/`
source; the staged application is a snapshot. A development Electron installed under
`desktop/node_modules` can instead run the source directly with `npm start` in that directory.

For Ubuntu systems requiring the installed runtime, build both artifacts in a normal build environment:

```bash
bash packaging/linux/build-appimage.sh
bash packaging/linux/build-deb.sh
```

Windows builds use `packaging/windows/build-installer.ps1`. Packagers reject a reused wheel whose backend,
renderer or packaging sources differ from the checkout. Artifact manifests record the Electron archive
checksum and staged shell hash alongside Python/backend provenance. Updating `desktop/package.json`'s
version must stay in step with `pyproject.toml`.

## Migration and qualification limits

Qt/PySide6 is no longer used by the launcher. Existing confirmed project data uses the same Python engine
and disk format. Electron creates a new storage profile; uncommitted drafts from the old Qt window are
not automatically migrated. Save or export those drafts with the old build before changing runtimes.
Do not delete the old profile as part of an upgrade.

The shell keeps Node integration disabled, context isolation and renderer sandboxing enabled, validates
native IPC senders and restricts navigation/export origins. External links are limited to Granum's HTTPS
documentation hosts. Apache Arrow's current JS validators require `unsafe-eval` in the local renderer's
script CSP; removing that allowance requires replacing those validators and testing table workflows.

As of 26 October 2026, local unit tests cover launch/connection failure handling, IPC origin policy,
folder-picker flows, idle shutdown, archive verification and source matching. A real Electron window,
fresh Linux/Windows installers, GPU behavior, accessibility, display scaling and visual rendering have
not been qualified in this restricted session. There is no newly published installer. Follow
[Release qualification](release-qualification.md) before making a download available to customers.
