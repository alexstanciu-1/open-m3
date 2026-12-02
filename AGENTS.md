# AGENTS.md

This repository uses local specs as the primary project context.

## Read First

- `v0.1/specs/` contains the reference specs for the archived implementation.

Read the task-relevant specs before making non-trivial changes.

## Coding style

Follow the [OpenM3 coding style](docs/code-style.md) when writing or reviewing handwritten implementation, helpers, tests and tools.

## Core Rule

Do not guess. Inspect the relevant specs and code first, then change the smallest correct surface.

## Golden rule for Simple C++ workarounds

Whenever project code works around unexpected Simple C++ behavior or a compiler or runtime bug, record it in `docs/simple-cpp-workarounds.md` in the same change. Include the compiler revision, a small reproducer or triggering construct, the expected and observed behavior, the workaround, and its exact OpenM3 file and symbol. Describe what to retest and how to restore the preferred code after an upstream fix. Update the entry when the workaround is removed.

## Dev Deploy

Dev deploy is not part of the Open M3 workflow in this repository.

For this project:

- do not propose or set up dev-deploy
- do not add `.dev_deploy` runtime/config files
- treat dev-server linking, sync activation, and deploy-channel guidance as not applicable

## Schema synchronization

Schema synchronization must preserve existing tables, columns, and indexes. An object omitted from the intended model must never become a DROP operation.

## ORM data writes

Execute each graph save on one connection in one explicit transaction, including
ID allocation, parent writes, and child writes. Commit after the last batch
succeeds and roll back the whole save on failure. Sequence values may be
consumed by a rolled-back save. Keep schema DDL outside this data-write path.

The ORM controls references. Schema generation and synchronization must not create
database foreign keys. Graph writes validate referenced records in the transaction.
