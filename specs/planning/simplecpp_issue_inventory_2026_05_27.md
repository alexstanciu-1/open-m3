# SimpleC++ Issue Inventory (`v0.1.64`)

Status: active triage note

Date: 2026-05-27

Purpose:

- collect the current SimpleC++ issue surface relevant to Open M3
- map today’s `scpp 0.1.64` findings onto the live GitHub issue set
- separate:
  - existing issues that should receive an update
  - issues that still look live
  - possible new issue candidates

Repository:

- `alexstanciu-1/simplecpp`

Toolchain snapshot:

- `scpp 0.1.64`
- upstream repo root: `/home/alexv/__AI/simple_cpp/stable`
- upstream commit: `f10497eb8d11`
- `git_up_to_date_with_origin_main: yes`

Live GitHub open-issue snapshot checked on 2026-05-27:

- `#175` STAN can report a stale ready state after dependency-only edits, plus a few STAN UX follow-ups
- `#163` Stale or partially refreshed rebuild state can lead to invalid object/link cache failures
- `#162` Common strict project edits should not require shared runtime rebuilds outside scpp update flows
- `#110` Important: compact chained null-guard lowering over nullable object members builds but crashes on scpp 0.1.42
- `#90` Feature Request: Strict runtime diagnostics should expose expression-level source context as a follow-up to original file/line remap

## What We Verified Today

Primary Open M3 probe:

- [tools/orm_writer_probe/main.phs](/home/alexv/__AI/open_m3/open_m3_01/tools/orm_writer_probe/main.phs:1)

Observed on `0.1.64`:

- `scpp debug --plan-only --summary` succeeds
- a real `scpp debug` session with `--build-dependencies` reaches a live breakpoint at `main.phs:361`
- `scpp build --build-dependencies` succeeds after shared `base/` edits
- `scpp stan` still reports the same `3 errors, 3 warnings, 0 notices` summary in this probe

Current STAN warning set:

1. local single-type discipline
   - `model_assembler::build_legacy_orm_root_from_map`
   - `orm_writer::build_row_signature_from_hash`
   - `orm_writer::extract_node_resolved_id`

2. typed-call boundary warning
   - `mysql_schema_reader::apply_column_type`
   - `structure_builder::apply_type_spec_to_column`
   - `substr()` length argument still inferred as `result_or_false<int>` instead of plain `int`

Important nuance from today:

- after local source cleanup attempts, the STAN warning surface did not materially change
- native compilation still succeeded after rebuilding dependencies
- this makes the current STAN findings look at least partly like analyzer-freshness or analyzer-precision issues, not only pure Open M3 authoring mistakes

## Existing Issues To Update

### `#175` STAN stale-ready / STAN UX follow-ups

This is the best current upstream home for today’s STAN evidence.

Why:

- the warning set remained unchanged after source edits aimed directly at those warnings
- the current warning text still names locals like `$child_type_data` and `$field_value` as if the analyzer is keying off an older or higher-level shape rather than the latest refactor
- dependency rebuilds were required for build/debug correctness after shared dependency edits

Recommended update content:

- on `0.1.64`, `scpp stan` in `tools/orm_writer_probe` still reports:
  - three local-type warnings
  - two `substr()` length warnings
- some of those warnings appear sticky even after direct local cleanup attempts
- ask whether this is expected current analyzer behavior, stale semantic reuse, or a known precision limitation

Recommended action:

- update existing `#175`
- do not file a duplicate issue yet

### `#163` stale or partially refreshed rebuild state

Today’s workflow still produced dependency-state friction after shared `base/` edits:

- plain `scpp build` in `tools/orm_writer_probe` refused reuse-only mode because dependency artifacts were stale
- plain `scpp debug` also failed until rerun with `--build-dependencies`

Counterpoint:

- the tool now emits a clear and actionable message telling the user to rerun with `--build-dependencies`
- after that rerun, both build and debug succeeded

Recommended action:

- update `#163` with the current `0.1.64` behavior
- frame this as improved diagnostics around stale dependency state, but not full elimination of the workflow friction

### `#90` richer diagnostics / source context

Today’s `scpp debug` result is a positive signal for `#90` rather than a new bug.

Why:

- `scpp debug` can now stop at authoring-source locations in the Open M3 probe
- the runtime/build workflow is increasingly source-first

Recommended action:

- add a short positive update to `#90`
- say the new debug-preview surface materially improves source-oriented investigation, even if it does not yet answer every expression-context request

## Existing Issues Still Clearly Live

### `#110` compact chained nullable guard crash

No new evidence today changes the prior conclusion.

Status:

- still the clearest known strict-runtime correctness issue from Open M3 usage
- keep open

### `#162` shared runtime rebuild expectations

Today’s work did not directly retest the shared runtime matrix issue, so the latest strong evidence is still the `0.1.60` / `0.1.61` retest notes.

Status:

- keep open
- no new filing needed today

## New Issue Candidates

### Candidate A: STAN warning precision for strict local refactors

This is only a candidate if `#175` is intentionally kept narrower than today’s evidence.

Possible issue shape:

- STAN warning messages can remain anchored to old local-variable concepts or continue reporting the same local-type warnings after direct refactors that should have changed the warning surface

Why it might deserve its own issue:

- the current concern is not just stale ready-state after dependency-only edits
- it may also involve semantic warning attribution precision or warning invalidation after local refactors

Why it might not need a new issue:

- this may still fit naturally under `#175`

Recommended action:

- first comment on `#175`
- only split into a new issue if upstream says the current report is out of scope

### Candidate B: `substr()` falseable-position narrowing inside STAN

This is also a candidate, not yet a recommended new filing.

Possible issue shape:

- after explicit false checks on `strpos()` / `strrpos()`, STAN still reports `substr()` length-argument mismatches as `result_or_false<int>` in strict code

Why it matters:

- this looks like a control-flow narrowing or falseability-inference issue
- it is narrow, reproducible, and independent of Open M3 business logic

Why it might not need a new issue yet:

- it may be part of the broader STAN early-precision work already tracked by `#175`

Recommended action:

- include this specific subcase in the `#175` update first

## Filing Order

Best next GitHub pass from the Open M3 side:

1. update `#175` with the full current STAN warning set and the “warning surface stayed sticky after local cleanup attempts” evidence
2. update `#163` with the current stale-dependency rebuild behavior and the clearer `--build-dependencies` guidance
3. add a positive `0.1.64` debug-preview note to `#90`
4. keep `#110` open without change unless we are also preparing a fresh minimal repro comment
5. keep `#162` open with no new comment unless we retest the shared runtime cache again

## Net Take

The active SimpleC++ GitHub issue surface is now fairly focused.

From the Open M3 side, today’s most useful upstream payload is:

- STAN still looks like the main area needing follow-up (`#175`)
- dependency-state workflow is improved but still worth tracking (`#163`)
- the new debug-preview flow is real and useful (`#90` positive update)
- `#110` remains the clearest still-live strict correctness bug
