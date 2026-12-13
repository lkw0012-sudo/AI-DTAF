# DTAFAI v2.1.1 release verification

This release combines the current desktop source, complete 4R response validation and bounded repair, numbered pathway navigation, light/dark appearance, and adjustable text size.

## User-visible behavior

- Text size offers 90%, 100%, 110%, 125%, and 150%, persists locally, and works with both themes.
- Controls, dialogs, the inspector, pathway and report preview follow the preference. Exported report formatting and assessment data are unchanged.
- Pathway cards and click targets scale together. The inspector scrolls on smaller windows.
- DTC substeps, Checklist/DEMA choices, and approved simulation routes follow the pipeline sequence.
- 4R requires complete criterion IDs and scores. Invalid responses receive up to two repair attempts; missing results are never silently scored as zero.

## Validation

The release build runs all 110 automated tests, including Qt interactions, appearance persistence, scaled click targets, small-window access, Checklist/DEMA workflow replays, and 4R repair checks. These tests use fixtures and mocked model responses; they do not establish the engineering correctness of recommendations.

The packaged-app smoke check exercises new/save/open, pathway navigation, theme changes, Checklist, XLSX import, guide compilation/export, local WebEngine report preview, and clean exit. Missing Ollama is handled explicitly; model discovery succeeds only when Ollama is available.

Build evidence is generated under `build/release-verification`. The Windows ZIP includes Python and Qt; it must be extracted with its `_internal` directory intact. The release includes a SHA256 checksum for `DTAFAI-2.1.1-win64.zip`.

Rebuild using `scripts/build_windows.ps1`; see [Windows instructions](WINDOWS_RELEASE.md).
