# DTAFAI 2.1 implementation and release verification

Verified on Windows 11 x64 (10.0.26200), September 12, 2026.

## Implemented behavior

The former eleven-card execution DAG is replaced by eight interactive DTAF framework blocks.
The canvas follows the supplied DTAF guideline figure: Starting Input; blue DTC and magenta
Capability Feasibility; orange What We Build; yellow Digital Twin V, orange 4R and gray 4S;
and the final Digital Twin Build Guide. Fixed conceptual coordinates are separate from the
unchanged execution dependency graph. Wheel zoom, pan, Fit and 100% are available.
High-level status aggregates internal outputs, with visible badges/borders and running animation.

DTC's five steps live in its inspector selector. Inspector tabs expose Overview, Inputs / Decisions,
Outputs, Traceability, History and previous Versions. Capability Feasibility remains one block
with a visible Checklist/DEMA method. DEMA labels describe imported source analysis, not a new
DEMA elicitation implementation. Source evidence links open the relevant source viewer.

The existing Project object remains canonical assessment state. Output is now a compatibility
alias for Artifact: stable artifact ID, framework/type/title, schema and revision, content,
timestamps, generated-by, provider/model, upstream IDs/revisions, validation and review metadata.
`current_artifact_refs` exposes current revision references without copying content.
Schema-1 projects migrate to schema 2 with explicit legacy validation warnings.

New DTC requirements and mappings are generated as structured records. JSON Schema validation
and semantic checks reject missing fields, duplicate or unknown IDs and unsupported source IDs.
Existing deterministic capability priority floors remain active; floor-added mappings without
requirement evidence are explicitly uncertain. Desktop framework responses are schema-checked
before normalization; 4R gate coverage/scores and 4S level coverage receive semantic checks.
These checks do not establish factual or engineering correctness.

New AI artifacts and feasibility assessments require explicit human approval before dependent
execution. Uncertain evidence remains visible when acknowledged. Edits create new revisions;
generation, edits and approvals have timestamped audit events and all previous revisions remain.
Prerequisite checks run before discovery/model calls; inspector links route to missing inputs.
Stale propagation retains prior outputs and their reasons, and Refresh affected follows only
the actual dependency chain, pausing at review/evidence checkpoints.

Trace records connect PROBLEM-001 → BR IDs → CAP IDs → FEAS IDs → supported 4R levels/actions.
Exact existing-action references can link 4S/DTV records to 4R actions. Where record-level
association is unavailable, the UI explicitly shows artifact-level provenance instead of
inventing a relationship. Guide BUILD records identify included source records; the exported
guide includes a trace appendix, source approval states and optional user implementation
constraints. This is not a full requirements-verification or SysML system.

Local/cloud modes remain explicit. Settings adds a cloud connection test using a fixed test
prompt and a recoverable unavailable-Ollama display. Session credentials are excluded from
project/config serialization. About opens the per-user log directory. The production demo is
fictional; the archived CNC assessment is excluded from the executable.

## Principal files

- `dtafai/core/frameworks.py`: conceptual DTAF layout and aggregated status.
- `dtafai/ui/framework_canvas.py`, `inspector.py`, `main_window.py`: canvas, navigation and review UI.
- `dtafai/core/project.py`, `contracts.py`, `services.py`: artifacts, state, validation, traceability and adapters.
- `dtafai/llm/client.py`, `providers.py`, `ui/settings.py`: scoped strict validation and AI configuration.
- `packaging/DTAFAI.spec`, `version_info.txt`, `requirements-windows.lock`: locked windowed distribution.
- `scripts/build_windows.ps1`, `smoke_windows.ps1`, `verify_windows_bundle.py`: reproducible build and release checks.
- `dtafai/ui/release_smoke.py`: synthetic, offline packaged UI/resource/report qualification.
- `packaging/DTAFAI.iss`: optional installer recipe; Inno Setup was not installed, so no Setup.exe was built.

## Test evidence

- Baseline: 73 tests passed before implementation.
- Final suite: 83 tests passed in the clean build environment.
- Regression coverage includes both DEMA and Checklist through the existing real report pipeline,
  with replayed model responses. Archived fixtures were updated to explicitly provide fields
  that the old normalizer silently coerced or supplied.
- Added checks cover stable IDs/revisions, trace links, provider provenance, approval gates,
  uncertain mappings, preflight before AI, state round trips, stale propagation, refresh order,
  optional constraints, major-node/inspector selection, cloud test privacy and missing Ollama.
- Live local requirements generation with qwen2.5:7b produced 36 structurally/semantically valid
  records from fictional input; the output remained NEEDS REVIEW and blocked dependent execution.
- Live capability generation initially proposed an unknown requirement ID and was rejected.
  Generation now constrains references to the actual requirement IDs using the provider's
  structured-output schema. A repeat live local test produced 14 valid capability mappings;
  these also remained NEEDS REVIEW with dependent execution blocked.
- Source Qt smoke passed: new/save/open, settings, missing and available Ollama discovery,
  synthetic XLSX import, checklist, guide compilation/export and WebEngine preview.
- Final packaged smoke passed with `frozen: true`, Windows Qt platform, no Python paths,
  working directory outside the repository, every above smoke check successful, exit code 0.
- The actual portable ZIP was then extracted outside the repository and that copy passed the
  same isolated smoke test. No installed Python was used by either executable test.
- PE subsystem is Windows GUI (2), product DTAFAI, file version 2.1.0. ZIP CRC verification passed.
- The build checks 3,027 files before archiving; the ZIP contains 3,028 files including its hash manifest.

An initial packaged startup failed because the developer PATH caused PyInstaller to collect
Poppler's incompatible ICU DLL. The build now isolates PATH during binary discovery and rejects
a bundled icuuc.dll. Qt correctly uses the Windows ICU API. The final executable and extracted
ZIP both passed after this correction.

## Distribution

- Executable: `dist/DTAFAI/DTAFAI.exe` (keep `_internal` alongside it).
- Portable ZIP: `dist/DTAFAI-2.1.0-win64.zip`.
- Final archive size and checksums: `build/release-verification/distribution.json`.
- Packaged evidence: `build/release-verification/smoke-result.json` and `framework.png`.

Exact command used for the final rebuild after installing locked dependencies:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1 -SkipInstall
```

First build with this workspace's Python:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_windows.ps1 -Python ".\.venv\Scripts\python.exe"
```

## Remaining limits

No clean Windows VM or separate physical Windows 10 machine was available; process isolation
and extracted-bundle testing are the strongest checks performed. The EXE is unsigned. No real
cloud API request or full live-model assessment was performed for this release; cloud transport
is mocked, and packaged report tests use synthetic framework fixtures. Ollama/models remain
external. Legacy prose lacks record-level lineage until regenerated. Structured JSON editors
for new DTC records are functional but more technical than the older catalog/block editors.
Large revision histories and retained work directories can increase disk use; there is no
automatic cleanup or autosave. Installer generation is optional and was not performed.
