> Historical implementation notes: the 2.2.0 working build was published as v2.1.1 at the maintainer's request. See [current release verification](RELEASE_2_1_1_VERIFICATION.md).

# DTAFAI 2.2.0 — pathway navigation

The old canvas split 4R, 4S and DTV into visual peers even though execution proceeds through
4R → 4S → DTV. It also connected inputs directly to feasibility before capabilities existed.
The new canvas follows the actual workflow and identifies the user's next action.

## Behavior

- Seven numbered steps across user-guided and analytical phases.
- Direct navigation to all five DTC substeps, with status indicators.
- Visible Checklist and DEMA evidence buttons, opening the chosen method.
- A simulation decision and its 4S plan share the existing 4S assessment.
- Only an approved, current Yes/Partial/No result activates a route to DTV.
- No means no simulation work is required; the recorded assessment still feeds DTV.
- Go to next step prioritizes missing inputs, review checkpoints and missing evidence.
- The final output is labeled Digital twin build guide.
- Default readable zoom, scrolling, Ctrl + wheel zoom, and a full Fit overview.

The scoring, provider calls, dependencies, approvals, saved-project format and DEMA import
behavior are unchanged. The GUI does not generate DEMA functional/data-element views:
those are still imported from external work.

## Validation

102 automated tests passed, including direct DTC/evidence navigation, next-step behavior,
approved versus draft/stale simulation decisions, and the existing Checklist/DEMA workflow
replays. The preview script renders actual Qt widgets with fictional data at 1600×960 and
1060×700, plus Yes/No/Partial route variants. It makes no model calls.

Reproduce visual checks using scripts/render_pathway_preview.py. Packaging smoke tests
also exercise direct DTC navigation, next-step review, decision navigation and the approved
No route. Build and archive smoke results are recorded under build/release-verification.

Use dist/DTAFAI/DTAFAI.exe, keeping its entire _internal directory alongside it. The portable
archive is dist/DTAFAI-2.2.0-win64.zip.
