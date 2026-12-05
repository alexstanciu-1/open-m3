# Retiring the handwritten C++ reader

The [implementation plan and verification](native-reader-retirement-plan.md) track closure of the gaps below.

Historical audit of OpenM3 `3e081f4` with Simple C++ pinned at `4a07064f0`. The invoice application's compiled `query {}` path already runs through the Simple C++ provider, generated model adapters and mysqli runtime. The five headers in `modules/orm/read` implement an earlier consumer of the same parser tree and generated storage mapping.

## Who still builds it

| Consumer | Dependency and purpose | Disposition |
|---|---|---|
| [Native plan regression](../samples/invoice/tests/query/read_plan.cpp) | Exercises plan preparation, argument binding and row decoding. The runner always builds it and can run its microbenchmarks. | Transfer observable contracts to provider or driver tests. Keep plan microbenchmarks with the baseline if still useful. |
| [InvoiceReader sample](../samples/invoice/app/invoice_reader.hpp) | Publicly documented C++ facade taking a connection, query string and positional arguments. Its only in-tree caller is the [native database regression](../samples/invoice/tests/query/invoice_reader.cpp). | Move the regression cases to compiled reads. Decide explicitly whether the runtime string API remains a supported product feature before retiring its documentation. External callers are unknown. |
| [Native invoice benchmark](../samples/invoice/bench/read.cpp) | Uses the junction decoder and statement wrapper directly for the direct/prepared comparison. Their includes bring in the other reader headers. | Freeze benchmark support under the benchmark and give it an independent build target. Preserve SQL, fixture, transaction scope and driver modes for historical comparisons. |

The [build script](../samples/invoice/tests/query/read_plan.py) wires all three together. The compiled invoice provider, Hotel reader and writer have no include dependency on those headers. The generated reflection and storage headers have independent consumers, including the [generation regression](../reader/check.py). The provider's [Simple C++ pipe host](../modules/orm/read/generator/query/pipe.phs) is a separate build-time component.

## Behavior to carry forward

### Remaining inventory at `0d16930`

| Item | Status and retirement criterion |
|---|---|
| Pagination bounds | Validate captured limits and offsets before database I/O, including a child limit when the root would be empty. Check literal overflow as well. The provider accepts `LIMIT 9223372036854775808` at planning time, while the native reader checks the signed 64-bit range. |
| Repeated unfiltered relationship paths | The native plan fixture selects `Items.Description,Items.Quantity` together. The compiled provider rejects the second Items occurrence. Merge compatible field selections into one child step and retain diagnostics for conflicting filters or listing rules. |
| Scalar and list bind coverage | The native binder accepts null, integer, double and string scalar values and lists of those variants. Compiled signatures are typed. Decide on nullable captures, mixed lists, database coercions and date/decimal/nonidentity numeric membership. Even supported string-list fields have narrower coverage in graph predicates. The provider rejects both a root Number list when Items are selected and a related Items.Description list in the root WHERE. |
| Recursive paths | The C++ planner recursively builds related predicates. Compiled graph predicates allow one relationship hop; selections below a singular edge are also restricted. Preserve any promised planner behavior using a graph with a meaningful second hop. The native invoice executor itself dispatches only four occurrences. |
| Mixed pagination fixture | Compare the existing native page with a filtered Items selection, DeliveryNote, grouped root predicates, an ID list, descending nullable-date order and changing limit/offset. Verify page contents, empty lists, relation state and successful reuse after rejection. |
| Decoder boundaries | Carry across maximum unsigned ID/owner/persisted ID, nullable dates, result-width mismatch, and decimal precision/rounding and invalid-input fixtures. Put transport conversions in cursor tests and assert model assignment in OpenM3. Required NULL, long text and embedded NUL already have compiled coverage. |
| Failure in a caller-owned transaction | Cause hydration to fail with unread rows inside a caller transaction. Verify the transaction survives, the caller can roll back and the same query then succeeds. Owned-snapshot failure and successful caller-managed transactions already have tests. |
| Runtime selector API | Decide whether to retain prepare-from-text and positional execution. The C++ facade is documented. Compiled sites have typed captures and the parser is available separately. |
| Result metadata API | Decide whether callers need result-level selection metadata on an empty page or standalone decoding with a hidden persisted ID and an unset public Id. Per-object relation state covers populated results; the existing invoice facade always exposes Id. |
| Physical removal | Move the frozen native benchmark's header dependencies and separate its build from the native regressions. Migrate remaining assertions, retire or relocate the sample facade, update its documentation, then remove the five module headers. |

Consecutive-owner range binding and connector-side transaction-status lookup are performance differences. The existing slice and SQL status paths already support the corresponding reads. Also retain the compiled reader's per-owner child pagination semantics; the native planner appends a SQL LIMIT to the batch.

| Area | What compiled reads already cover | Work before retiring the corresponding native test |
|---|---|---|
| Planning and reuse | Schema-derived table, column and relationship bindings, query shapes, connection-local statement reuse, execution-local identities and owner batches. Root paging, independent child filters, related-field predicates, nested collections, junctions and shared target objects. Compiled reads also handle expressions, grouped projections and direct list queries. | Preserve the mixed root/child bind-order and page-reuse fixture. Check negative captured limits and offsets before any SELECT, including when a filter yields no parents. Compare result identities, order, fields and relation states. The native dense-owner range shortcut is an optional performance choice. |
| Singular edges | Mapped singular filters are part of the outer join. A root relationship null test checks target existence independently. Attachment records complete or filtered selection, including when a match is absent. | The [invoice parity fixture](../samples/invoice/tests/query/reader_parity.phs.in) checks complete, filtered and omitted relations against the native reader on the same MariaDB rows. |
| Flat predicates and arguments | The parser accepts query syntax and the compiler types captures. Flat and graph WHERE comparisons accept scalar literals. Integer and string lists and composite rows have dedicated compiled cases. | Inventory the native runtime argument variants separately from the supported compiled list types. Keep direct SQL for variable lists. |
| Hydration and failure | Generated per-model adapters handle required and nullable fields, hidden keys, shared identities and owner attachment. Prepared and direct model reads share typed cursor slots and generated decoders. | Transfer native boundary fixtures for required NULL, empty text, embedded NUL, unsigned maximum, long text and decimal conversion including malformed input at the conversion boundary. Check recovery after a failed decode in a caller-owned transaction and reuse with fresh result objects. The standalone native decoder can keep a hidden persisted ID without selecting public Id. Decide that low-level contract separately from the invoice facade, which exposes Id. |
| Runtime query strings | The shared parser can produce a tree at runtime. The compiled expression provider binds a query site during the build. | If runtime queries remain supported, expose prepare-from-text and execute-with-positional-values in Simple C++ using the shared mapping and planner. A compiled query site alone cannot replace a caller that supplies its selector at runtime. |

At the audit revision, protocol probes against the retained invoice provider accepted `Invoices.{DeliveryNote.{Text}}` and `Invoices.{Number,Items.{Description WHERE Id=42}}`. It rejected all three of the following during parse/planning. All three now have native and compiled reader parity tests.

- `Invoices.{DeliveryNote.{Text WHERE Id>5}}` — filtered singular selection.
- `Invoices.{Number WHERE DeliveryNote IS NULL}` — relationship used as a null predicate.
- `Invoices.{Number WHERE Number='A' OR Number='can''t' LIMIT 0,1}` — scalar literal in a flat comparison.

For a selected filtered note, an empty join tells the caller that the selection returned no match. It cannot establish whether an unfiltered note exists. The native facade exposes this distinction through selection metadata and the nullable object. [Native assertions](../samples/invoice/tests/query/invoice_reader.cpp) · [Graph planner](../modules/orm/read/generator/query/graph.phs) · [Generated invoice adapter](../samples/invoice/generated/Invoice.graph.phs)

## Handoff to Simple C++

Simple C++ delivered typed streaming cursors for direct SELECTs at `433ea63a5`. OpenM3 now opens the cursor on the connection using the compiled output layout. Flat and graph model reads reuse their prepared-path hydration code. The invoice provider tests exercise long strings with embedded NULs and connection reuse after a required-NULL failure. [Reader runtime](../modules/orm/read/runtime/query.phs)

Simple C++ delivered synchronous prepared execution with a borrowed integer-vector slice and trailing scalar binds at `6f41cceb5`. Compiled child reads now pass their owner IDs, offset and count straight to the driver. A 501-owner fixture exercises the short final batch and changes IDs and filter values on cached statements. Prepared typed cursors and connector transaction status already ship. OpenM3 can adopt the status API locally with its unknown-state fallback. [Existing compiler requests](simple-cpp-compiler-requests.md)

SQL planning, occurrence-specific rules, identity sharing and relationship attachment belong in OpenM3. The [retirement plan](native-reader-retirement-plan.md) records the disposition of each item and the [reader documentation](../modules/query/README.md) describes the application and sample APIs.
