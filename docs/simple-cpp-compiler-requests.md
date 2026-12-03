# What OpenM3 should ask of Simple C++

## Current ORM reader requests

| Priority | What OpenM3 wants | Acceptance case |
|---|---|---|
| 1 | Lazy identity-map lookup or insert returning the stored shared handle in one probe | A miss calls the factory once. Repeated IDs return the same object and allow additional selected fields to be populated. Verify a Customer shared between two invoice relationships. |
| 2 | Typed operations by reflected slot and discovery of concrete descendant types | Prepare a polymorphic relationship once and hydrate it without per-row name lookup. See requests 2 and 4 below. |


Simple C++ `6f41cceb5` delivered borrowed owner-ID slices with trailing scalar values. The graph reader uses a connection-local cached statement for each resident SQL shape and width. Its invoice regression changes the owner IDs and filter values and checks that the full and tail batches reuse both statements. [Graph executor](../modules/query/provider/graph_runtime.phs) · [Invoice regression](../samples/invoice/tests/query/provider/main.phs)

The OpenM3 pin `7fc9accb5` includes typed hash `reserve(expected_entries)`. The hint covers the total live entries and the lookup index. Choosing bounded estimates for filtered collections is now reader work. See the [public API experiment](../samples/invoice/bench/qquery/README.md#published-hash-reservation).

Simple C++ `46a03cdcd` implements explicit whole-field borrows for direct synchronous calls and the `SCPP_EXPLAIN_FIELD_BORROWS` diagnostic. On the invoice reader the existing layout parameter retains a shared handle and the decoder iterates its slot vector in place. Passing the vector field by explicit read-only reference retains the enclosing plan object during the call. See the [reader comparison](../samples/invoice/bench/qquery/README.md#explicit-field-borrowing-and-identity-hash-capacity).

Typed output slots shipped in `36474bbf3`. OpenM3 now uses them for model-returning queries. The [invoice page measurements](../samples/invoice/bench/qquery/README.md#typed-cursor-output-slots) compare both cursor modes on that compiler.

Simple C++ `433ea63a5` also provides a connection-level typed cursor for direct SQL.
Flat and graph model reads reuse the prepared-path decoders for these results.
See the [100-invoice comparison](../samples/invoice/bench/qquery/README.md#direct-typed-cursor-on-the-100-invoice-page).

The prepared streaming cursor shipped in `5524a021e`. Connection status is also
available through `db_transaction_status`; adopting its SQL fallback policy is
OpenM3 work. Partial reads of large columns can wait for a BLOB workload.
[Published mysqli contract](https://github.com/alexstanciu-1/simplecpp/blob/5524a021e/specs/database_desktop_modules.md)

## Earlier cross-project requests

OpenM3's first compiler request should be **scoped borrowing of fields at a synchronous call**. Its first reflection request should be **a supported bridge from a reflected model and property slot to typed native operations**. The first targets a recurring writer workaround. The second would let the reader extend beyond the invoice graph while keeping reflection out of the row loop.

This assessment uses OpenM3 `a4b896792` and Simple C++ `802514ac0`, the revision used in the cited writer comparison. The inspected development tip `b2606d2e9` adds compile-time reflection attributes on JS models and fields. That is available for OpenM3 to adopt and test against its PHP output. The older failure cases below are regression fixtures to run on the chosen compiler revision. [OpenM3 compiler setup](../reader/README.md) · [Upstream JS change](https://github.com/alexstanciu-1/simplecpp/commit/b2606d2e9)

## 1. Borrow a field for the duration of a call

OpenM3 recorded a concrete failure passing `$this->bindings` to a `dynamic &$values` parameter in `InvoiceInsertBatch`. The callee appends to the batch's buffer. The generated binder currently receives an InvoiceInsertBatch handle and appends to its values field. For reads, an analogous operation is passing a typed collection field to a helper that only inspects it. The compiler already supports explicit read-only references to exact-type named vector and hash locals or parameters. Ordinary value parameters have snapshot semantics. [OpenM3 triggering call and workaround](simple-cpp-workarounds.md#passing-the-invoice-batchs-bindings-to-a-generated-scalar-binder) · [Compiler reference rules](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/specs/native_reference_safety.md)

**Ask.** Support borrowing a stable, whole field of a live object at a synchronous call, first for read-only typed collections and for the writable binding buffer above. Specify how the owner stays alive, which aliases may replace or mutate the slot during the call, and when the compiler must reject a borrow. A reference to a vector element across a resize needs a separate lifetime proof. Keep value parameters available for callers that require an independent snapshot.

**Acceptance.** Compile the actual writer call, append twice through the helper, and verify that the batch sees both values. Pass a populated typed field to a read-only helper and inspect lowering for container copies. Include negative fixtures for an escaping reference and an invalidated element, and a positive snapshot test for a value parameter. Give developers an opt-in lowering diagnostic showing the source expression, copy or borrow decision, and reason. Distinguish copying a container from retaining an object handle. Value iteration and indexed reads can otherwise look equally expensive in source. [Collection traversal contract](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/specs/collection_traversal.md)

**Evidence.** On 120,000 rows, moving the writer from name lookup to resolved handles took median full-save time from 466.63 to 426.99 ms (8.5%) and time outside mysqli from 112.37 to 85.64 ms (23.8%). This changed lookup and argument handling together. A single-invoice save was effectively flat. The standalone benefit of borrowing remains unmeasured. To price this request, keep resolved handles on both sides and change only buffer passing. Record allocations, bytes copied, handle retains/releases, ORM time and full-save time. [Writer A/B setup and measurements](../samples/invoice/bench/profile.md)

## 2. Connect reflected types and slots to typed native operations

The compiler already supplies `entry_model`, public properties, `member.target`, and attribute-group visitation. OpenM3 already prepares scalar setters from the generated member tuple and `field->slot`. Its native invoice executor still enumerates Invoice, Item, Customer and Note in a decoder variant and knows how to attach each relationship. Faster attribute lookup would leave that limitation intact. [Row decoder](../samples/invoice/bench/native_reader/row_decoder.hpp) · [Invoice executor](../samples/invoice/app/invoice_reader.hpp) · [Compiler reflection contract](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/specs/selector_writers.md)

**Ask.** Publish a supported way to enumerate concrete native model types at compile time, associate each with its descriptor, and obtain typed scalar and relationship member access by slot. A documented public contract over the existing member tuples is sufficient wherever they already expose the necessary types. OpenM3 can then instantiate construction, scalar assignment, collection append, and optional-reference assignment/reset for supported model shapes. The writer can use the same members for typed reads. OpenM3 owns conversions, identity maps, occurrence-specific rules and SQL.

**Acceptance.** Add a new related model and a relationship to the invoice fixture and prepare its decoder without editing a hand-maintained type switch. Resolve setters and attach operations once per plan. During execution, hydrate two invoice memberships pointing to one Customer, and retain the distinction between an unrequested DeliveryNote and a requested note with no row. Verify correct native values, shared identity and zero field-name lookups per row. Compare preparation separately from row decoding. The existing native C++ decoder already bypasses PHP++ collection lowering, so a compiler borrow change needs its own reader-side evidence. [Invoice mapping and executor semantics](orm-metadata-coverage.md)

## 3. Expose typed batch execution in the database runtime

This is a **connector/runtime request** with measured end-to-end potential. On MariaDB 11.8.9, the existing Connector/C array-binding experiment delivered 295,444 rows/s versus 265,988 for production save-scoped statement reuse on 4,990 graphs (11.1% higher). Both used one durable transaction per save. That result applies to this workload and includes transport effects. [Transport comparison and wire bytes](../samples/invoice/bench/profile.md)

**Ask.** Expose synchronous batch execution over typed columns, lengths and null indicators, with buffer ownership defined through execute completion. Reuse prepared statements and buffers across batches. Support exact decimal text, strings with embedded NUL, and partial final batches. OpenM3 still chooses statement shapes for omitted fields versus explicit SQL NULL. First-class connection and statement fields would also remove closure wrappers if the recorded native-handle lowering failures still reproduce. [Handle and nullable-value workarounds](simple-cpp-workarounds.md)

**Acceptance.** Run the same graph through production binding and the runtime API on one connection per save. Verify identical stored values and IDs, rollback on a failing later batch, and statement cleanup. Report full-save rows/s, time inside driver calls, ORM time, allocations and bytes sent. Driver time includes client, network and server work.

## 4. Extend reflection where legacy semantics require it

| Request | Concrete case | Acceptance and ownership |
|---|---|---|
| Enumerate inheritance and instantiability for the compiled application | Omi-frame expanded non-strict `App.MerchItems` to eligible concrete descendants. A reflected target pointer identifies only its declared target. | Compile a base, an abstract descendant and two concrete descendants. OpenM3 must be able to construct the allowed branch set once, apply strictness per relationship, and share it between read predicates and write dispatch. OpenM3 owns persisted discriminator IDs and tables. This becomes necessary when separately authored compiler models contribute descendants outside OpenM3's own manifest. |
| Allow opt-in repeatable, ordered attributes with source locations | The generator currently packs required and optional paths into two space-separated strings. Two routes to the same Quantity field can have different rules. | Express one typed path and boolean per occurrence, including explicit false. Preserve both locations for conflicting declarations. OpenM3 decides precedence and reports path conflicts during setup. Ordered constant string lists would also express composite index columns or merge paths if these move into attributes. Generated structured tables already serve the invoice. |

These requests address different timelines. Descendant discovery enables legacy polymorphic queries. Richer attribute syntax improves authoring and diagnostics and can wait. Neither should add per-object metadata or per-row allocation. [Legacy parity audit and worked invoice graph](orm-metadata-coverage.md) · [Current attribute definitions](../reader/attributes.phs) · [Path emission](../reader/generate.phs)

## How to decide what to ship

Start with the exact borrow fixture and a typed reflection prototype against the existing member tuples. The first establishes what needs new compiler lowering. The second establishes how much can be delivered by documenting an existing interface. The typed database transport can proceed independently in the runtime. For performance claims, alternate baseline and candidate at identical compiler flags, SQL shape and transaction scope. Compare a single invoice with a large graph, report preparation separately from execution, and check row contents and identities before comparing timings. No new benchmark was run for this report.

## Compiler debt — one generated file per query

Simple C++ currently places query companions from a host source in the same
compilation unit. Give each query its own stable logical source and C++
translation unit. Preserve the existing file when its generated content and
dependencies are unchanged. The compiler owns naming, invalidation and linking.

Acceptance: put two queries in one host source, build, edit one query and
rebuild. Verify that only the changed companion is recompiled among the two,
the unchanged object's timestamp is preserved, and removing a site removes
its companion from the link. Include a schema-input change that affects only
one query and a no-op rebuild.

## Delivered connection transaction status

`db_transaction_status($db)` supplies the connector's last server-reported
in-transaction and autocommit flags, with an availability flag. The compiled
graph reader can use this in a separate change and fall back to SQL when status
is unavailable. Test explicit BEGIN, COMMIT, ROLLBACK, autocommit changes and
connection replacement, including changes made outside the ORM.

[Native consumer](../samples/invoice/app/invoice_reader.hpp) · [Compiled graph reader](../modules/query/provider/graph_runtime.phs)
