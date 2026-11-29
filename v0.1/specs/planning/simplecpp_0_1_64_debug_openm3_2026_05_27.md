# SimpleC++ `0.1.64` Debug Open M3 Note

Status: active toolchain note

Date: 2026-05-27

Purpose:

- record the Open M3 `scpp 0.1.64` update snapshot
- note the upstream `0.1.64` release focus on debug preview functionality
- cache one Open M3 verification build after the update

## Installed Toolchain

Verified with `scpp --doctor` on 2026-05-27:

- `scpp 0.1.64`
- upstream repo root: `/home/alexv/__AI/simple_cpp/stable`
- upstream commit: `f10497eb8d11`
- `git_up_to_date_with_origin_main: yes`

Update command used:

- `scpp update`

## Confirmed Upstream Release

Observed upstream tag and merge head:

- `v0.1.64`
- release merge commit: `f10497eb8d11`
- merge title: `Release 0.1.64: debug preview CLI and VS Code scaffolding`

Relevant commits between `v0.1.62` and `v0.1.64`:

- `75e78a6` `Merge pull request #178 from alexstanciu-1/feature/debug-v1`
- `67ab5aa` `Merge develop and bump debug preview toward 0.1.64`
- `dacc803` `Add debug preview CLI, call harnesses, and VS Code scaffolding`
- `ace8e3f` `hotfix: windows native build diagnostics and timings for 0.1.63`

## Open M3 Verification

Probe used:

- [tools/orm_writer_probe/main.phs](/home/alexv/__AI/open_m3/open_m3_01/tools/orm_writer_probe/main.phs:1)

Command:

- `scpp build`

Observed result:

- STAN pre-check ran automatically
- `3 errors, 3 warnings, 0 notices`
- native build completed successfully
- output: `.prism/build/main`

## First Debug Smoke Check

Command:

- `scpp debug --plan-only --summary`

Observed result:

- debug session created successfully for the current project
- summary reported `status=completed exit_code=0`
- confirms the new `scpp debug` command is present and callable in the Open M3 workspace

## Practical Takeaway

Open M3 is now aligned with the upstream release that introduced the new debug-preview surface.

For normal Open M3 project validation after this update:

- continue using `scpp build` as the first check
- use `scpp stan` when the pre-build summary needs full detail
- treat the upstream Simple C++ repo at `/home/alexv/__AI/simple_cpp/stable` as the source of truth for the evolving debug CLI and related docs
