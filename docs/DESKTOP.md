# DTAFAI desktop workspace

## Install and launch

From the repository root, with Python 3.10 or newer:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[desktop]"
python DTAFAI.py
```

Other entry points:

```powershell
python DTAFAI.py --demo
python DTAFAI.py --project assessment.dtaf.json
python DTAFAI.py --cli
python DTAFAI.py --gui --help
python -m dtafai
```

The default desktop launch performs no network request or model discovery. `DTAF.py` retains its original CLI behavior; all previous CLI arguments remain available. Running a legacy argument such as `--feasibility-method dema` selects CLI mode automatically. The GUI and CLI call the same DTC prompt/completion operation, capability catalog, feasibility scoring, DEMA interpreter, 4R/4S/DTV stage functions and report renderer.

## Working with an assessment

Use **Text size** at the top of the window or **View → Text size** to choose 90%, 100% (default), 110%, 125%, or 150%. Text in controls, dialogs, the inspector, pathway and report preview updates immediately. The preference is remembered on this computer and works with both light and dark mode. Pathway cards grow with their text; scroll or pan to see the rest. Canvas zoom remains a separate control. This viewing preference does not modify assessment data or exported report formatting.

1. Choose **New**, select **1 Define the use case**, then **Enter inputs**. Supply an assessment name, sector and problem statement. Both sector and problem are required.
2. Open **Settings** to select the AI execution environment and model.
3. Select a framework card. Its inspector shows purpose, dependencies, status, output tabs and available actions. **Run** executes only that stage. **Refresh affected** presents the missing/stale stages in dependency order and runs the accepted plan. It pauses when evidence requires user input.
4. Inspect the output; use **Edit** where available, and **Approve** after your engineering review. Approval is separate from generation.
5. At **3 Capability feasibility**, click **A Answer checklist** or **B Import DEMA**. They are alternatives within one pipeline. DEMA imports evidence prepared externally.
6. Continue through **4 4R + build instructions**, **5 Simulation required?**, and **6 DTV**. The 4S assessment records Yes, No, or Partial. Approve the result to highlight its route: Yes/Partial includes a simulation plan; No proceeds to DTV without simulation work. DTV still consumes the recorded 4S decision.
7. **Save** or **Save as** stores the assessment. **Reports** opens the current or previous build-guide preview. Export creates a new folder containing the HTML guide, supporting files and `review_status.json`.

The **Go to next step** banner directs you to the next input, generation, evidence or review checkpoint. It navigates without running or approving anything. DTC rows are directly clickable; its inspector also retains the substep selector. The final deliverable is **7 Digital twin build guide**.

The canvas has a user-guided phase and an analytical phase. Scroll vertically to follow the pathway; use Ctrl + wheel or +/− to zoom, Fit for the complete overview, and drag empty space to pan. The initial view uses a readable scale. The splitter resizes the inspector; **View → Show inspector** can hide it for a larger pathway view. A spinner and bottom progress bar indicate execution. Draft, stale and failed simulation decisions never activate a route.

## States, revisions and review

| State | Meaning |
|---|---|
| NOT READY | Required current upstream outputs or evidence are missing. |
| READY | Required inputs exist; execution is available. |
| RUNNING | A background task is executing this stage. |
| NEEDS REVIEW | A current output exists but is not approved. |
| COMPLETE | The user explicitly approved the current revision. |
| STALE | An actual upstream dependency or evidence input changed. The inspector explains why. |
| ERROR | Execution failed. Previous output remains available; Retry is available when dependencies are current. |
| DISABLED | The domain model has disabled a stage; it cannot execute. This is reserved for future workflow variants. |

**Review policy:** newly generated engineering artifacts pause downstream execution until explicit approval. Feasibility evidence has its own checkpoint. Generation never grants approval; user edits create a new unapproved revision. Legacy imported drafts retain their migration warning and should be regenerated to capture structured record links. Stale/error outputs cannot feed subsequent execution. Approval is an engineering decision, not proof of correctness.

Each canonical Artifact records a stable ID, framework/type/title, schema version, revision, content, timestamps, provider/model, generation attempt, validation status, upstream artifact IDs/revisions, trace records, review warnings and approval. All previous revisions are retained. **History** shows provenance and timestamped generation, correction and approval events; **Versions** shows older content. Assessment State is the Project object; `current_artifact_refs` exposes current revisions without duplicating engineering content.

New requirements and capability mappings use schema-validated structured JSON editors, preserving BR IDs, capability IDs, source requirement IDs, rationale and evidence/confidence. Legacy requirements retain their block editor and legacy capability selections retain the catalog editor. Narratives use a text editor. 4R/4S/DTV assessments use typed field editors and semantic checks. Validation checks structure and supported identifiers; it does not certify engineering claims. Feasibility conclusions are changed through source evidence rather than rewriting calculated readiness.

Edits create a new revision and invalidate descendants. The graph tracks DTC outputs separately: editing deep dives does not invalidate capability selection, CPT or feasibility. Refresh skips current outputs, resolves needed ancestors, and processes affected stages topologically. A reviewed plan warns before replacing user edits. Failure stops the remaining plan and preserves earlier outputs. **Stop after current** cancels queued work; an in-flight HTTP call finishes or reaches its configured timeout before shutdown.

## Checklist

The graphical checklist uses the existing deterministic fallback questions, display sanitization and exact hard-gate scoring. The CLI still supports its additional model-generated question and High Value extension options. The desktop currently screens Essential capabilities using stable questions, so users can reliably resume and revise responses.

Choose Yes or No for each prerequisite; hard gates are labelled. The list shows per-capability completion, and Back/Next retains answers. Explicitly skipping a capability leaves readiness unknown. Closing the dialog preserves partial answers in the project; save the assessment to retain them across application restarts. **Complete & assess** becomes available when every selected Essential capability is answered or explicitly skipped. Existing responses are preserved when the capability selection changes; newly selected capabilities require answers.

## DEMA

Choose **Evidence → DEMA**, browse to `.xlsx` or `.csv`, optionally select a version 1 mapping JSON, then **Import & validate**. For the supplied example use:

- `tests/fixtures/operate_cnc.xlsx`
- `examples/dema/operate_cnc_mapping.json`

The importer runs in a background task. The viewer provides Summary, Activities, Data elements, Capability mapping, Issues and Capability evidence tabs. Tables support sorting, column resizing, row selection and searches across columns. The capability selector in the evidence tab shows the exact supporting source rows, including sheet and row references. Import errors remain inspectable and prevent assessment; warnings remain evidence limitations.

DEMA maps documented data flows to capabilities. It does **not** infer that checklist prerequisites passed or convert absent readiness into zero. Supported, partial and insufficient evidence all preserve unknown readiness unless another method establishes it. Unmapped activities remain unmapped. A mapping file must explicitly provide capability IDs and rationale; the GUI does not auto-accept model proposals.

Imported records, mapping configuration, mapping results, diagnostics and source SHA-256 are embedded in the saved project. Reopening does not require the original workbook. Reimport explicitly refreshes that snapshot; changing the workbook on disk does not silently alter the assessment.

## Local and cloud settings

Local mode uses the configured Ollama endpoint, default `http://localhost:11434/v1`. **Refresh installed models & hardware recommendations** lists installed model IDs, detected hardware and the existing DTAFAI recommendation tier. `auto` chooses conservatively; the model selector also accepts a custom ID. Discovery does not pull or load models. A remote Ollama endpoint sends prompts to that host; localhost keeps execution in the user's local environment.

Cloud mode currently implements **OpenAI**, isolated behind `LLMProvider`/`CloudProvider`. Enter an explicit model ID available to your account, supply a masked API key, and check the statement enabling transfer of relevant assessment prompts/evidence to OpenAI. No model is silently substituted. Models must support text Chat Completions and JSON-object responses. Availability and billing depend on the chosen account/model. There is no local-to-cloud fallback.

The cloud implementation uses the documented [Chat Completions API](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), `max_completion_tokens`, `store: false`, JSON mode and the existing domain validators/repair path. It does not claim strict JSON Schema generation for the original schemas. Authentication/transport errors are sanitized; response bodies cannot reflect the credential into diagnostics. Redirects are rejected.

**API keys are session-only.** They are not written to settings, assessment files, logs or reports. No OS credential persistence is implemented. The project stores only provider/mode, endpoint, model, profile and timeout. Reopening a cloud project in a new app session requires reentering its key in Settings before AI execution. Switching to local mode never sends that key to Ollama.

## Project files and reports

The portable `.dtaf.json` format uses schema version 2 and application version 2.1.0; version 1 projects migrate on load. It contains canonical artifacts and supporting derived files, audit/revision history, checklist answers, DEMA snapshots and optional implementation constraints. Saves use a temporary file, flush/fsync and atomic replacement. Unsupported versions, malformed state and credential fields in provider configuration are rejected. Interrupted execution reopens as ERROR with previous output retained. Missing/mismatched upstream revisions become stale.

There is no autosave. Save status is visible in the header, and New/Open/Close prompt before discarding unsaved work. Generated attempt files live in the operating system's per-user DTAFAI data directory under `work/`; the application log is `desktop.log` alongside it. Failed attempts remain there for diagnosis. They are not the saved assessment and may accumulate over long use.

The build guide and CPT use the existing HTML renderers. Preview is a read-only Qt WebEngine view with an in-memory profile, JavaScript disabled and external network requests blocked. Relative links to local supporting files still work. Export is an HTML bundle, not a single standalone PDF. Stale/failed guide revisions can be previewed but must be refreshed before export. Export adds a per-stage review-status manifest.

## Architecture

```text
dtafai/
  launcher.py              # GUI default, backward-compatible CLI dispatch
  core/
    graph.py               # stage metadata, dependencies, topological order
    project.py             # states, revisions, stale propagation, JSON persistence
    services.py            # shared stage adapters, snapshots, edits and export
  ui/
    app.py                 # lazy Qt startup, logging
    main_window.py         # shell, native dialogs and user intents
    controller.py          # GUI-thread state ownership, worker and refresh queue
    workers.py             # QRunnable/QThreadPool with result/error signals
    framework_canvas.py    # QGraphicsScene/View and interactive vector nodes
    inspector.py           # outputs, actions, metadata and prior revisions
    editors.py             # requirements, selections, narratives, typed assessments
    evidence.py            # graphical checklist and DEMA viewer
    tables.py              # sortable/searchable record model
    settings.py            # explicit providers, model discovery, session credentials
    preview.py             # isolated local HTML preview
    theme.py               # shared palette and styles
  llm/providers.py         # provider contract, scoped dispatch and cloud transport
  pipeline/               # shared existing DTC, 4R, 4S, DTV engineering functions
  feasibility/            # shared checklist and DEMA contract/scoring
  dema/                   # shared importer, validator, mapping and analysis
  reporting/              # shared summaries, CPT and build-guide renderer
```

Qt was chosen for native windows, graphics-scene interaction, tables, docking/splitting, file dialogs, thread signals and an embedded HTML renderer. There is no browser-hosted application and no separate GUI implementation of the engineering frameworks.

The domain graph retains actual execution dependencies: inputs → suitability → requirements → capabilities; capabilities → deep dives/CPT/feasibility; deep dives + feasibility → 4R → 4S → DTV; DTV + CPT → guide. It drives readiness, invalidation and refresh. `core/frameworks.py` defines seven numbered steps plus the simulation-plan result card. The simulation decision and plan refer to the same 4S stage; no additional assessment stage is introduced. DTC substeps remain separately addressable. Major status aggregation highlights running/error/stale states first. Every service execution checks prerequisites before model discovery or calls; inspector links navigate to missing inputs. Desktop structured model calls use JSON Schema validation before normalization, with semantic ID, score and coverage checks; legacy CLI calculation/fallback behavior remains unchanged.

Workers receive copied project snapshots and write to unique attempt directories. Only a successful result is published on the GUI thread. Model discovery, imports, LLM execution, preview materialization and report export run outside the GUI thread. Mutating controls are disabled during work; selecting/viewing cards stays responsive. Project saving is a local atomic serialization, with no network/model work.

## Verification and troubleshooting

```powershell
python -m unittest discover -s tests -v
python scripts/smoke_desktop.py
python scripts/smoke_desktop_live.py --model qwen2.5:7b
python scripts/build_desktop_demo.py
python scripts/build_release.py
```

The live smoke command is opt-in and calls your local Ollama model. The main suite replays archived model responses at the HTTP/model boundary, executing the real engineering pipeline for both CLI and desktop paths. It tests state/readiness, transitive invalidation, partial refresh order, revisions, preserved edits, source snapshots, atomic save/open, interrupted/failed execution, provider dispatch and credential exclusion. Real offscreen Qt tests cover node selection/zoom, checklist navigation, editors, DEMA filters, settings, save/open and worker responsiveness. Cloud transport tests mock HTTP and do not incur API charges.

- **No desktop dependency:** install `.[desktop]` in the same interpreter used to launch. CLI-only users can omit that extra.
- **Ollama unavailable/model missing:** start Ollama, check its endpoint, refresh installed models, and select an installed model. The application does not download models automatically.
- **Cloud authentication/model error:** check the session key and model access. An incomplete/refused response remains an error with previous output preserved. Cloud execution was transport-tested with mocks; no real cloud request is made during repository tests.
- **Invalid model JSON:** inspect the stage's error, retry, or select a stronger installed model. Raw stage responses remain in the attempt folder; expanded technical details and `desktop.log` support diagnosis.
- **Invalid DEMA:** inspect Issues and correct the source/mapping file, then Import & validate again. Do not manually repair calculated readiness.
- **Long request:** the UI remains responsive. Stop after current clears the queue; the current call can take up to the selected timeout per attempt/retry.
- **Small screen:** zoom in and pan, resize/hide the inspector, or use Fit to recover the overview. Tested render sizes include 1600×960 and 1366×768.
- **Demo:** the bundled example is a fictional laboratory pump scenario. It contains no archived customer assessment. AI runs/refresh are disabled. Create a new assessment for real generation.

The Windows portable distribution, locked build and isolated executable smoke test are documented in [WINDOWS_RELEASE.md](WINDOWS_RELEASE.md).

Known scope limits: no compiled installer, OS keyring, automatic workbook watching, streaming token display, arbitrary checklist-question editing, or multiuser collaboration. A portable Windows executable bundle is available. The first cloud provider is OpenAI; additional providers can implement the same contract without changing stage functions.
