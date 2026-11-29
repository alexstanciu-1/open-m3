# SimpleC++ Debug Validation (`v0.1.64`)

Status: active triage note

Date: 2026-05-27

Purpose:

- record the broader Open M3 validation pass for `scpp debug`
- separate the parts that are already genuinely usable from the parts that still look preview-grade
- draft a filing-ready upstream issue/comment for the `scpp debug` gaps

Toolchain snapshot:

- `scpp 0.1.64`
- upstream repo root: `/home/alexv/__AI/simple_cpp/stable`
- upstream commit: `f10497eb8d11`

## Projects Tested

Small single-project probes:

- `tools/dynamic_probe`
- `tools/getenv_repro`
- `tools/null_guard_compact_repro`
- `tools/schema_diff_probe`
- `tools/map_scalar_type_type_base_ifelse_repro`

Dependency-backed Open M3 projects:

- `tools/orm_writer_probe`
- `tools/app_node_probe`
- `tools/verify_model_loader`

## What Works

### 1. Plan-only sessions

Observed working in multiple projects:

- `scpp debug --plan-only --summary`

Result:

- session creation succeeds cleanly

### 2. Real source breakpoints

Observed working:

- `tools/orm_writer_probe`
  - breakpoint hit at `main.phs:361`
- `tools/dynamic_probe`
  - breakpoint hit at `main.phs:6`
- `tools/schema_diff_probe`
  - breakpoint hit at `main.phs:11`

Result:

- `scpp debug` can stop on authoring-source locations
- JSON and NDJSON session output reports the source file and source line cleanly

### 3. Session persistence

Observed working in `tools/dynamic_probe`:

- `--save-session`
- `--load-session`

Result:

- a saved plan-only session file could be loaded and executed successfully

### 4. `--exec` mode

Observed working:

- `scpp debug --format=json --exec='1 + 2' --summary`
- `scpp debug --build-runtime --format=json --exec='getenv("HOME")' --summary`

Result:

- exec-mode emits real `dump` events
- simple expression values are visible
- wrapper values can still be surfaced, even when preview falls back to `<not inspectable>`

## What Looks Incomplete

### 1. `--call` and `--call-args`

Tested call targets:

- `main::run`
- `\om3\tools\getenv_repro\main::run`
- `om3\tools\getenv_repro\main::run`
- `main::run_case`
- `om3\tools\map_scalar_type_type_base_ifelse_repro\main::run_case`

Observed result:

- every attempted `--call` target failed with `Debug callable not found`

Current Open M3 conclusion:

- `--call` is not currently usable from the tried project shapes
- either callable resolution is incomplete, or the supported naming contract is still undocumented enough to be impractical

### 2. Breakpoint-mode dump actions

Tested:

- `--dump-after=main.phs:6:bag`
- `--dump-after=main.phs:11:plan`

Observed result:

- breakpoint sessions stopped correctly
- JSON summaries showed `dump_count: 0`
- no `dump` event was emitted in those breakpoint-mode runs

Contrast:

- `--exec` mode did emit `dump` events correctly

Current Open M3 conclusion:

- dump behavior looks inconsistent between exec-mode and breakpoint-mode

## Workflow Friction / Failure Shapes

### 1. Missing project runtime artifacts in debug runs

Observed in dependency-backed projects such as:

- `tools/schema_diff_probe`
- `tools/app_node_probe`
- `tools/verify_model_loader`

Typical result without `--build-runtime`:

- debug session fails before reaching the target
- error reports a missing runtime artifact under `.prism/runtime/project/php-strict/.../libruntime.so`

Mitigation:

- rerun with `--build-runtime`

Current Open M3 conclusion:

- the guidance is clear
- but normal debug startup is still fragile when project runtime state is absent

### 2. Heavy dependency-backed project failures surface cleanly, but not all are debug-specific

Observed in `tools/app_node_probe`:

- debug build eventually failed at link time
- unresolved symbol:
  - `scpp::json::json_decode(scpp::string_t const&)`

Observed in `tools/verify_model_loader`:

- debug build eventually failed at compile time in generated code
- source-mapped back to:
  - `orm_audit_sample.phs:246`

Current Open M3 conclusion:

- this is actually a good sign for debug diagnostics:
  - failures surface through the same source-first reporting path
- but it also shows that broad “real project” debug validation immediately depends on normal build correctness for those projects

### 3. Existing runtime bug still reproduces through debug

Observed in `tools/null_guard_compact_repro`:

- `scpp debug --summary`
- program printed `match=yes`
- then failed with:
  - `runtime/invalid_shared_arrow_null`

Current Open M3 conclusion:

- debug does not mask the known runtime bug
- this is good and expected

## Filing-Ready Upstream Draft

Suggested new issue title:

- `scpp debug preview: breakpoints work, but --call resolution and breakpoint-mode dumps are not yet reliable`

Suggested issue body:

```text
Retested `scpp debug` on `scpp 0.1.64` from Open M3 (`repo_root: /home/alexv/__AI/simple_cpp/stable`, commit `f10497eb8d11`).

The good news first:

- `scpp debug --plan-only --summary` works
- real source breakpoints work in multiple Open M3 probes
- JSON / NDJSON session output is useful
- `--save-session` / `--load-session` works
- `--exec` mode works and emits real dump events

Concrete successful breakpoint cases from Open M3:

- `tools/orm_writer_probe` stopped at `main.phs:361`
- `tools/dynamic_probe` stopped at `main.phs:6`
- `tools/schema_diff_probe` stopped at `main.phs:11`

Concrete successful exec-mode cases:

- `scpp debug --format=json --exec='1 + 2' --summary`
  - emitted a real dump event with preview `3`
- `scpp debug --format=json --exec='getenv("HOME")' --summary`
  - emitted a real dump event for the wrapper result

The main gaps I hit:

1. `--call` / `--call-args` did not resolve real callables in the project shapes I tried.

Tried forms like:

- `main::run`
- `\om3\tools\getenv_repro\main::run`
- `om3\tools\getenv_repro\main::run`
- `main::run_case`
- `om3\tools\map_scalar_type_type_base_ifelse_repro\main::run_case`

Observed result each time:

- `Debug callable not found`

2. breakpoint-mode dump actions did not emit dump events in my tests.

Examples:

- `--dump-after=main.phs:6:bag`
- `--dump-after=main.phs:11:plan`

Observed result:

- the breakpoint itself was hit
- the JSON summary reported `dump_count: 0`
- no dump event was emitted

This is notably different from exec-mode, where dump events do work.

3. debug startup still feels fragile around project runtime state in dependency-backed projects.

Without `--build-runtime`, several dependency-backed debug runs failed early with missing project runtime artifacts under:

- `.prism/runtime/project/php-strict/.../libruntime.so`

Rerunning with `--build-runtime` helped, so the guidance is decent, but the default startup path is not fully smooth yet.

Question:

- is `--call` currently expected to work only for a narrower callable shape than these examples
- and are missing breakpoint-mode dumps already a known preview limitation
```

## Current Open M3 Take

The current `scpp debug` preview is already real enough to be useful for:

- source breakpoints
- structured session logs
- quick expression probing via `--exec`

It does not yet look complete enough to rely on for:

- callable invocation workflows
- breakpoint-bound value dumps
- friction-free startup in heavier dependency-backed projects
