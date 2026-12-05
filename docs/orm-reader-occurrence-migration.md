# ORM reader migration to occurrence-based storage

**Goal.** A compiled read and a graph save built from the same application manifest agree on the physical home of every selected record. The same reader supports the legacy invoice layout and a fresh occurrence layout. The application chooses the layout at build time. Keep the sample on legacy during this migration.

**Baseline at `5081de9`.** The writer had MariaDB coverage for both layouts. The model reader exported fresh occurrence records, DDL and default-entry initialization. At that revision the query provider constructed the legacy mapping from declarations. Graph adapters selected stored types by their declared table, and the invoice generator built those adapters before selecting fresh storage rows. This was the starting point for the reader migration. [Storage design](orm-storage-design.md) · [Generator](../samples/invoice/modelgen.py) · [Provider session](../modules/orm/read/generator/query/session.phs) · [Adapter generator](../modules/orm/read/generator/graph_models.py)

## Worked acceptance case

Compile this query against the fresh writer fixture. Give the invoice and its customer different address streets. Give the delivery note an ID different from its owner's. In one variant, declare the recipients' target as `ArchivedCustomers`. Include a second invoice with absent singulars and empty lists.

```php
$invoices = query {
    Invoices.{
        Number,
        Customer.{Name, Address.{Street}},
        Address.{Street},
        Recipients.{Name},
        DeliveryNote.{Text},
        Items.{Description}
    }
};
```

| Selected occurrence | Physical lookup on the fresh fixture | Result to assert |
|---|---|---|
| App.Invoices | Read the owning root collection from Invoices. Its table establishes membership for default App ID 1. | Exact ordered invoice IDs, each once. |
| App.Invoices.Customer | Match Invoices.CustomerId to Customers.Id. | Customer ID and name from the declared target. |
| App.Invoices.Customer.Address | Follow the reference home App.Customers, then match Customers_Address.CustomerId to Customers.Id. | Customer address ID and street. |
| App.Invoices.Address | Match Invoices_Address.InvoiceId to Invoices.Id. | Invoice address ID and street, decoded with the same Address adapter. |
| App.Invoices.Recipients | Match Invoices_Recipients.InvoiceId to the invoice, then its CustomerId to ArchivedCustomers.Id. | Exact memberships and names. With both edges targeting Customers and the same row, assert shared object identity. |
| App.Invoices.DeliveryNote | Match Invoices_DeliveryNote.InvoiceId to the invoice. Hydrate using Invoices_DeliveryNote.Id. | Independent note ID, text, and a null relation for the invoice without a note. |
| App.Invoices.Items | Match Invoices_Items.InvoiceId to the invoice. Hydrate using the item's Id. | Exact item IDs per parent, including an empty collection. |

Extend the fixture with the writer's `Address.Notes` declaration. Select Notes through both address routes in the same execution. Verify the two sets of IDs and the empty case against the rows in their respective tables. [Writer fixture](../samples/invoice/tests/check_db_save.py) · [Nested owned fixture](../samples/invoice/tests/nested_owned.phs)

## Implementation backlog

Check off each item with the regression or measurement that satisfies its exit condition. The numbers give the suggested implementation order.

| Done | Item | Change and exit condition |
|---|---|---|
| [x] | 1. Establish the read oracle | Use disposable, separate legacy and fresh databases. Create the fresh fixture with the pinned model reader's `--occurrence-ddl` and `--entry-init`; capture `--occurrence-storage` from the same entry, namespace and model-file manifest. Seed or reuse writer-produced rows. Record expected IDs and memberships with independent SQL. Demonstrate the current reader gap before changing the planner. |
| [x] | 2. Share the build-time layout | Use one application layout setting and the existing occurrence preparation for reads and writes. Publish the layout and resolved mapping to the provider alongside declarations. Identify the catalog explicitly so extra JSON inputs are never mistaken for model definitions. Declare every generation dependency. A retained build switching only the layout or reference target must regenerate affected plans; a no-op must reuse them. Existing legacy fixtures must still compile. |
| [x] | 3. Resolve relationship paths once | Carry the selected path, canonical owning path, target type, physical table, identity, cardinality, owner/reference columns and junction key pair. Preserve effective rules on the selected occurrence when traversing through a reference to its home. Share target resolution with the writer. Ambiguous, missing or incompatible targets fail at build time with the offending path. Test different targets for two properties of the same type. |
| [x] | 4. Generate typed adapters from the chosen mapping | Discover persisted types from resolved occurrences, including Address without a declared table. Generate one decoder/setter set per type. Keep parent attachment instructions, owner slots and output layouts specific to each query step. Verify both address routes, independently allocated note IDs and shared Customer object identity. |
| [x] | 5. Lower all existing read paths against that mapping | Cover flat reads, projections and graph reads, including singular joins, null tests, collection EXISTS, independent child filters, root paging and child limits. Resolve each hop in nested selectors and predicates. Verify filtered singular reads preserve parents and relation state; page parents before expanding children. Compare equivalent selectors on both layouts and run the complete fresh worked example. |
| [x] | 6. Define persisted-entry behavior | Distinguish the existing whole-root result wrapper from loading a persisted App record. Document and test which existing read forms populate entry identity or scalars, and what happens if the initialized default row is missing. For a root collection read, verify generated SQL uses its dedicated table without a constant default-App membership predicate. Agree on any new entry-scalar query syntax separately. |
| [x] | 7. Verify cost and close the handoff | Run the existing invoice reader and writer regressions plus the fresh reader suite. Compare the same 100-invoice page on equivalent data with identical fields, ordering, connection and snapshot settings. Record SQL steps, rows fetched, MariaDB time, hydration time and total latency. Investigate extra queries, per-row metadata lookups or a repeatable total-time regression. Record commands, revisions and results here before marking reader parity complete. |

**Lifetimes.** Resolve storage homes and validate the catalog once per application build. Bind SQL identifiers, result slots, attachment rules and typed layouts once per query shape. Keep prepared statements on their connection. Per execution, retain captures, cursor buffers, returned objects, and identity/parent indexes. Type-wide ID uniqueness allows two routes to reuse the same object after SQL has established membership in the declared home. A table-name lookup or path-string walk inside the row loop would defeat this separation.

## Execution record

- **Item 1, verified at baseline `5081de9`.** Build the model reader, query provider and legacy invoice binary with the pinned compiler. The regression command below repeats this oracle. The two disposable MariaDB databases returned invoices 7 and 11. For invoice 7 the legacy note ID was 7; the fresh note ID was 203. In the fresh schema the current customer was 10, the archived recipient was 20, and the customer and invoice addresses were 101 and 102 with nested notes 201 and 202. Both item queries returned ID 301. Invoice 11 had no related rows. The unmodified provider rejected `query { Invoices.{Customer.{Name,Address.{Street}},Address.{Street}} }` with “Unknown or repeated graph relationship App.Invoices.Customer.Address” at byte 33. [Reproducible SQL oracle](../samples/invoice/tests/query/occurrence_read.py)

- **Items 2–3.** `model-reader --application-storage LAYOUT ENTRY NAMESPACE MANIFEST` prepares one set of rows. An extra binding on each row names its model and canonical home and identifies rows available to reads. Legacy supplementary writer records can therefore stay in the writer without sending reads to absent tables. The version-1 catalog lives at `<generator.output_dir>/metadata.json` and is a declared query input. A retained build emitted `InvoiceItems`, then `Invoices_Items`, then `InvoiceItems` again; a no-op reused the build. An unrelated JSON dependency was ignored by schema decoding. The fresh fixture rebuilt after changing only the recipient target. Missing, ambiguous and incompatible homes produced path diagnostics. [Build regression](../samples/invoice/tests/check_model_build.py) · [Target validation](../reader/tests/table_paths.py)
- **Items 3–4.** The provider binds physical columns per table and retains the selected route for field rules. A reference supplies its owning path for the next physical lookup. An address street containing SQL NULL was accepted through the optional reference route and rejected through its required owning route. A flat Customers query also enforced a root-collection Email override. Address has one typed decoder across both homes. The fresh fixture switched Recipients to Customers and verified object identity with Invoice.Customer; with split homes it verified the archived name and ID. Both nested Notes lists and the independent DeliveryNote ID matched SQL. [Provider path bindings](../modules/orm/read/generator/query/catalog.phs) · [Fresh read checks](../samples/invoice/tests/query/occurrence_read.phs)
- **Items 5–6.** The common suite exercises flat membership, a computed projection, an EXISTS root filter with a child filter and per-owner limit, singular absence and filtered relation state. The fresh suite also qualifies a parent through Customer.Address.Notes. A collection query returns its collection; `ROOT Invoices.{...}` wraps it in an App. Neither form reads persisted entry identity or scalar columns. The entry class has no hydrated Id in this operation. With a non-null Misc_Scalar stored on entry 1, the returned wrapper's scalar was null and its unselected Customers collection was empty. After deleting entry 1 in the disposable fixture, the identical collection reads still passed. Direct entry-scalar selection is currently rejected during preparation. Root collection membership uses the owning table with no constant App ID predicate. [Shared read checks](../samples/invoice/tests/query/occurrence_common.phs) · [Database fixture](../samples/invoice/tests/query/occurrence_read.py)

### 100-invoice performance gate

OpenM3 working tree based on `5081de9`, Simple C++ `c1f3c8010`, native Clang/libc++ at `-O2`, temporary MariaDB over one Unix socket. Both layouts ran the existing invoice-page selector with the same scalar projection, price filter, ordering and root limit. The benchmark seeded 120 invoices with 24 items each. It compared all 100 returned invoices and 1,782 selected items before timing. Each warm page issued two prepared data SELECTs, a separate transaction-state SELECT, one snapshot start command and one commit. No prepare was needed on the warm connection.

| Per page | Legacy | Occurrence |
|---|---:|---:|
| Total, ordinary build | 3.054 ms | 3.105 ms |
| Total, instrumented build | 3.439 ms | 3.316 ms |
| MariaDB connector calls | 2.589 ms (75.3%) | 2.467 ms (74.4%) |
| ORM row hydration and attachment | 0.599 ms (17.4%) | 0.598 ms (18.0%) |
| Remaining execution and loop time | 0.251 ms (7.3%) | 0.250 ms (7.5%) |

Seven alternating trials per layout, 25 timed pages per warm connection after ten warmups. The split uses the same median instrumented trial for all components; connector time includes client-side fetching. Ordinary medians differed by 0.051 ms (1.7%); trial ranges were 2.897–3.121 ms and 3.041–3.254 ms. Two earlier paired runs had occurrence minus legacy differences of −0.229 ms and +0.143 ms. The command counts and row counts agreed; these measurements do not establish a repeatable total-time change. The row loop consumes typed slots and a prepared attachment layout. Route resolution runs in the provider process at build time. [Reproduction](../samples/invoice/bench/qquery/occurrence_page.py)

### Reproduce the gates

Build the pinned compiler publication, reader, provider and ordinary legacy invoice application using the [build instructions](../reader/README.md#build-the-invoice-application-from-authored-models). Use absolute paths below. The writer test also uses the provider registration from those instructions.

```sh
python3 reader/tests/table_paths.py "$MODEL_READER"
python3 reader/check.py "$MODEL_READER" "$SCPP_ROOT"
python3 samples/invoice/tests/check_model_build.py "$SCPP_ROOT" "$MODELGEN" "$PROVIDER"
python3 samples/invoice/tests/query/check.py "$SCPP_ROOT"
python3 samples/invoice/tests/query/provider/check.py "$SCPP_ROOT" "$PROVIDER"
python3 samples/invoice/tests/query/read_plan.py "$MODEL_READER" "$SCPP_ROOT" --db
python3 samples/invoice/tests/query/occurrence_read.py "$MODEL_READER" "$INVOICE_BINARY" "$SCPP_ROOT" "$PROVIDER"
python3 samples/invoice/tests/check_db_save.py "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_BINARY" "$MODEL_READER"
python3 samples/invoice/bench/qquery/occurrence_page.py "$SCPP_ROOT" "$MODEL_READER" "$PROVIDER" "$INVOICE_BINARY"
```

## Cutover and separate backlog

Reader completion means both layouts pass the gates above on disposable databases. Flipping the sample default is a subsequent decision shared with the writer. Moving an existing installation requires a separate versioned migration: inventory homes and overlapping IDs per qualified type, specify old-to-new IDs and reference rewrites, copy and reconcile rows and memberships, advance sequences above imported IDs, and verify recovery before cutover. Schema synchronization must preserve existing tables, columns and indexes.

Multiple persisted App owners, references scoped to a particular nested owner, recursive owned trees and general writer traversal are separate design items. The first release here covers the declared root-collection reference targets and finite owned paths supported by the fresh mapping. [Outstanding storage decisions](orm-storage-design.md#decisions-for-the-implementation-discussion)
