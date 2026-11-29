# SimpleC++ STAN Feedback

Status: draft feedback note

Date: 2026-05-26

Purpose:

- capture first hands-on feedback after using STAN with `scpp 0.1.62`
- separate proven observations from suggestions
- give Simple C++ actionable follow-up ideas instead of vague impressions

Related local note:

- [simplecpp_stan_openm3_2026_05_26.md](/home/alexv/__AI/open_m3/open_m3_01/specs/planning/simplecpp_stan_openm3_2026_05_26.md:1)

## What Was Tried

### 1. Real Open M3 probe

Project:

- [tools/orm_writer_probe/main.phs](/home/alexv/__AI/open_m3/open_m3_01/tools/orm_writer_probe/main.phs:1)

Commands used:

- `scpp build --build-dependencies`
- `scpp stan`

Observed:

- STAN caught real issues early, before native compilation
- the strongest early value was surfacing mixed-purpose locals reused across incompatible loop item types
- after small probe cleanup, the remaining warnings were focused and believable

### 2. Fresh strict single-project sandbox

Temp project:

- `/tmp/scpp_stan_play/basic`

Commands used:

- `scpp init --php-profile=strict`
- `scpp build`
- `scpp run`

Observed:

- happy-path experience is quiet
- STAN does not add obvious noise when there are no findings

### 3. Fresh strict dependency sandbox

Temp projects:

- `/tmp/scpp_stan_play/dep_root`
- `/tmp/scpp_stan_play/dep_lib`

Commands used:

- `scpp init --php-profile=strict`
- `scpp build --build-dependencies`
- edit dependency only
- `scpp build --build-dependencies`
- `scpp stan`

Observed:

- the release-note limitation around dependency fingerprinting is very real in practice
- after changing only `dep_lib/main.phs`, root-project STAN status still stayed:
  - `analysis_state: "ready"`
  - `compile_error_count: 0`
  - same `source_fingerprint`
- explicit `scpp stan` in the root project also reused the same ready state and still reported zero findings
- the later native build failed with a real missing symbol error

This means the current limitation is not just theoretical. It is easy to hit and can create false confidence.

## What Already Feels Good

1. early value is real
   - STAN already catches useful authoring problems before the C++ build path

2. local-type discipline warnings are useful
   - the “single local, single type” rule is one of the most helpful current diagnostics for strict-style cleanup

3. JSON report shape is already serviceable
   - the report includes `path`, `line`, `span`, `code`, `context`, and `diagnostic_id`
   - that is enough structure for editor and tooling integration

4. build integration is directionally right
   - having STAN in the normal `scpp build` path makes sense
   - it already catches problems earlier than the old build-only loop

## Main Improvement Suggestions

### 1. Fix dependency freshness as soon as practical

This is the most important one.

Current practical problem:

- root-project STAN can remain “ready” after dependency-only edits
- explicit `scpp stan` can also silently reuse stale dependency analysis
- the user may see a clean STAN state and then hit a later compiler failure anyway

Suggested improvements:

- include dependency project source/config fingerprints in the canonical project fingerprint
- or, if that is not ready yet, mark the state as explicitly partial whenever dependencies exist
- or, at minimum, print a visible warning on `scpp stan` and `scpp build` when:
  - the project has dependencies
  - dependency freshness is outside the current fingerprint contract

Recommended user-facing wording direction:

- “STAN freshness currently covers root-project sources only; dependency-only edits may require a refresh or may escape warm reuse.”

### 2. Make STAN freshness/reuse visible in `scpp build`

Current build output does not make the STAN phase legible enough.

As a user, it would help to see one short line such as:

- `STAN: reused ready report (root fingerprint match)`
- `STAN: refreshed project state`
- `STAN: compile-errors found; stopping before generation`
- `STAN: bypassed (--no-stan)`

That would make the build easier to trust and easier to debug.

### 3. Add `scpp stan --help`

Current behavior:

- `scpp stan --help` returns `Unknown option for 'scpp stan': --help`

That is a small but noticeable CLI rough edge.

Suggested improvements:

- support `scpp stan --help`
- or support `scpp help stan`
- ideally both

### 4. Include source file and line in default terminal warnings

Current `scpp stan` terminal output is decent, but the warning lines still lean heavily on function/context text.

Example current shape:

- `Warning: Local $meta morphs into multiple types in ...`

Suggested shape:

- `Warning: base/orm/writer/orm_writer.phs:949 Local $meta morphs into multiple types ...`

The JSON report already has the location.
Surfacing it directly in terminal output would save a lot of follow-up digging.

### 5. Keep report severity and build bucket aligned

Observed in the current Open M3 STAN report:

- some diagnostics have `severity: "warning"`
- but also `build_bucket: "stan-errors"`

That mismatch is confusing for downstream tooling and for humans inspecting the raw report.

Suggested rule:

- `warning` severity should map to a warning bucket
- if something is considered build-stopping, the severity/bucket pair should say so consistently

### 6. Add short remediation hints for common warning classes

The current diagnostics are already readable, but a few classes would benefit from one tiny next-step hint.

Useful examples:

- local type morph:
  - “split the local into two purpose-specific locals”
- argument type mismatch with wrapper types:
  - “stabilize the wrapper result into a plain typed local before calling this function”

This does not need full fix-it automation yet.
Just a one-line hint would likely help a lot.

### 7. Use human-readable timestamps in status/report files

Current status/report files use float epoch timestamps such as:

- `1779766338.548514`

That is machine-friendly, but awkward for manual inspection.

Suggested improvement:

- keep the numeric field
- add parallel ISO-8601 fields such as:
  - `started_at_iso`
  - `finished_at_iso`
  - `last_activity_at_iso`

### 8. Add an “explain reuse” mode

When STAN reuses cached results, it would be helpful to inspect why.

Possible forms:

- `scpp stan --explain`
- `scpp stan-status`
- extra fields in `stan_status.json`

Especially useful fields:

- watched input count
- reused source count vs analyzed source count
- whether dependencies were part of freshness
- why the current report was considered reusable

## Overall Impression

STAN already feels worthwhile.

The good part is not abstract “static analysis exists”.
The good part is that it already catches real strict-authoring problems early and nudges code toward clearer single-typed structure.

The main weakness right now is trust around reuse/freshness, especially with dependencies.

So the strongest feedback is:

1. keep the current diagnostic direction
2. improve visibility of STAN decisions in normal build output
3. fix or loudly surface the current dependency freshness limitation
