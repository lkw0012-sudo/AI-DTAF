# DTAFAI 2.1.1 for Windows

Choose **View → Dark mode** to switch appearance immediately, or choose **Settings → Appearance → Dark** and Save. The preference is remembered on this computer. Light mode remains available. Report previews follow the theme; exported reports keep their original formatting.

Use **Text size** beside Save or **View → Text size** to choose 90–150%. The setting is saved on this computer. Pathway cards scale with the text, and the inspector scrolls when needed.

Extract the complete portable ZIP, then double-click **DTAFAI/DTAFAI.exe**.
Keep `_internal` beside the executable. Python is included; end users do not install Python or pip.

Version 2.1.1 adds a numbered pathway, direct DTC substep navigation, visible Checklist/DEMA
choices, and reviewed simulation decision branches. Use Go to next step to find the next
input, review or generation action. The previous 4R response repair is included.

The application handles incomplete 4R AI responses. New desktop assessments identify each criterion,
require the complete set, and automatically retry invalid responses up to twice using the original
evidence. Omitted assessments are never silently filled with zero. Existing saved assessments remain
readable. Close the previous application, open this version, and load your saved assessment.

Local AI requires a separately installed/running Ollama and a downloaded model.
Settings → Refresh discovers installed models and gives recovery instructions if unavailable.
Cloud mode works without Ollama. Choose it explicitly, enter a model and session API key,
and enable cloud consent. Test connection sends only a fixed test prompt.

The numbered pathway stays visible while you work. Click a DTC substep directly or choose it
in the inspector. Review generated artifacts, edit structured records if needed, and Approve before
continuing. Refresh affected pauses at review/evidence checkpoints; click it again after
approval. Choose Evidence on Capability Feasibility for either Checklist or DEMA.
New outputs retain revision history and explicit source IDs. Legacy assessments remain readable
and are identified as unvalidated; regenerate them to capture the new record contracts.

Implementation constraints are optional, available from Starting Input and Build Guide.
The guide includes traceability, constraints and source approval states. Preview preserves an
older guide when stale; refresh it before exporting.

Diagnostics/work files use `%LOCALAPPDATA%/DTAFAI/DTAFAI`. About → Open log directory opens
that directory. Assessments are saved to the location you choose. Cloud credentials are
session-only and must be entered again after restarting. Never paste keys into assessment fields.

## Rebuild (developer only)

Use Windows x64 and CPython 3.12.14. From the repository root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1 -Python C:\Path\To\Python312\python.exe
```

The script creates `.venv-build`, installs exact versions from `packaging/requirements-windows.lock`,
runs tests, creates the icon, cleans only named build products, packages a windowed executable,
checks runtime/resources and excluded files, and creates `dist/DTAFAI-2.1.1-win64.zip`.
It also runs `scripts/smoke_windows.ps1` against the actual executable in a fresh temporary
working directory with only Windows system paths, and requires the checks to pass before
archiving. Evidence is copied to `build/release-verification`.
Subsequent offline builds can use `-SkipInstall` with that prepared environment.
PyInstaller uses its Qt hooks for native libraries, WebEngine resources and platform plugins.
Application data uses an explicit allowlist; archived assessments, examples, test fixtures,
local secrets, credentials and model weights are excluded.
The DLL search path is isolated during packaging to prevent unrelated developer tools from
injecting incompatible libraries. Verification rejects a bundled `icuuc.dll`; Qt uses the Windows ICU API.

Optional installer: install Inno Setup 6, then run `ISCC.exe packaging\DTAFAI.iss` after the
portable build. This defines per-user installation, Start Menu entry, optional Desktop shortcut
and uninstall. The portable build does not require Inno Setup.

## Verification

`DTAFAI.exe --smoke-test C:\Temp\DTAFAI-smoke` runs the application with real Qt, renders the
framework, tests new/save/open, settings, unavailable Ollama, optional available Ollama discovery,
synthetic XLSX import, checklist, deterministic report compilation/export and WebEngine preview.
It writes a JSON result and screenshot, then exits. No cloud calls or model generation occur.
Run from outside the repository with PATH containing only Windows system directories to test
independence from installed Python. A clean Windows 10/11 VM remains the recommended release
qualification; an isolated process on the developer host does not establish compatibility with
every machine. This build is unsigned and has no SmartScreen reputation.

The software uses PySide6/Qt and other third-party components. Their distribution metadata and
license texts are retained in the bundle where supplied by packaging hooks; see THIRD_PARTY.txt.
