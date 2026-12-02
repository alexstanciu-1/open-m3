# Omi-frame ORM capabilities and OpenM3 coverage

Compared archived Omi-frame `f10fa3f72` with OpenM3 `a4b8967`, 2 December 2026. Each row scores the named behavior. 🟢 **Implemented** means it works at the stated scope. 🟡 **Partial** means only specific models, shapes or operations work. 🔴 **Absent** means no OpenM3 equivalent was identified. A deliberate difference is called out in the row.

## Writing and transactions

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Default merge by ID for invoices and items | [Transform flags][flags] default to merge. The [writer][write] resolves identity, creates a new row or updates a matching one. | One static save can mix new and existing authored records. A stale supplied ID fails the transaction. [Writer][mw] |
| 🟡 | Save any model from its definition | [Recursive transforms][write] walk the selected properties of registered models using cached storage metadata. | Physical names and field rules come from reflection. Traversal still dispatches invoices, items, recipients and notes explicitly. Customer creation is rejected. [Dispatch][mw] |
| 🟡 | Supplied fields, save selectors and change history | [Model methods][model] expose `wasSet`, `wasChanged`, old values and save selectors. The writer intersects selected and supplied fields. | Generated setters distinguish omission, null and a supplied value. Direct scalar assignments on an existing record do not select an update. General save selectors and old-value history are missing. [Generated invoice][gen] |
| 🟡 | Per-object and per-member transform states | [Model and collection flags][flags] select create, update, delete or merge. Explicit collection replacement removes omitted members. | Default merge preserves omitted siblings. Explicit adds, edits and removals work on the invoice. General create-only, update-only and replace modes are missing. [Edit commands][edits] |
| 🟢 | Batch graph work inside one transaction | [Transaction-list writer][batch] coordinates object operations and groups database work. | Batches parents, children and links by operation. The graph commits together, including ID allocation. [Writer][mw] · [DB tests][tests] |
| 🟡 | Generated IDs, shared new objects and back-references | [Back-reference handling][back] defers bindings until IDs exist. The writer also tracks repeated objects during traversal. | Publishes invoice and item IDs after commit and supports retry. Two invoices can link one existing customer. They cannot create and share one new customer in that save. [Writer][mw] |
| 🟡 | Collection membership and one-to-one updates | [Collection transforms][write] track link-row or item identity. [One-to-one handling][inverse] maintains inverse references. | Owned items, recipient links and shared-key delivery notes are writable. General inverse-property maintenance and standalone link-row identities are missing. [Writer][mw] |
| 🟢 | Delete invoice rows and clean up their relationships | Omi's [delete transform][write] interprets object/member state and cleans up relationship bindings. | OpenM3 deliberately uses declared ownership: deleting an invoice deletes its items and note, removes recipient links, and preserves customers. Deleting a customer preserves invoices. [Delete walk][delete] · [DB tests][tests] |
| 🔴 | Match by a declared business key | [`findIdFromMergeBy`][mergeby] resolves type- or property-level key values before deciding whether to insert. | Identity-based merge exists. No general `mergeBy` lookup or deduplication by declared business fields. |
| 🟢 | Group saves and deletes on a connection | [`q_transaction`][qt] wraps a callback in database transaction management. | Grouped operations commit together. A failed operation poisons the same-connection group even if caught. Separate connections have independent outcomes. [Transaction registry][tx] · [DB tests][tests] |
| 🟡 | Nested transaction modes | [MySQL storage][nest] tracks parent transactions and optionally emits a savepoint. | Same-connection nesting joins the outer transaction by design. There is no inner savepoint recovery mode. [Transaction registry][tx] |

## Model mapping and schema

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Discover models, roots, fields and relationship paths | [Model discovery][discovery] reads declarations. [Storage setup][meta] builds type/table maps and per-class SQL caches. | Compiled reflection feeds a reusable mapping. The same field can have different effective rules at different paths, including `App.Invoices.Items.Quantity`. [Storage mapping][mapping] |
| 🟡 | Physical names, types, defaults and keys | [Property setup][prop] and [MySQL DDL][sync] map declarations to columns, SQL types, defaults and index definitions. | Supports invoice tables, scalar types, nullability, implicit IDs, sequences, owner indexes and junction pair keys. Arbitrary SQL type details, defaults, qualified storage and ordered unique/full-text index declarations have gaps. [Schema][schema] · [Detailed audit][audit] |
| 🟡 | Generate and synchronize a database schema | [MySQL storage][sync] inspects live tables and compares column/index definitions to produce DDL. | Generates MariaDB DDL and plans changes from an offline snapshot. Live catalog-to-plan sync is missing. OpenM3 preserves existing tables, columns and indexes and emits no foreign keys. [Sync planner][msync] |
| 🔴 | Polymorphism, inheritance and heterogeneous properties | [Type cache][meta] records accepted concrete types, discriminator bindings and value/reference columns. The [query planner][query] selects concrete branches. | One concrete target per mapped relation. No persisted discriminator, scalar/reference union or polymorphic collection writer. |
| 🔴 | Scalar collections and alternate storage views | [Property setup][prop] and [type cache][meta] encode collection value columns, dimension-specific bindings, excluded properties and caption metadata. | Invoice captions exist in model input. Scalar collection persistence, dimension-aware writes, generic storage exclusion and query caption expansion are missing. [Detailed audit][audit] |

## Querying and population

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Select and filter an invoice graph | [Query planner][query] resolves nested selectors and binds, builds joins or follow-up queries and orders/pages results. | Nested selection, scoped predicates, AND/OR, nullable and list filters, root ordering and pagination. The invoice executor loads items, recipients and delivery notes. [Grammar][grammar] · [Executor][reader] |
| 🔴 | Advanced query expressions | [Query builder][query] handles grouping, HAVING, inner selects and stored-type discrimination. | These operations are outside the current query grammar. [Grammar][grammar] |
| 🟡 | Hydrate, reuse and populate existing objects | [Result assembler][hydrate] assigns fields, attaches collections and reuses objects through a data block. [Model methods][model] expose `populate`. | The invoice executor shares customer objects by ID and records projection/membership information. Generic populate into an arbitrary existing graph and automatic transfer of read presence into save selection are missing. [Executor][reader] |

## ORM integration and maintenance

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🔴 | Lifecycle hooks, provisioning and save/import integration | [Model save][model] passes trigger flags through transforms. Plain `db_save` disables the application hooks. [Storage API][api] also provides import and save-selector handling. | Static transactional writes exist. Application save hooks and the Omi import/provision pipeline are outside this writer by design. |
| 🔴 | Role-aware queries and saves | [Model security][security] filters/checks model operations. [Storage API][api] integrates enforcement at API entry points. | ORM ownership and reference checks exist. There is no equivalent role-policy enforcement layer in this writer. |
| 🔴 | Repair existing stored references | [Storage cleanup][cleanup] inspects type/reference mappings and prepares cleanup work for stored data. | Explicit delete maintains relationships for that operation. No general scan-and-repair facility for pre-existing orphaned references. |

The most consequential writer gap is **saving a second graph directly from its declarations**. A small proof would create one customer and two invoices referencing it in a single save, then verify both links, a single customer row, and full rollback on failure.

[flags]: ../v0.1/deps/omi-frame/src/model/QIModel.php#L31
[write]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlTable.class.php#L331
[batch]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlTable.class.php#L1579
[back]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlTable.class.php#L1309
[inverse]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlTable.class.php#L2329
[mergeby]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlTable.class.php#L2032
[qt]: ../v0.1/deps/omi-frame/src/functions/base.php#L5474
[nest]: ../v0.1/deps/omi-frame/src/orm/query/sql/QMySqlStorage.class.php#L1381
[model]: ../v0.1/deps/omi-frame/src/model/QModel_Methods.php
[security]: ../v0.1/deps/omi-frame/src/model/QModel_Methods.php#L2246
[api]: ../v0.1/deps/omi-frame/src/orm/query/sql/QMySqlStorage.class.php#L1576
[discovery]: ../v0.1/deps/omi-frame/src/model/type/QCodeStorage.php
[meta]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlModelInfoType.php
[prop]: ../v0.1/deps/omi-frame/src/orm/query/sql/QSqlModelInfoProperty.php
[sync]: ../v0.1/deps/omi-frame/src/orm/query/sql/QMySqlStorage.class.php#L183
[query]: ../v0.1/deps/omi-frame/src/orm/query/model/QModelQuery.php
[hydrate]: ../v0.1/deps/omi-frame/src/orm/query/model/QSqlParserQuery.php
[cleanup]: ../v0.1/deps/omi-frame/src/orm/storage/QStorageCleanup.php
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
