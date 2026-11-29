# Process Runtime

Status: draft

## Purpose

This document defines what the runtime must do for process support in Open M3 `v0.1`.

## Runtime Philosophy

The runtime should stay small.

The runtime exists to execute dynamic behavior that cannot be fully lowered away by generators.

For the process layer, that means the runtime should support:
The process engine should be replicated across runtime families from the same contract:

- JavaScript for PWA and Simple C++ webview frontends
- regular PHP for remote-backend and server-side process execution
- Simple C++ later, once the language/runtime surface is mature enough

The first implementations should share the same lowered process manifest shape rather than each target inventing its own process semantics.


- process start
- step execution
- hierarchical step traversal
- persistence of process instance state
- wait registration
- schedule registration
- trigger-based resume
- scheduled resume via an external scheduler/host/CLI
- finish/fail transitions
- process-definition composition support as needed by the lowered form

## Minimum Responsibilities

The `v0.1` process runtime should be responsible for:

1. creating a process instance
2. loading a process definition
3. executing the current step
4. moving through the explicit process structure
5. persisting current state after meaningful transitions
6. registering waits in a resumable form
7. registering schedules in a resumable form
8. listing schedules and due schedules for external schedulers
9. resuming a process from a trigger or schedule key
10. resolving linked or included process fragments after lowering when needed

At a high level, the legacy process runtime traversed a structured process tree and used the current step path as a resumable location.
That should be preserved conceptually in `v0.1` even if the internal representation changes.

## Generator Boundary

The runtime should not own most process semantics.

The generator should define:

- the structure of the process
- the step graph
- the transition shape
- the names and identities of waits/triggers/schedules
- any split, included, or linked process fragments that belong to the same process definition
- process-level state sections and their lowered representation

The runtime should execute those results.

Included fragments should preferably be resolved by materialization, producing one explicit lowered process graph.
If runtime loading remains necessary for a target, the runtime must preserve the same stable identities and resume paths that a fully lowered graph would have exposed.

## Persistence

For `v0.1`, persistence may be simple.

The process runtime only needs a stable way to store:

- process instance id
- definition id
- current path or step id
- waiting point id
- scheduled point id and run-at time
- process data
- step-local state as needed
- current status

The legacy code also suggests two practical runtime needs:

- the runtime must be able to restore a persisted instance and reconnect it to the current process definition
- the runtime must be able to resolve nested steps from a saved path

The authored sample also suggests a third practical need:

- the runtime must preserve enough process-level state to continue meaningful work across waits and resumes

## Scheduling Contract

A schedule operation should be explicit and inspectable.
For `v0.1`, the process runtime should not own real clock execution.
It should persist scheduled points and expose:

- all scheduled entries
- due scheduled entries for a given `now`
- explicit resume by schedule key

This lets PWA, PHP backend, Simple C++ host, CLI, cron, systemd timers, CI, or future scheduler services drive execution without changing process semantics.

## Resume Contract

A resume operation should be explicit.

The runtime should be able to answer:

- which process instance is being resumed
- which wait or schedule point is being satisfied
- what input accompanies the trigger

It should also be able to answer:

- which concrete step path becomes active after resume

## Error Handling

For `v0.1`, process runtime error handling should be conservative and inspectable.

Recommended behavior:

- invalid trigger -> reject clearly
- missing process instance -> reject clearly
- missing resume point -> reject clearly
- step exception -> mark failed unless explicitly handled

For `v0.1`, concurrency and locking may stay minimal, but the runtime should acknowledge them as future concerns rather than silently assuming single-threaded safety.

The authored sample also raises policy questions such as:

- repeatable waits
- mandatory vs optional steps
- asynchronous step execution

For `v0.1`, the runtime does not need to fully realize all of these, but the architecture should leave room for them without forcing a redesign.

## Non-Goals

The runtime should not yet try to provide:

- general distributed job scheduling
- hidden retries
- workflow analytics
- automatic process inference from arbitrary code
