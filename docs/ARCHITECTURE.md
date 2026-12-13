# Application architecture and baseline

The native desktop extension is documented in [Desktop architecture and user guide](DESKTOP.md). `core/graph.py` now provides centralized output-level dependencies; `core/project.py` provides portable revisioned assessment state; `core/services.py` exposes existing engineering stage operations; `ui/` provides the PySide6 presentation/controller layer. The sections below describe the preceding modularization and its preserved CLI behavior. Local Ollama remains the default, with an optional explicit OpenAI provider and session-only credentials added for desktop execution.

## Baseline inspected before changes

The tracked repository distributed its runnable application inside `DTAF.zip`. The existing untracked extraction at `tmp/dtaf_src/DTAF.py` matched the ZIP's source exactly. It contained 8,483 lines and 202 effective top-level function definitions. Two helper functions had duplicate definitions; extraction retained the effective last definitions. There were no classes, GUI, or automated tests.

The baseline `--help` command launched successfully before changes. The repository included a manufacturing CNC problem statement, DTC Markdown, priority JSON, checklist gates/answers/results, 4R/4S/DTV JSON/Markdown, and HTML examples. Those examples are retained as regression inputs.

Pipeline order was preserved: use-case suitability (DTC 0), business requirements (1), capability priorities (2), capability details (3 parts 1/2), deterministic CPT HTML (4), essential checklist screening with optional High Value extension, 4R build-target planning, 4S simulation classification, DTV verification/validation/trust guidance, then the combined HTML guide.

The checklist produces prerequisite questions, hard-gate indices, user selections, feasible-now flags, fractional readiness, recommendations, and complete screening results. 4R consumes its summary plus feasible/recommended/screened capabilities. 4S and DTV consume the same readiness inputs alongside earlier framework results. The old loader supports both the newer checklist filenames and the older `dtaf_addon` example artifacts.

Configuration was distributed among constants, CLI defaults, prompt templates, and three JSON knowledge bases. The mutable `OLLAMA_RUNTIME_OPTIONS` dictionary was set at launch and read by model calls. The local integration used stdlib HTTP against Ollama's OpenAI-compatible/native endpoints, structured JSON repair, hardware detection, and installed-model selection. No external service was added.

The unchanged knowledge bases and prompts now live in `dtafai/data`; the 61-entry capability catalog lives in `models/capabilities.py`. Resource lookup prefers an explicit/current-directory file before bundled data. Default run prefixes, final HTML name, existing stage artifacts, and CLI options remain available.

## Extraction and responsibilities

The source was split by complete function/constant definitions, preserving effective implementations rather than rewriting the framework algorithms. An AST conservation check initially verified all 202 original functions remained, with changes limited to launcher/orchestration, runtime-state access, normalized input loading, and feasibility-aware reporting. Subsequent intentional changes constrain model-suggested supporting capabilities to verified feasibility and make stage failures observable.

- `cli.py` owns arguments, preflight validation, exit codes, and run-state cleanup.
- `interaction.py` owns prompts and console presentation.
- `orchestrator.py` sequences existing stages and invokes feasibility once.
- `config.py` centralizes resource/output names and immutable ContextVar-based per-run LLM options.
- `models/` owns the DTC catalog, structured output schemas, and shared framework helpers.
- `pipeline/dtc.py` owns requirements/capability prompts and priority parsing/floors.
- `pipeline/fourr_evidence.py`, `fourr_planning.py`, and `fourr_assessment.py` separate evidence, deterministic planning, and model/stage coordination.
- `pipeline/fours.py` and `dtv.py` retain their respective assessment behavior and fallback logic.
- `feasibility/gates.py`, `checklist.py`, and `interaction.py` separate checklist question/scoring logic, workflow adaptation, and answer input.
- `dema/` separates records, parsing, validation, calculation, and semantic mapping.
- `feasibility/base.py` defines the shared typed result and provider protocol. `service.py` is the sole method branch. `inputs.py` gives every downstream stage the same normalized data plus legacy-output compatibility.
- `reporting/` owns CPT, framework summaries, main HTML, and the new feasibility summary/appendix.
- `utils/` contains shared file/JSON/evidence utilities only.

There are no circular imports. Modules import their explicit dependencies; no execution of an embedded monolith or shared injected global namespace is used. Existing fallback/recovery behavior is retained. The orchestrator logs stage errors, still writes completed report sections, then returns a failing exit status for incomplete stages. DEMA import failure stops before downstream assessment instead of fabricating a result.

`DTAFAI.py`, `DTAF.py`, `dtafai.__main__`, and the former extracted script delegate to the package. `scripts/build_release.py` generates the distribution ZIP from that package, so the ZIP contains no separate legacy implementation.

## Validation

`tests/fixtures/checklist_baseline.json` captured every original capability's deterministic fallback gates and scores for none/all/first selections before replacing the original launcher. Tests compare all 61 entries. The XLSX fixture is a byte-for-byte copy of the supplied workbook, with SHA-256 `338b010f163625aabde634fc86e21dc8a0cfae0b62c1ed41609cc0927edb6726`.

Importer tests cover required/duplicate headers, normalization, optional paper fields, malformed rows/links, numeric coercion, direct Excel references, unsupported formulas/merges, empty and multiple sheets, strict mode, and raw-value preservation. Mapping tests cover all 22 supplied associations, the four actual worksheet activities, non-CNC/unmapped activities, configurable completeness, and rejected/unreviewed model proposals.

Integration tests run both methods through the actual normalized loader, 4R, 4S, DTV, and HTML code, replaying the repository's recorded local-model responses at the LLM boundary. The tests verify outputs and method propagation instead of mocking out downstream stages. Separate tests exercise old output compatibility, launchers, import cycles, and runtime state cleanup. A full live run with automatic local selection of `qwen2.5:7b` was also executed using the original downloaded workbook.

The follow-up validation audit added regression cases for out-of-range Excel formula columns, incomplete XLSX containers, invalid rule-field types, large predecessor lists, excessive nesting, and conflicting or implicit DEMA CLI selection. All 41 tests pass.
