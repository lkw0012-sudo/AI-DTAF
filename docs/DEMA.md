# DEMA import and evidence design

## Methodological references

The attached 2023 paper, *Implementing a Complete Digital Thread: The Need for Data Element Mapping and Analysis*, defines the functional, data-vessel, and data-element views. Its Table 2 (printed page 146) defines record columns; page 147 describes predecessor references and AND/OR combinations. One row is an instance of an actor accessing an element, not necessarily a unique element or a unique transfer.

The attached file named “2024 (DEMA Paper 2)” is *Application of Data Element Mapping and Analysis for System Definition to Enable Model-Based Systems Engineering*. The supplied PDF's final citation is **Systems Engineering 2025;28:15–28**, DOI 10.1002/sys.21776. Table 2 on printed page 21 defines Manual Handling as whether transfer from a preceding instance involved manual handling; No indicates some digital connectivity. It also defines iterative criteria, new-element indicators, and multiple actors. The discussion supports using DEMA to identify information disconnects and possible improvements, without equating a stored digital document to a connected digital thread.

The implementation reads existing outputs only. It neither conducts the interviews nor implements the full mapping methodology. No DTC readiness formula is attributed to either paper. The CNC activity-to-DTC associations come from the supplied Word document, independently of the papers.

## Record and link normalization

Instance IDs remain opaque strings. Leading zeros in textual IDs survive; safe integral Excel numeric IDs become their ordinary decimal spelling. A numeric cell exceeding 15 decimal digits is rejected as an unsafe identity (or warned and left unresolved for links), because the intended identifiers may already be irrecoverably coerced. Original numeric values are retained; they cannot reveal lost delimiters or digits.

Recognized predecessor syntax includes blank/N/A, single IDs, comma lists, AND, OR, and parenthesized combinations. IDs may contain letters, numbers, underscores, periods, colons, and hyphens. AND/OR are reserved operators. Parentheses control grouping; AND binds before OR. Commas are represented as `LIST`, not silently interpreted as AND. The importer stores raw expressions, resolved text, a logic tree, and ordered unique referenced IDs. The analyzer treats references as potential dependencies, not simultaneous or executed transitions.

Long sequences of a single operator use a flat operand array so large predecessor lists can be serialized safely. Parenthesized subexpressions retain their grouping. Nesting beyond 100 levels produces a row warning with the raw expression retained; strict mode rejects the file. Invalid XLSX container metadata and formulas outside the Instance ID column also produce actionable input diagnostics rather than unhandled internal errors.

XLSX formulas such as `=A2` are resolved only when they point directly to an Instance ID data cell on the same worksheet. Absolute references are accepted. The original formula is retained. Arbitrary formulas, external references, calculated IDs, and formula chains are not executed or inferred from potentially stale cached results. Export those links as explicit text values before importing. CSV files must contain values rather than Excel formulas.

Manual Handling preserves both the source value and Manual/Digital/Hybrid/Unknown classification. Yes means Manual; No means Digital. Hybrid is retained as mixed handling, never counted as fully digital. Actor columns are independent values; commas inside an actor's name are not split. Unknown columns remain in `raw_source_row`.

Required headers are deliberately minimal: Instance ID, Data Element, Functional Activity, and Linked/Link to Instance ID. Other paper/example columns are optional, so legitimate narrower exports can still be inspected. Missing evidence cannot satisfy completeness rules. Completely blank rows are skipped; nonempty malformed records are retained with their sheet and actual Excel/CSV row number. Duplicate IDs are fatal because cross-record evidence would otherwise be ambiguous. ID uniqueness is dataset-wide across sheets.

## Analysis and mapping

Metrics include instance and distinct element counts, functional hierarchy, vessels, formats, storage locations, actors, handling distribution, potential predecessor edges, dangling references, source/isolated instances, connected components, reused names/vessels, storage locations per element, and per-activity handling concentrations. Without Data Element ID, unique-element analysis groups by exact name and explicitly discloses the ambiguity. Reuse and multiple storage locations indicate review opportunities, not automatically waste. Cycles can represent iteration; self-links are flagged for review. Connected components are undirected connectivity summaries, not execution sequences.

The JSON mapping is independent from parsing and analysis. Each activity maps to one or more catalog IDs and carries its source activity, scoped hierarchy, record IDs, physical row references, rationale, origin, acceptance state, and optional model confidence. Configured mappings are selected ahead of model assistance. If no mapping exists, the activity is retained as unmapped. Local-model proposals require structured valid catalog IDs and explicit rationale/confidence, and stay unaccepted until a human adds a reviewed configuration. Model confidence is not a calibrated feasibility probability.

## Feasibility boundary

The default adapter makes a bounded claim about evidence coverage. Complete mapped data-flow evidence is `Supported Evidence`; incomplete or warned data is `Partial Evidence`; absent accepted supporting records are `Insufficient Evidence`. Completeness requires the fields and minimum count in `dema_evidence_rules.json`. This is a configurable **DTAFAI interpretation**, not a DEMA-derived capability test.

All three coverage states keep feasibility and readiness unknown. For example, a manual activity associated with Data Streaming does not prove a stream exists, and an actor name does not prove access authorization. The CNC mapping is reproduced faithfully even where its labels alone cannot establish the capability's full semantics. DEMA outputs alone cannot establish all DTC capability prerequisites, and this implementation does not solicit or fabricate answers to those missing questions.

The normalized result distinguishes `null` (unestablished feasibility) from `false` (failed checklist hard gates). The downstream input contract preserves that distinction. Only explicitly feasible capabilities may populate 4R's verified supporting-capability lists; excluded model suggestions remain in the evaluated audit output. The original 4R planning algorithm can still propose a target from independent use-case/planning evidence. Such a target is a pre-build planning recommendation, not an assertion that unknown DEMA capabilities are ready.

## Traceability and limits

The report identifies method, original source path and SHA-256, validation status, dataset metrics, mappings, conclusions, and warning rows. The main report caps long diagnostic/mapping lists; complete results remain in JSON. Each capability includes `source_facts`, `derived_metrics`, `dtafai_interpretation` with rule configuration, accepted `activity_mappings`, and separate `llm_interpretation` proposals. Source rows include unmodified field values and raw links. No downloaded reference file is edited.

Unsupported structures fail with a correction request. There is no arbitrary Excel formula engine, automatic numeric-link repair, semantic fuzzy mapping, cloud model call, or standalone DEMA elicitation GUI. Workbook loading is in memory and is intended for ordinary tabular DEMA exports; very large workbooks may need splitting into explicit scopes with globally unique IDs. Use `--dema-strict` when warnings must prevent a run.
