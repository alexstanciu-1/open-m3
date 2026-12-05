# Omi-frame ORM capabilities and OpenM3 coverage

Source audit, 2 December 2026. The baseline is the ordinary PHP Omi-frame writer and reader at `f10fa3f72`. Writer evidence is OpenM3 `d18a924`, including owned-item replacement and the Connector/C item-insert path. The evidence is implementation and regression fixtures. This audit did not rerun database tests.

🟢 Implemented for the named scope · 🟡 Partial or invoice-specific · 🔴 No equivalent found. The rows cover persistence behaviors. Application integrations and intentional design choices are identified separately.

**The largest writer gap is saving a new relationship from its declaration alone.** OpenM3 can already save a mixed batch of new and existing invoices, patch supplied fields, verify item ownership and roll the graph back atomically. Adding a writable model or relation still requires application-specific dispatch. New invoices can share a new customer through the declared singular reference. Existing invoices can reassign the reference to a stored customer or explicitly clear it. [Save dispatch][mw] · [Binder generation][projection] · [DB regression fixtures][tests]

## Writing and transactions

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Default merge by ID for invoices and items | [Transform flags][flags] default to merge. The [writer][write] resolves identity, creates a new row or updates a matching one. | One static save can mix new and existing authored records. A stale supplied ID fails the transaction. [Writer][mw] |
| 🟡 | Save any model from its definition | [Recursive transforms][write] walk the selected properties of registered models using cached storage metadata. | Prepared occurrence records and typed scalar binders come from the invoice model definitions at build time. New and existing Customers and Invoices use the same batched operation for owned addresses. Inside a graph save, a new parent supplies its allocated ID to the owned row before either object publishes an ID at commit. Each path supplies its table and owner column, while both use the Address sequence. Merge preserves an omitted Address. An explicit `set_Address(null)` removes its owned row within the graph transaction. On a fresh occurrence schema, Items inserts, merge, matched replacement and parent deletion use the prepared item table and owner key. The item table takes IDs from the type sequence. The occurrence layout validates weak Customer and Recipients IDs against the collection declared by `struct.target`. An ID held only in a different Customer table fails the save. DeliveryNote on this layout uses the same owned-record writer, publishes its independent sequence ID at commit and resolves an update-only note by its invoice. On the fresh schema, owned lists below an Address use generated traversal. The invoice model declares Address.Notes under both Customers and Invoices. The regression checks merge, matched replacement, owner isolation, cascade, rollback and retry. Root graph dispatch and the optimized invoice Items and Recipients paths remain invoice-specific. In a default save, existing customers reached through `App.Customers` and `App.Invoices.Customer` share a scalar merge by stored Id. An App-rooted selector resolves each path through its declared model. `App::{Customers.{Email}}` batches selected, supplied emails on `App.Customers`, using that occurrence’s rules and skipping invoices. Generated field masks identify supplied scalars. Each route validates its own rules. Equal assignments to one field produce one update and conflicting values fail the save. [Dispatch][mw] |
| 🟡 | Supplied fields, save selectors and change history | [Model methods][model] expose `wasSet`, `wasChanged`, old values and save selectors. The writer intersects selected and supplied fields. | Generated setters distinguish omission, null and a supplied value. Direct scalar assignments on an existing record do not select an update. Prepared save selectors intersect selected slots with supplied fields on existing authored invoices and items. Selected item inserts can share a save with existing-item updates and honor storage defaults for excluded optional fields. A selected save can mix new and existing invoice roots and rolls back atomically on a missing required item field. A DeliveryNote.Text selector supports an owned note edit or explicit removal and preserves omitted notes. `Invoice::{Customer.{Id}}` selects reassignment or clearing of the singular reference. `Invoice::{Customer.{Email}}` applies a model-derived Customer scalar mask. Two invoices sharing a customer can update its email once while preserving its name and both references. Loaded and newly committed identities are checked before use. `Invoice::{Recipients.{Id}}` merges or replaces recipient links by customer identity, including explicit replacement after a filtered read. `Invoice::{Recipients.{Email}}` locks the supplied invoice–recipient pairs and merges the selected customer scalar by Id. A missing pair rolls back the save. `Invoice::{Recipients.{Id,Name}}` can replace links and insert a shared new recipient using the selected Name. Omitting its required Name fails at `App.Invoices.Recipients.Name`. `Invoice::{Customer.{Id,Name}}` can assign one shared new target using a batched reference update. Missing Name fails at `App.Invoices.Customer.Name` and excluded columns use storage defaults. General old-value history remains open. [Generated invoice][gen] |
| 🟡 | Per-object and per-member transform states | [Model and collection flags][flags] select create, update, delete or merge. Explicit collection replacement removes omitted members. | Default merge preserves omitted siblings. `Orm::REPLACE` reconciles supplied owned Items by ID and owner. Matching rows keep their IDs, new members insert, omitted members are deleted, and `set_Items([])` clears the list. Omitted Items remain untouched. With a prepared selector, `Orm::REPLACE` reconciles the selected Items or Recipients collection. The unrestricted shorthand retains its Items-only scope. A path list selects Items or Recipients independently. `db_replace` selects all supplied writable collections. For Recipients the writer diffs membership by customer ID. It preserves matching links, removes omitted links for the supplied invoices and keeps customer rows. Under `Invoice::{Recipients.{Id}}`, `$invoice->unlink_Recipients($id)` removes one owner–customer link during merge, including on filtered graphs. Rollback restores the pending unlink for retry. Under `Invoice::{Items.{Id,Quantity}}`, `$invoice->delete_Items($id)` deletes an owned row during merge. The writer checks its owner, preserves omitted siblings and restores the pending delete on rollback. Root invoices and owned Items support per-record create-only and update-only identity guards. A missing update-only root ID reports `App.Invoices.Id` and rolls back the graph before new IDs are published. Shared-key DeliveryNotes also support create-only and update-only under `Invoice::{DeliveryNote.{Text}}`. The invoice supplies the key. A create conflict or missing update target rolls back the transaction. Under `Invoice::{Customer.{Id,Name}}`, create-only requires an unsaved Customer and update-only requires its persisted Id. Two invoices sharing the object use one customer insert or one scalar update. Explicit assignment batches their reference writes. [Edit commands][edits] |
| 🟢 | Batch graph work inside one transaction | [Transaction-list writer][batch] coordinates object operations and groups database work. | Batches parents, children and links by operation. The graph commits together, including ID allocation. [Writer][mw] · [DB tests][tests] |
| 🟡 | Generated IDs, shared new objects and back-references | [Back-reference handling][back] defers bindings until IDs exist. The writer also tracks repeated objects during traversal. | Publishes customer, invoice and item IDs after commit and supports retry. New invoices can share a new customer object. Existing invoices can explicitly assign that same unsaved object in a default save. The writer inserts it once and batches the reassignment of locked invoices using the returned Id. Default merge accepts a shared new recipient on new and existing invoices in one save. The writer resolves allocated invoice IDs by input slot and uses the returned customer Id for a single batched junction insert. An explicit Recipients replacement can also retain stored links by Id, unlink omitted recipients and add one shared new customer to multiple invoices. A late failure restores the original references and links, and the same objects can be retried. Arbitrary shared graph nodes and cyclic dependencies remain open. [Writer][mw] |
| 🟡 | Collection membership and one-to-one updates | [Collection transforms][write] track link-row or item identity. [One-to-one handling][inverse] maintains inverse references. | Owned items, recipient links and shared-key delivery notes are writable. General inverse-property maintenance and standalone link-row identities are missing. [Writer][mw] |
| 🟢 | Delete invoice rows and clean up their relationships | Omi's [delete transform][write] interprets object/member state and cleans up relationship bindings. | OpenM3 deliberately uses declared ownership: deleting an invoice deletes its items and note, removes recipient links, and preserves customers. Deleting a customer used only as a recipient removes its links and preserves invoices and items. A live singular reference blocks deletion of its target. [Delete walk][delete] · [DB tests][tests] |
| 🔴 | Match by a declared business key | [`findIdFromMergeBy`][mergeby] resolves type- or property-level key values before deciding whether to insert. | Identity-based merge exists. No general `mergeBy` lookup or deduplication by declared business fields. |
| 🟢 | Group saves and deletes on a connection | [`q_transaction`][qt] wraps a callback in database transaction management. | Grouped operations commit together. A failed operation poisons the same-connection group even if caught. Separate connections have independent outcomes. [Transaction registry][tx] · [DB tests][tests] |
| 🟡 | Nested transaction modes | [MySQL storage][nest] tracks parent transactions and optionally emits a savepoint. | Same-connection nesting joins the outer transaction by design. There is no inner savepoint recovery mode. [Transaction registry][tx] |

An existing invoice keeps its singular customer reference when the caller omits it. When a save edits a customer scalar through an existing invoice, the invoice lock verifies the stored reference. A mismatch fails the transaction. Selecting both `Customer.Id` and `Customer.Email` and calling `set_Customer(B)` reassigns the invoice and edits B in one save. A supplied customer ID is validated and locked in the transaction. Explicit null clears the reference. The MariaDB regression exercises both `Invoices.CustomerId` and the regenerated `Bills.BuyerKey` mapping. [Save dispatch][mw] · [DB regression fixtures][tests]

Writer selectors default to the declared App entry. `*` and `App::*` select
direct scalars and singular reference IDs. On the invoice App, both save a supplied
`Misc_Scalar` to entry row 1. `Invoices.{*}` also selects the stored
Customer ID while leaving customer fields and child collections untouched.
[Writer selectors][mw] · [MariaDB checks][tests]

## Model mapping and schema

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🟢 | Discover models, roots, fields and relationship paths | [Model discovery][discovery] reads declarations. [Storage setup][meta] builds type/table maps and per-class SQL caches. | The invoice writer loads records generated from authored definitions. The native read planner still consumes reflected handles. [Writer loader][loader] · [Read planner][readplan] The same field can have different effective rules at different paths, including `App.Invoices.Items.Quantity`. [Storage mapping][mapping] |
| 🟡 | Physical names, types, defaults and keys | [Property setup][prop] and [MySQL DDL][sync] map declarations to columns, SQL types, defaults and index definitions. | Supports invoice tables, scalar types, nullability, implicit IDs, sequences, owner indexes and junction pair keys. Arbitrary SQL type details, defaults, qualified storage and ordered unique/full-text index declarations have gaps. [Schema][schema] · [Detailed audit][audit] |
| 🟡 | Generate and synchronize a database schema | [MySQL storage][sync] inspects live tables and compares column/index definitions to produce DDL. | Generates MariaDB DDL and plans changes from an offline snapshot. Live catalog-to-plan sync is missing. OpenM3 preserves existing tables, columns and indexes and emits no foreign keys. [Sync planner][msync] |
| 🔴 | Polymorphism, inheritance and heterogeneous properties | [Type cache][meta] records accepted concrete types, discriminator bindings and value/reference columns. The [query planner][query] selects concrete branches. | One concrete target per mapped relation. No persisted discriminator, scalar/reference union or polymorphic collection writer. |
| 🔴 | Scalar collections and alternate storage views | [Property setup][prop] and [type cache][meta] encode collection value columns, dimension-specific bindings, excluded properties and caption metadata. | Invoice captions exist in model input. Scalar collection persistence, dimension-aware writes, generic storage exclusion and query caption expansion are missing. [Detailed audit][audit] |

## QQuery reads and population

Read-side audit, 2 December 2026. The baseline is the archived Omi-frame submodule
`f10fa3f72`. OpenM3 evidence is the checkout at `bc48db6` plus the current
invoice provider regressions. Two OpenM3 entry points matter here: compiled PHP/JS
`query { ... }` and the native string-query planner with its invoice executor.
A clause recognized by the shared parser can still be rejected by either planner.

In Omi, `QQuery` calls `QModelQuery::BindQuery`. It expands binds, resolves
selectors against the type/storage cache, builds SQL and follow-up collection
queries, then assigns rows through `QSqlParserQuery`. That final step determines
object identity, collection membership and where a computed value lands.
[Public API][qapi] · [Bind and plan][query] · [Execute and populate][hydrate]

| Coverage | QQuery capability | OpenM3 today and remaining boundary |
|---|---|---|
| 🟢 | Select model scalars and identity | Compiled PHP and JS return the selected root collection or, with `ROOT`, its application model. Invoice identity is hydrated even when omitted. Unknown fields and incompatible captures report query-source locations. [Invoice regression][provider-test] |
| 🟢 | Combine a reference, owned children and junction children | The invoice graph joins the optional Customer and independently batches Items and Recipients by owner. An invoice can qualify on one item and load a different item. Selecting the same customer through both routes enriches the same object. The regression covers a missing reference, empty collections and 503 owners. [Graph planner][graph] · [Invoice regression][provider-test] |
| 🟡 | Recursive selectors, dotted paths and wildcards | Compiled graphs expand mapped scalar `*` and select multiple sibling relations. A selected collection can also project singular fields on a related model, as in Hotels.FacilitiesLinks.Facility.Name. Batched collections can themselves own selected collections, as verified for Properties.Rooms.Rates_Indexes. A batched singular target can own further selected relationships, including HotelFacility.Labels. The native planner walks paths recursively, but the invoice executor dispatches a fixed set of model edges. Omi also expands `$CaptionProperties` from type metadata. [Legacy expansion][expand] · [Native planner][nativeplan] · [Graph planner][graph] |
| 🟡 | Scalar predicates and binds | Comparisons, AND/OR with parentheses, LIKE and null tests have implementations. Compiled sites check scalar capture types. Graph comparisons can use literals. Flat compiled model reads accept integer vectors on the mapped identity, string vectors on mapped string fields, and composite rows on mapped columns for IN and NOT IN. A composite list accepts explicit nested rows of scalar literals and captures, or a flat tuple matched by member name against a vector of typed records. These membership predicates use direct SQL. Flat scalar comparisons also accept literals. Native string queries support positional binds, literals and list-valued `IN (?)` / `NOT IN (?)`, including empty lists. Flat and graph reads accept typed integer, decimal, text and date membership on mapped columns. Related graph predicates can traverse multiple occurrences. Parent qualification by Items.Id uses EXISTS before pagination. Each SELECT containing a list uses direct SQL. A child filter preserves qualifying parents with empty collections. Aggregate list predicates remain open. [Compiled planner][compiled] · [Native execution tests][native-test] |
| 🟡 | Relationship predicates and scoped child filters | Compiled graphs support local and multi-edge scalar paths. A root predicate on Items or Recipients emits a correlated EXISTS. A WHERE inside Items filters the returned collection and records partial membership even when empty. A filtered singular selection preserves its owner when the target fails the filter. Compiled and native DeliveryNote fixtures check the resulting relation state. [Graph planner][graph] · [Native execution tests][native-test] |
| 🟡 | SQL expressions, aliases and aggregates | The compiled projection cursor implements `LENGTH`, `CONCAT`, `COUNT(*)` and `COUNT(field)`, selected aliases, grouping, aggregate HAVING and ordering by selected aliases. The provider checks grouped fields and duplicate aliases. Its result has typed columns accessed by slot. Wider SQL expressions, additional aggregates and computed aliases on hydrated graph objects remain open. [Expression lowering][expr] · [Projection tests][provider-test] |
| 🟡 | Sort and page roots | Flat compiled model reads can order by mapped scalars, and projection reads by selected aliases. The native invoice reader can order and page root invoices before fetching children, with a deterministic identity tie-breaker. Compiled graphs can now sort and page roots before expanding collections. Flat model reads and projections also accept `LIMIT count`, `LIMIT offset,count` and `LIMIT count OFFSET offset`, with literals or integer captures. The same descending invoice page (`LIMIT 1,2`) returned IDs 11 and 7 in archived QQuery and OpenM3. Compiled child collections support local scalar ORDER BY (owned and junction edges). OpenM3 also supports explicit `LIMIT n PER OWNER` on those edges. Omi’s plain child LIMIT across the child result and collection totals equivalent to Omi’s `setQueryCount` remain gaps. `COUNT(*)` in a projection is a different result contract. [Legacy counts][hydrate] · [Native execution tests][native-test] · [Graph planner][graph] |
| 🔴 | Named conditional query fragments and caller-selected direction | Omi expands `??Tag[...]` according to bind presence and admits `?@` for validated ASC/DESC inside fragments. OpenM3 captures values for a fixed shape. There is no equivalent optional-clause or sort-direction bind. [Legacy bind expansion][binds] |
| 🔴 | Explicit predicate routing and inner SELECT | Omi handles modifiers such as `WHERE [target=OfferPrices]` and has a dedicated inner-SELECT handler. OpenM3’s implicit EXISTS covers a specific qualification case. It does not expose a caller-authored subquery or an independently targeted clause. [Predicate routing][routing] · [Inner SELECT][inner] |
| 🔴 | Query by concrete type or storage dimension | Omi resolves `IS_A`, typed path branches, `Type__` and dimension-sensitive storage bindings. OpenM3 maps one concrete target per relationship occurrence. Polymorphic SQL branches, discriminator decoding and scalar collections require additional mapping and executor support. [Identifier resolution][query] · [Metadata audit][audit] |
| 🟡 | Object identity, membership identity and population | OpenM3 shares object identities within a graph execution and records loaded/filtered relationships. Omi can also accept an existing object or collection and a caller-supplied data block, populate without duplicating existing members, and distinguish a junction row ID from its target ID. OpenM3’s recipient pair key covers the invoice fixture. General link-row identity, populate-in-place and identity reuse across separate reads remain gaps. [Legacy population][hydrate] · [Model methods][model] |
| 🟡 | Query entry points, result iteration and selector restrictions | Omi provides property/item/by-ID/first helpers, a paged `QQueryEach`, a selectable storage and a filter selector. Compiled OpenM3 supports collection/root projection and connection selection. Its buffered projection cursor and internal 500-owner batches serve different purposes from paging arbitrary roots through a callback. There is no general existing-object query origin or caller-supplied selector mask. Legacy security switches exist, but some enforcement paths in this archive are commented out. [Public API][qapi] · [Paged iteration][each] · [Legacy planner][query] |
| 🔴 | Mutation syntax through the query language | Omi dispatches INSERT, UPDATE and DELETE clauses. OpenM3’s compiled query provider is a read interface. Its transactional graph writer and delete API are separate capabilities described above. [Legacy planner][query] |

### Invoice checks and the next parity test

The compiled invoice regression exercises both
`Invoices.{CustomerName, COUNT(*) AS InvoiceCount GROUP BY CustomerName HAVING COUNT(*)>$minimum}`
and a model graph with Customer, Recipients and filtered Items. In this audit,
direct provider probes also confirmed rejection of `SUM(Id)`, plain child LIMIT, a filtered singular
selection, and mixing a computed alias with Items in a hydrated graph.
[Positive execution cases][provider-test] · [Compiled planner][compiled] · [Graph planner][graph]

The Hotel read fixture executes the same selector through archived QQuery and
compiled OpenM3 on one seeded database. Its root page contains Hotels 20, 30
and 40. Two separate links point to the same Pool object, and the independent
Popular filter leaves Hotel 40 with zero links. This exercises collection to
singular traversal, identity sharing and root pagination. A second archived H2B path exercises a collection inside a collection, with an independent rate-index filter and a shared rate plan. [Executable comparison](../samples/hotel/tests/read/README.md)

## ORM integration and maintenance

| State | Capability | How Omi implemented it | What OpenM3 can do |
|---|---|---|---|
| 🔴 | Lifecycle hooks, provisioning and save/import integration | [Model save][model] passes trigger flags through transforms. Plain `db_save` disables the application hooks. [Storage API][api] also provides import and save-selector handling. | Static transactional writes exist. Application save hooks and the Omi import/provision pipeline are outside this writer by design. |
| 🔴 | Role-aware queries and saves | [Model security][security] filters/checks model operations. [Storage API][api] integrates enforcement at API entry points. | ORM ownership and reference checks exist. There is no equivalent role-policy enforcement layer in this writer. |
| 🔴 | Repair existing stored references | [Storage cleanup][cleanup] inspects type/reference mappings and prepares cleanup work for stored data. | Explicit delete maintains relationships for that operation. No general scan-and-repair facility for pre-existing orphaned references. |

**Filtered Items.** Default merge updates supplied fields on the visible items and preserves unseen siblings. Explicit replacement rejects a reader-filtered collection. Calling `set_Items` supplies authoritative membership, including an empty list to clear that invoice. [Reader membership][writer-hydration] · [Replacement decision][replace] · [Database regression][tests]

## Writer priorities and acceptance cases

1. **Generalize collection intent.** Items and Recipients now have independent merge and replacement modes. Prepared selectors restrict existing invoice and item scalar edits. Mark individual owned items with `Orm::create_only($item)` or `Orm::update_only($item)`. Under `Invoice::{Items.{Id,Quantity}}`, an explicit insert includes additional occurrence-required fields supplied through setters. An update writes only selected, supplied fields. Missing update identity rolls back the transaction and the same graph can be retried. Per-member intent for other relationships and collection link-row identity remain open. [Transform flags][flags] · [Omi collection identity][linkid] · [Writer][mw] · [DB tests][tests]

**Design decisions.** Keep merge by primary ID as the default. Business-key matching would require explicit model metadata. Keep ORM-controlled references, no database foreign keys or triggers, non-dropping schema sync and whole-group rollback for same-connection nested transactions. Optional Omi savepoints, application hooks and role policy are separate product choices.

**Release boundary.** The ordinary batched SQL path already writes invoice items. The Connector/C bulk path is a transport optimization. The upstream fix at `9f29ef0d` passed the dev002 first-batch, rollback/retry and six-size save checks with native Connector/C 3.4.10. The compatibility hold is cleared. [Reproducer and tested fix][bulk]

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
[mw]: ../samples/invoice/write/runtime/invoice_writes.phs
[gen]: ../samples/invoice/generated/Invoice.phs
[edits]: ../samples/invoice/write/runtime/invoice_data.phs
[delete]: ../modules/orm/write/runtime/graph_delete.phs
[tx]: ../modules/orm/mariadb/transaction.phs
[mapping]: ../modules/orm/storage/storage_mapping.phs
[schema]: ../modules/orm/storage/schema.phs
[msync]: ../modules/orm/mariadb/schema_sync.phs
[tests]: ../samples/invoice/tests/check_db_save.py
[grammar]: ../modules/query/README.md
[reader]: ../samples/invoice/app/invoice_reader.hpp
[audit]: orm-metadata-coverage.md
[projection]: ../samples/invoice/write/generator/write_projection.py
[loader]: ../samples/invoice/write/runtime/writer_model.phs
[readplan]: ../samples/invoice/bench/native_reader/plan.hpp
[writer-hydration]: ../samples/invoice/generated/Invoice.graph.phs#L40
[replace]: ../samples/invoice/write/runtime/invoice_writes.phs#L638
[reconcile]: ../samples/invoice/write/runtime/invoice_writes.phs#L491
[bulk]: ../prototypes/mysqli_batch_5025/README.md
[linkid]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/model/QModelArray.php#L703
[qapi]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/functions/base.php#L103
[each]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/functions/base.php#L3232
[expand]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/model/QModelQuery.php#L947
[binds]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/model/QModelQuery.php#L795
[routing]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/model/QModelQuery.php#L1975
[inner]: https://github.com/alexstanciu-1/omi-frame/blob/f10fa3f72b6be055293914442098cee0f6e57589/src/orm/query/model/QModelQuery.php#L2076
[provider-test]: ../samples/invoice/tests/query/provider/main.phs
[compiled]: ../modules/orm/read/generator/query/plan.phs
[expr]: ../modules/orm/read/generator/query/expression.phs
[graph]: ../modules/orm/read/generator/query/graph.phs
[nativeplan]: ../samples/invoice/bench/native_reader/plan.hpp
[native-test]: ../samples/invoice/tests/query/invoice_reader.cpp
[hotel-bench]: ../samples/invoice/bench/search_session/README.md
