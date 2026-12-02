# Omi-frame ORM capabilities and OpenM3 coverage

Source audit, 2 December 2026. The baseline is the ordinary PHP Omi-frame writer and reader at `f10fa3f72`. OpenM3 means `e092629` plus this worktree. Owned-item replacement and the Connector/C item-insert path are uncommitted. The evidence is implementation and regression fixtures. This audit did not rerun database tests.

🟢 Implemented for the named scope · 🟡 Partial or invoice-specific · 🔴 No equivalent found. The rows cover persistence behaviors. Application integrations and intentional design choices are identified separately.

**The largest writer gap is saving a new relationship from its declaration alone.** OpenM3 can already save a mixed batch of new and existing invoices, patch supplied fields, verify item ownership and roll the graph back atomically. Adding a writable model or relation still requires application-specific dispatch. Even in the sample, an existing customer can be a recipient, but the writer rejects assigning the singular `Invoice.Customer`. [Save dispatch][mw] · [Binder generation][projection] · [DB regression fixtures][tests]

## Writing and transactions

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Default merge by ID for invoices and items | [Transform flags][flags] default to merge. The [writer][write] resolves identity, creates a new row or updates a matching one. | One static save can mix new and existing authored records. A stale supplied ID fails the transaction. [Writer][mw] |
| 🟡 | Save any model from its definition | [Recursive transforms][write] walk the selected properties of registered models using cached storage metadata. | Prepared occurrence records and typed scalar binders come from the invoice model definitions at build time. Traversal still dispatches invoices, items, recipients and notes explicitly. Customer creation is rejected. [Dispatch][mw] |
| 🟡 | Supplied fields, save selectors and change history | [Model methods][model] expose `wasSet`, `wasChanged`, old values and save selectors. The writer intersects selected and supplied fields. | Generated setters distinguish omission, null and a supplied value. Direct scalar assignments on an existing record do not select an update. General save selectors and old-value history are missing. [Generated invoice][gen] |
| 🟡 | Per-object and per-member transform states | [Model and collection flags][flags] select create, update, delete or merge. Explicit collection replacement removes omitted members. | Default merge preserves omitted siblings. Worktree `Orm::REPLACE` reconciles supplied owned Items by ID and owner. Matching rows keep their IDs, new members insert, omitted members are deleted, and `set_Items([])` clears the list. Omitted Items remain untouched. Recipients still use merge or explicit link edits. Per-member create-only/update-only policies and general collection replacement are missing. [Edit commands][edits] |
| 🟢 | Batch graph work inside one transaction | [Transaction-list writer][batch] coordinates object operations and groups database work. | Batches parents, children and links by operation. The graph commits together, including ID allocation. [Writer][mw] · [DB tests][tests] |
| 🟡 | Generated IDs, shared new objects and back-references | [Back-reference handling][back] defers bindings until IDs exist. The writer also tracks repeated objects during traversal. | Publishes invoice and item IDs after commit and supports retry. Two invoices can link one existing customer. They cannot create and share one new customer in that save. [Writer][mw] |
| 🟡 | Collection membership and one-to-one updates | [Collection transforms][write] track link-row or item identity. [One-to-one handling][inverse] maintains inverse references. | Owned items, recipient links and shared-key delivery notes are writable. General inverse-property maintenance and standalone link-row identities are missing. [Writer][mw] |
| 🟢 | Delete invoice rows and clean up their relationships | Omi's [delete transform][write] interprets object/member state and cleans up relationship bindings. | OpenM3 deliberately uses declared ownership: deleting an invoice deletes its items and note, removes recipient links, and preserves customers. Deleting a customer used only as a recipient removes its links and preserves invoices and items. A live singular reference blocks deletion of its target. [Delete walk][delete] · [DB tests][tests] |
| 🔴 | Match by a declared business key | [`findIdFromMergeBy`][mergeby] resolves type- or property-level key values before deciding whether to insert. | Identity-based merge exists. No general `mergeBy` lookup or deduplication by declared business fields. |
| 🟢 | Group saves and deletes on a connection | [`q_transaction`][qt] wraps a callback in database transaction management. | Grouped operations commit together. A failed operation poisons the same-connection group even if caught. Separate connections have independent outcomes. [Transaction registry][tx] · [DB tests][tests] |
| 🟡 | Nested transaction modes | [MySQL storage][nest] tracks parent transactions and optionally emits a savepoint. | Same-connection nesting joins the outer transaction by design. There is no inner savepoint recovery mode. [Transaction registry][tx] |

## Model mapping and schema

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Discover models, roots, fields and relationship paths | [Model discovery][discovery] reads declarations. [Storage setup][meta] builds type/table maps and per-class SQL caches. | The invoice writer loads records generated from authored definitions. The native read planner still consumes reflected handles. [Writer loader][loader] · [Read planner][readplan] The same field can have different effective rules at different paths, including `App.Invoices.Items.Quantity`. [Storage mapping][mapping] |
| 🟡 | Physical names, types, defaults and keys | [Property setup][prop] and [MySQL DDL][sync] map declarations to columns, SQL types, defaults and index definitions. | Supports invoice tables, scalar types, nullability, implicit IDs, sequences, owner indexes and junction pair keys. Arbitrary SQL type details, defaults, qualified storage and ordered unique/full-text index declarations have gaps. [Schema][schema] · [Detailed audit][audit] |
| 🟡 | Generate and synchronize a database schema | [MySQL storage][sync] inspects live tables and compares column/index definitions to produce DDL. | Generates MariaDB DDL and plans changes from an offline snapshot. Live catalog-to-plan sync is missing. OpenM3 preserves existing tables, columns and indexes and emits no foreign keys. [Sync planner][msync] |
| 🔴 | Polymorphism, inheritance and heterogeneous properties | [Type cache][meta] records accepted concrete types, discriminator bindings and value/reference columns. The [query planner][query] selects concrete branches. | One concrete target per mapped relation. No persisted discriminator, scalar/reference union or polymorphic collection writer. |
| 🔴 | Scalar collections and alternate storage views | [Property setup][prop] and [type cache][meta] encode collection value columns, dimension-specific bindings, excluded properties and caption metadata. | Invoice captions exist in model input. Scalar collection persistence, dimension-aware writes, generic storage exclusion and query caption expansion are missing. [Detailed audit][audit] |

## Querying and population

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Select and filter an invoice graph | [Query planner][query] resolves nested selectors and binds, builds joins or follow-up queries and orders/pages results. | The native planner supports nested selection, scoped predicates, AND/OR, nullable and list filters, root ordering and pagination. The compiled graph provider separately supports one selected relationship level, with no graph grouping, user ordering or pagination. [Grammar][grammar] · [Executor][reader] |
| 🟡 | Advanced query expressions | [Query builder][query] handles grouping, HAVING, inner selects and stored-type discrimination. | Compiled single-table projections support scalar functions, aggregates, local GROUP BY, one aggregate HAVING comparison and ordering by selected labels. Relationship aggregates, inner selects and stored-type discrimination remain gaps. [Grammar][grammar] |
| 🟡 | Hydrate, reuse and populate existing objects | [Result assembler][hydrate] assigns fields, attaches collections and reuses objects through a data block. [Model methods][model] expose `populate`. | The invoice executor shares customer objects by ID and records projection/membership information. The compiled graph reader reuses identities within an execution and records filtered/complete/unloaded relationships. Generic populate into an existing graph, lazy property loading and identity reuse across independent reads are missing. [Generated hydration][graph] [Executor][reader] |

## ORM integration and maintenance

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🔴 | Lifecycle hooks, provisioning and save/import integration | [Model save][model] passes trigger flags through transforms. Plain `db_save` disables the application hooks. [Storage API][api] also provides import and save-selector handling. | Static transactional writes exist. Application save hooks and the Omi import/provision pipeline are outside this writer by design. |
| 🔴 | Role-aware queries and saves | [Model security][security] filters/checks model operations. [Storage API][api] integrates enforcement at API entry points. | ORM ownership and reference checks exist. There is no equivalent role-policy enforcement layer in this writer. |
| 🔴 | Repair existing stored references | [Storage cleanup][cleanup] inspects type/reference mappings and prepares cleanup work for stored data. | Explicit delete maintains relationships for that operation. No general scan-and-repair facility for pre-existing orphaned references. |

## Writer priorities and acceptance cases

1. **Protect filtered collections during replacement.** The reader marks filtered Items. The writer schedules reconciliation when Items is supplied or nonempty, without consulting that mark. A nonempty filtered list passed to explicit `REPLACE` can therefore delete unseen siblings. This is a source-derived OpenM3 correctness risk. Seed three items, read one through a filter, edit its Quantity and verify default merge keeps all three. Require explicit complete membership before that filtered graph can remove siblings. Keep intentional `set_Items([])` working. [Reader membership][graph] · [Replacement decision][replace] · [Reconciliation][reconcile]
2. **Drive writes from relationship occurrences.** First save a new customer referenced by two invoices in one graph. Verify one customer row, both references, post-commit IDs and rollback on a failing child. Then exercise the same implementation through a second occurrence with different field rules. The two-route Quantity fixture already provides the validation case. [Writer generator][projection] · [Dispatch][mw] · [Occurrence regressions][tests]
3. **Generalize collection intent.** Apply replacement to a weak collection. Keep matching recipient links, remove only omitted links for that invoice and preserve all customers. Then allow a save selector or per-member operation to restrict an edit. Omi exposes both transform states and collection row IDs. The invoice writer currently offers explicit edit commands for this case. [Transform flags][flags] · [Omi collection identity][linkid] · [OpenM3 edits][edits]

**Design decisions.** Keep merge by primary ID as the default. Business-key matching would require explicit model metadata. Keep ORM-controlled references, no database foreign keys or triggers, non-dropping schema sync and whole-group rollback for same-connection nested transactions. Optional Omi savepoints, application hooks and role policy are separate product choices.

**Release boundary.** The ordinary batched SQL path already writes invoice items. The uncommitted Connector/C bulk path is a transport optimization. The upstream fix at `9f29ef0d` passed the dev002 first-batch, rollback/retry and six-size save checks with native Connector/C 3.4.10. The compatibility hold is cleared. [Reproducer and tested fix][bulk]

[flags]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/model/QIModel.php#L31
[write]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlTable.class.php#L331
[batch]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlTable.class.php#L1579
[back]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlTable.class.php#L1309
[inverse]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlTable.class.php#L2329
[mergeby]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlTable.class.php#L2032
[qt]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/functions/base.php#L5474
[nest]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QMySqlStorage.class.php#L1381
[model]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/model/QModel_Methods.php
[security]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/model/QModel_Methods.php#L2246
[api]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QMySqlStorage.class.php#L1576
[discovery]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/model/type/QCodeStorage.php
[meta]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlModelInfoType.php
[prop]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QSqlModelInfoProperty.php
[sync]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/sql/QMySqlStorage.class.php#L183
[query]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/model/QModelQuery.php
[hydrate]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/model/QSqlParserQuery.php
[cleanup]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/storage/QStorageCleanup.php
[mw]: ../samples/invoice/app/invoice_writes.phs
[gen]: ../samples/invoice/generated/Invoice.phs
[edits]: ../samples/invoice/app/invoice_data.phs
[delete]: ../modules/orm/graph_delete.phs
[tx]: ../modules/orm/transaction.phs
[mapping]: ../modules/orm/storage_mapping.phs
[schema]: ../modules/orm/schema.phs
[msync]: ../modules/orm/mariadb/schema_sync.phs
[tests]: ../samples/invoice/tests/check_db_save.py
[grammar]: ../modules/query/README.md
[reader]: ../samples/invoice/app/invoice_reader.hpp
[audit]: orm-metadata-coverage.md
[projection]: ../samples/invoice/write_projection.py
[loader]: ../samples/invoice/app/load_models.phs
[readplan]: ../modules/orm/read/plan.hpp
[graph]: ../samples/invoice/generated/Invoice.graph.phs#L40
[replace]: ../samples/invoice/app/invoice_writes.phs#L336
[reconcile]: ../samples/invoice/app/invoice_writes.phs#L268
[bulk]: ../prototypes/mysqli_batch_5025/README.md
[linkid]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/model/QModelArray.php#L703
