# What the OpenM3 writer needs from Simple C++

OpenM3 `a4b8967`, PHP-flavor writer, Simple C++ `v0.2/develop-php` at `802514ac0`. The two highest priorities are **supplied-field tracking on ordinary model assignments** for correct partial merges and **safe collection borrows at batch boundaries** for performance. The strongest measured transport opportunity belongs to the mysqli runtime team. The numbers below come from earlier writer revisions. The current merge writer has generated-code evidence and correctness tests, but no new latency profile in this report.

## 1. Track which fields an authored object actually supplied

**Request.** Offer opt-in supplied-field tracking on a reflected data class. Give each property a build-local slot. After a successful assignment to an opted-in property, mark its slot, including assignments of null, zero, an empty string, or the current value. Expose a typed way to test a slot and visit supplied slots. Apply the same rule to a write through an object alias. Specify whether collection mutations mark their containing field and provide an explicit way for framework code to hydrate an object or publish a generated ID without marking a user edit. A compact bitset is one candidate implementation.

**Why first.** Today the reader generates a setter per property and a per-object string-keyed hash. On an existing invoice, `$invoice->set_IssueDate(null)` selects the field for clearing, while `$invoice->IssueDate = null` leaves it unselected. The scalar projection then probes every candidate field and constructs another hash with one wrapper object per supplied scalar. Selected JSON decode already preserves absence in a projection. The missing contract is presence on ordinary authored objects in PHS. This is a correctness and usability request with a plausible allocation benefit. [Generated invoice](../samples/invoice/generated/Invoice.phs) · [Generated scalar projection](../samples/invoice/generated/write_fields.phs) · [Compiler projection contract](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/specs/selector_writers.md)

**Acceptance.** On two existing invoices, assign only Number and an explicit null IssueDate on one and only TaxRate on the other. Inspect the actual supplied slots, then save them together and verify the untouched columns. Publishing a child ID after commit must leave user field selection intact. A failed save must retain the user's changes for retry. Keep deciding when a patch is consumed in OpenM3.

## 2. Borrow the collections the batch writer already owns

**Use today.** PHP already supports synchronous read-only collection parameters such as `const vector<int> &$ids` on named slots. I regenerated the current writer's C++. At the call to `insert_invoice_graph`, the caller initializes by-value temporaries from both the invoice vector and the allocated-ID hash, then moves those temporaries into the function. At `merge_invoice_batch` it does the same for the batch of records. The move happens after the copy. OpenM3 can try explicit read-only parameters on these named inputs immediately. Keep snapshot semantics where the adapter takes a list and then appends to its private copy. [Writer call sites](../samples/invoice/write/runtime/invoice_writes.phs) · [Compiler borrow and snapshot rules](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/specs/native_reference_safety.md)

**Compiler request.** Extend synchronous borrowing to a stable field on a live owner. Start with read-only vector and hash fields, then support a writable batch-buffer field such as the dynamic bindings list. Preserve the owner through the call and diagnose escaping or invalidated borrows. Add an opt-in compiler remark naming the argument or local that was copied and why elision was unavailable. The remark would let us distinguish a real copy from an object-handle retain or a move during review.

I reproduced the boundary with the pinned compiler. This function compiled to C++ with a named vector argument. Calling it directly on the vector field produced “Reference argument requires stable variable storage: a named local or parameter”.

```php
class Batch { public vector<int> $ids; }
function read_ids(const vector<int> &$ids): int { return count($ids); }
$b = new Batch();
$b->ids = [1, 2];
return read_ids($b->ids);
```

**Acceptance.** Inspect the emitted C++ for the named-vector, named-hash, field-borrow and writable-buffer cases. Count container copy constructions and bytes copied. Check visibility of legal alias writes and rejection of an escaping borrow. Transaction completion callbacks still need owned handles after the save returns. Earlier occurrence-specific handles reduced median binding time from **67.58 to 38.25 ms** on 120,000 rows. That experiment changed both argument preparation and name lookup; it does not quantify the benefit of field borrowing alone. [Recorded profile](../samples/invoice/bench/profile.md) · [Batch-buffer workaround](simple-cpp-workarounds.md)

## 3. Expose prepared reflection operations to PHP-flavor consumers

**Already available.** The compiler's native C++ API has model/property descriptors, relation targets, filtered attribute visits, a unique entry-model check, compile-time selectors, and synchronous visits of selected values. The native invoice example binds values by prepared property slot. OpenM3 already resolves effective field rules once per relationship occurrence. [Compiler API and examples](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/specs/selector_writers.md) · [OpenM3 mapping](../modules/orm/storage/storage_mapping.phs)

**Request.** Let PHS code prepare a typed field or relation accessor from that metadata and reuse it across objects of the compatible type. It should be possible to visit supplied scalar slots and their nullable values, walk one relationship level, and assign a generated identity through a checked accessor. A compile-time-generated PHS interface is sufficient. Keep slot identity local to the model build. Keep occurrence identity separate so two routes to one declaration can apply different rules. OpenM3 can then replace the sample-specific C++ exporter and generated per-model copy/bind methods incrementally. [Current exporter](../samples/invoice/offline/reflected_models.cpp) · [Writer mapping](../samples/invoice/write/runtime/writer_model.phs)

**Acceptance.** Add a nullable scalar to the sample definition, regenerate, and merge it without editing the writer. Reach Quantity through two occurrences, bind the same physical field, and enforce required only on the configured route. Collect rows for a level without allocating a row object for every visited scalar. The ORM continues to own identity matching, relationship ownership, SQL, batching, and transactions.

**Companion metadata request.** Support repeatable typed attributes or constant lists of typed attribute records. Today required and optional path overrides are encoded as two space-separated strings. The compiler should preserve a pair such as (relative path, false) as typed data and identify its declaration location for diagnostics. Test two overrides on one model, including explicit false. This improves descriptive capability; path metadata is prepared once. [Path attribute workaround](simple-cpp-workarounds.md)

## 4. Give the mysqli runtime a typed batch input

**Request to the runtime/provider team.** Accept a reusable typed parameter batch with null indicators and string lengths. Borrow its buffers synchronously during execution and specify when the caller can clear or reuse them. Retain the existing prepared-statement path as a baseline. The pinned runtime's `execute_values` copies a packed dynamic input into a temporary native vector before native parameter binding. A separate MariaDB-specific option is Connector/C array execution on a one-row template. These are independently testable changes. [Runtime implementation](https://github.com/alexstanciu-1/simplecpp/blob/802514ac0/runtime/src/mysqli/mysqli.cpp) · [Current save-scoped statement cache](../modules/orm/mariadb/batch_sql.phs)

**Evidence and gate.** In an earlier dev002 experiment, Connector/C array binding reached **295,444 rows/s** against **265,988** with cached multi-row statements on the same 29,940-row graph. The current writer also consumes generated item IDs through INSERT RETURNING. Require correct owner/ID correlation, nullable fields, exact decimals, late failure, and same-object retry before enabling a transport on that path. Measure time inside the connector separately; these gains cannot be counted as ORM-only savings. [Transport measurements](../samples/invoice/bench/profile.md) · [Current identity and transaction tests](../samples/invoice/tests/check_db_save.py)

## Secondary runtime requests

- **Connection identity and storable native handles.** Provide a stable per-live-connection identity usable in the transaction registry, normal mysqli/statement fields and typed handle collections. These would simplify closure-backed handles and the SQL session UUID used to recognize nested transactions. The current query also checks transaction and autocommit state; eliminating the UUID alone does not eliminate the whole query. Retest same-connection nesting, independent connections and handle close/reuse. [Transaction registry](../modules/orm/mariadb/transaction.phs) · [Recorded native-handle issues](simple-cpp-workarounds.md)
- **Nullable value containers and boxing.** Retest the recorded compiler cases for nullable strings in typed hashes and nullable-to-dynamic append on the intended upstream revision. Distinguish an absent key from a present null and an empty string. This is a smaller route to removing patch wrappers while compiler-level field tracking is developed. [Item patches](../samples/invoice/write/runtime/item_edits.phs) · [Historical reproducers](simple-cpp-workarounds.md)

## How to evaluate a delivery

Use the current merge writer as a fresh baseline. Compare single-invoice saves, the existing 20,000-invoice complete insert graph, and a mixed partial-update graph with different supplied fields per row. Alternate builds on identical inputs and durable transaction settings. Record full-save latency, ORM time excluding every mysqli call, mysqli time, and allocations/copies in the affected operation. Verify stored values, omitted siblings, published identities and rollback in each variant. Keep the end-to-end gate: a previous parent/note change saved 1.30 ms of paired ORM time yet took 1.92 ms longer on the complete save. [Benchmark controls and results](../samples/invoice/bench/profile.md)
