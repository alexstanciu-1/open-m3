# Retiring the handwritten C++ reader

Audit of OpenM3 `3e081f4` with Simple C++ pinned at `4a07064f0`. The invoice application's compiled `query {}` path already runs through the Simple C++ provider, generated model adapters and mysqli runtime. The five headers in `modules/orm/read` implement an earlier consumer of the same parser tree and generated storage mapping.

## Who still builds it

| Consumer | Dependency and purpose | Disposition |
|---|---|---|
| [Native plan regression](../samples/invoice/tests/query/read_plan.cpp) | Exercises plan preparation, argument binding and row decoding. The runner always builds it and can run its microbenchmarks. | Transfer observable contracts to provider or driver tests. Keep plan microbenchmarks with the baseline if still useful. |
| [InvoiceReader sample](../samples/invoice/app/invoice_reader.hpp) | Publicly documented C++ facade taking a connection, query string and positional arguments. Its only in-tree caller is the [native database regression](../samples/invoice/tests/query/invoice_reader.cpp). | Move the regression cases to compiled reads. Decide explicitly whether the runtime string API remains a supported product feature before retiring its documentation. External callers are unknown. |
| [Native invoice benchmark](../samples/invoice/bench/read.cpp) | Uses the junction decoder and statement wrapper directly for the direct/prepared comparison. Their includes bring in the other reader headers. | Freeze benchmark support under the benchmark and give it an independent build target. Preserve SQL, fixture, transaction scope and driver modes for historical comparisons. |

The [build script](../samples/invoice/tests/query/read_plan.py) wires all three together. The compiled invoice provider, Hotel reader and writer have no include dependency on those headers. The generated reflection and storage headers have independent consumers, including the [generation regression](../reader/check.py). The provider's [native host](../modules/query/provider/host.cpp) is a separate build-time component.

## Behavior to carry forward

| Area | What compiled reads already cover | Work before retiring the corresponding native test |
|---|---|---|
| Planning and reuse | Schema-derived table, column and relationship bindings, query shapes, connection-local statement reuse, execution-local identities and owner batches. Root paging, independent child filters, related-field predicates, nested collections, junctions and shared target objects. Compiled reads also handle expressions, grouped projections and direct list queries. | Preserve the mixed root/child bind-order and page-reuse fixture. Check negative captured limits and offsets before any SELECT, including when a filter yields no parents. Compare result identities, order, fields and relation states. The native dense-owner range shortcut is an optional performance choice. |
| Singular edges | Mapped singular filters are part of the outer join. A root relationship null test checks target existence independently. Attachment records complete or filtered selection, including when a match is absent. | The [invoice parity fixture](../samples/invoice/tests/query/delivery_note.phs.in) checks complete, filtered and omitted relations against the native reader on the same MariaDB rows. |
| Flat predicates and arguments | The parser accepts query syntax and the compiler types captures. Graph predicates already accept scalar literals. Integer and string lists and composite rows have dedicated compiled cases. | Flat scalar comparisons still require captures. Port the quoted literal, disjunction and pagination fixture. Inventory the native runtime argument variants separately from the supported compiled list types. Keep direct SQL for variable lists. |
| Hydration and failure | Generated per-model adapters handle required and nullable fields, hidden keys, shared identities and owner attachment. Prepared reads use typed slots. Direct graph reads consume buffered dynamic rows. | Transfer native boundary fixtures for required NULL, empty text, embedded NUL, unsigned maximum, long text and decimal conversion including malformed input at the conversion boundary. Check recovery after a failed decode in a caller-owned transaction and reuse with fresh result objects. The standalone native decoder can keep a hidden persisted ID without selecting public Id. Decide that low-level contract separately from the invoice facade, which exposes Id. |
| Runtime query strings | The shared parser can produce a tree at runtime. The compiled expression provider binds a query site during the build. | If runtime queries remain supported, expose prepare-from-text and execute-with-positional-values in Simple C++ using the shared mapping and planner. A compiled query site alone cannot replace a caller that supplies its selector at runtime. |

At the audit revision, protocol probes against the retained invoice provider accepted `Invoices.{DeliveryNote.{Text}}` and `Invoices.{Number,Items.{Description WHERE Id=42}}`. It rejected all three of the following during parse/planning. The first two cases now pass in the compiled reader. The flat scalar literal case remains open.

- `Invoices.{DeliveryNote.{Text WHERE Id>5}}` — filtered singular selection.
- `Invoices.{Number WHERE DeliveryNote IS NULL}` — relationship used as a null predicate.
- `Invoices.{Number WHERE Number='A' OR Number='can''t' LIMIT 0,1}` — scalar literal in a flat comparison.

For a selected filtered note, an empty join tells the caller that the selection returned no match. It cannot establish whether an unfiltered note exists. The native facade exposes this distinction through selection metadata and the nullable object. [Native assertions](../samples/invoice/tests/query/invoice_reader.cpp) · [Graph planner](../modules/query/provider/graph.phs) · [Generated invoice adapter](../samples/invoice/generated/Invoice.graph.phs)

## Handoff to Simple C++

Please consider a **typed streaming cursor for direct text-protocol SELECTs**. OpenM3 uses direct SQL for variable-list predicates. Today that path buffers the result and constructs a dynamic row per fetch. Let a caller supply an output layout once and consume rows by ordinal with the prepared cursor's typed getters. Specify SQL NULL, integer range and decimal conversion, byte lengths including embedded NUL, and string lifetime after advance. Distinguish row, EOF and error. Closing early or unwinding on a decoder exception must leave the connection ready for the next command and preserve the caller's transaction. Test a long text value, early close, and a second SELECT on the same connection. Benchmark total latency and peak memory against buffered direct reads on identical SQL. [Current direct graph loop](../modules/query/provider/graph_runtime.phs)

The second request already on file is synchronous execution of a prepared statement with a borrowed integer-vector slice followed by scalar binds. This would avoid materializing another owner-ID list for child SELECTs. Test nonzero start, a short final batch, and reuse of the cached statement with different IDs. Prepared typed cursors and connector transaction status already ship. OpenM3 can adopt the status API locally with its unknown-state fallback. [Existing compiler requests](simple-cpp-compiler-requests.md)

Both driver improvements can land independently of retirement. SQL planning, occurrence-specific rules, identity sharing and relationship attachment belong in OpenM3. Port the missing behavior and run the native and compiled fixtures on the same MariaDB data, isolate the benchmark, then remove the module headers and update the [public reader documentation](../modules/query/README.md).
