# Simple C++ workarounds

## Native JSON nodes as model fields

Observed on `v0.2/develop-php` at `668d88ad8`. Declaring
`public json_node $definition;` on a PHS class should produce a native
`::scpp::json_node` field. The compiler emitted `::::scpp::json_node`, which
Clang rejected with “expected unqualified-id”.

In [json_reader.phs](../modules/model/json_reader.phs), `read_model` keeps
JSON nodes local and copies the supported fields into `ModelDefinition` and
`ModelProperty`. To revisit, build a class containing a JSON node, return its
instance from a function that parses a document, and read the node after the
function returns. Once that builds and preserves the document lifetime, the
model can retain its original definition for attributes the reader does not
yet interpret.

## Encoding a typed string vector for a batch key

On `v0.2/develop-php` at `668d88ad8`, passing a `vector<string>` directly
to `json_encode` failed preparation with “Unsupported first argument type for
json_encode”. In [invoice_write_plan.phs](../samples/invoice/write/runtime/invoice_write_plan.phs),
`add_write_row` builds the grouping key from the operation and length-prefixed
field names. If the PHP flavor gains typed vector encoding, compile a direct
`json_encode($fields)` call and rerun the mixed-patch grouping check before
simplifying that key.

## Preserving SQL NULL in dynamic bindings

On `v0.2/develop-php` at `668d88ad8`, appending a nullable string field directly
to a dynamic list (`$bindings[] = $item->UnitPrice`) lowers to an unconditional
`.value()` and throws `carrier_no_value` for NULL. The expected list element
is boxed null. [invoice_writes.phs](../samples/invoice/write/runtime/invoice_writes.phs) uses
`resolved_text_binding` in `insert_invoice_graph` to box null explicitly.
After a compiler fix, retain the required-field check, retest direct boxing, and rerun the native
db_save integration test, which checks NULL prices alongside non-null quantities.

## Assigning relation fields through an indexed invoice

On `v0.2/develop-php` at `668d88ad8`, assigning
`$data->Invoices[0]->DeliveryNote = new DeliveryNoteData("Reception")`
in the top-level integration fixture in
[db_save.phs](../samples/invoice/tests/db_save.phs) reports “Field assignment
requires writable local storage”. The indexed entry holds the invoice object
whose field should be writable. The fixture assigns through a local invoice
reference instead. Retest the indexed assignment with the native save test
and remove the local references once the compiler accepts it and the stored
note still belongs to the expected invoice.

The writer generator also reproduced this on `8c9b1a5ad`: assigning
`$schema->tables[$key]->pair_key` reports the same writable-storage error.
`samples/invoice/write/generator/write_projection.py::writer_files` retains a named local for
each generated delete table and assigns its junction key through that local.
After an upstream fix, regenerate using the indexed assignment and rerun
the customer and invoice delete tests.

On `7fc9accb5`, the same diagnostic occurs for
`$new->Items[$count - 1]->Quantity = 1.0` in
`samples/invoice/tests/db_save.phs::save_selected_roots`. The retry uses a
local handle to the same last item. Restore the direct assignment and rerun
the selected-root retry case when indexed receivers become writable.

## Delete input with two typed vector shapes

On `v0.2/develop-php` at `668d88ad8`, a parameter declared
`vector<int>|vector<InvoiceData>` reports “Union requires two distinct required
classes with a common class base”. The desired call accepts either collection
under the same method name. In [invoice_writes.phs](../samples/invoice/write/runtime/invoice_writes.phs),
`Orm::db_delete_objects` extracts persistent IDs and delegates to
`Orm::db_delete`. Once the compiler accepts vector unions or typed method
overloads, put both forms under `db_delete` and rerun the MariaDB delete tests.

## Nullable fields in an item patch

On `v0.2/develop-php` at `668d88ad8`, declaring `hash<?string,string>`
reports “Unavailable runtime specialization: hash<nullable<string>,string>”.
An item patch needs a map that distinguishes omitted fields from explicit SQL
NULL. In [item_edits.phs](../samples/invoice/write/runtime/item_edits.phs),
`InvoiceItemPatch::set_field` wraps the nullable string in `ItemFieldValue`. When
the specialization is available, store nullable values directly and rerun the
owned-item save test for omitted fields and explicit NULL.

## Binding the transaction connection

On `v0.2/develop-php` at `668d88ad8`, a `private mysqli $connection`
field lowers to `::::scpp::mysqli` and Clang reports “expected unqualified-id”.
In [transaction.phs](../modules/orm/mariadb/transaction.phs), `DatabaseTransaction::__construct`
captures the connection in a typed zero-argument function. The grouped
`execute` reads the same handle on each invocation. Once a native mysqli
field compiles, store the connection directly,
and rerun the grouped commit, rollback and ID-publication checks.

## Looking up an active group by connection

On `v0.2/develop-php` at `668d88ad8`, comparing two `mysqli` handles with
`$a === $b` reports “Unsupported binary operands or operator”. In
[transaction.phs](../modules/orm/mariadb/transaction.phs), `DatabaseTransaction::run` uses a MariaDB
session UUID to recognize the same connection. `DatabaseTransaction::registry`
retains the registry through a typed static callable because initializing a
static hash with `[]` reports “Expected scalar literal for global initializer”.
Retest native handle identity (including two handles to distinct sessions) and
static registry storage when supported, then simplify the lookup and rerun the
nested-group integration test.

## Building sibling PHP-flavor modules

On `v0.2/develop-php` at `668d88ad8`, declaring a dependency on a module
with its own PHS sources makes its manifest available, but its classes are
unresolved unless the entry manifest also lists those sources. A sample-local
source entry such as `../../modules/model/definitions.phs` is rejected as
noncanonical, and a symlink outside the source root is rejected too.
The [entry manifest](../module.json) therefore lists the Model and ORM sources
relative to the repository root. The [model-reader manifest](../reader.module.json)
likewise lists the shared Model declarations and JSON decoder for the class emitter.
When dependency source discovery is fixed, remove both explicit shared source lists
and rebuild the reader as well as the invoice application. The [invoice manifest](../samples/invoice/module.json)
links to it so the normal sample build still works. Retest a two-module build
with a class used only through the dependency manifest. Once that succeeds,
move the entry manifest back into the app, remove the duplicate source lists,
and rerun the offline checks and native integration suite.

## Reflecting a variable number of path refinements

At v0.2 revision `2f4c1b4fd`, a registered reflection attribute with a
`public vector<string> $paths` member exceeds the supported attribute value
types. Reflection preparation accepts string, integer and boolean members.
OpenM3 would prefer a typed collection of relative path and boolean pairs.
In `reader/generate.phs::generate_model`, the `RequiredPaths` attribute in
`reader/attributes.phs` instead groups the validated dotted identifiers into
two space-separated strings. The build adapter in
`samples/invoice/offline/reflected_models.cpp::overrides` reads each group.
When collection-valued or repeatable attributes become available, reflect two
distinct refinements on one model, including an explicit false, migrate both
ends to individual typed entries, and rerun the offline path and DDL checks.

## Passing the invoice batch's bindings to a generated scalar binder

On v0.2 revision `2f4c1b4fd`, passing a writable field such as
`$item->bind_fields($model->item, $this->bindings)` to a `dynamic &$values`
parameter reports “Reference argument requires stable variable storage: a named
local or parameter”. The intended operation appends to the same batch buffer.
`samples/invoice/write/generator/write_projection.py::binders` generates a
binder taking an `InvoiceInsertBatch` handle. It appends to the handle's values
field in `samples/invoice/write/runtime/invoice_writes.phs::InvoiceInsertBatch`.
When field references are supported, retest passing the buffer directly through
two successive 500-row batches before considering a narrower binder signature.

On `f8d641d09` the same reference restriction applies to
`InvoiceItemWriteFields::bulk($pending, $this->owners, $fields)` with a
`vector<int> &$owners` parameter. The owner vector is read-only during binding.
`samples/invoice/write/generator/write_projection.py::bulk_item_binder` emits a by-value
parameter, used by `samples/invoice/write/runtime/invoice_writes.phs::AuthoredItemInserts::flush`.
When scoped borrowing of fields is supported, regenerate with a borrowed owner
vector and retest a full batch followed by a single-item tail.

A lowering probe on upstream `7fc9accb5` passed a batch's dynamic values field
to a writable reference parameter and its owner-ID vector to a const reference
parameter in the same direct synchronous call. With `SCPP_EXPLAIN_FIELD_BORROWS=1`,
the compiler reported an explicit borrow with no field value copy for both.
The full writer comparison on the pinned runtime found no repeatable save-time
gain from borrowing both inputs. The existing signatures remain in use.
[dev002 binder comparison](../samples/invoice/bench/profile.md#scoped-input-borrows-on-dev002)
[Scoped borrow contract](https://github.com/alexstanciu-1/simplecpp/blob/7fc9accb5/specs/native_reference_safety.md#explicit-whole-field-borrows)

## Nullable qualified invoice type in a field

On v0.2 revision `2f4c1b4fd`, the PHP-flavor field declaration
`public ?Omi\OpenM3\InvoiceProject\Invoice $source;` reports “Expected variable
name”. The desired field holds an optional generated invoice. In
`samples/invoice/write/runtime/invoice_data.phs::InvoiceData`, a file-local type import
lets the field use `?AuthoredInvoice`. After upstream qualified type parsing
changes, compile the fully qualified declaration and rerun the generated graph
rollback and identity tests before simplifying the import.

## Caching mysqli statements by SQL

With the PHP-flavor compiler at `2f4c1b4fd`, inserting a prepared handle into
`hash<mysqli_stmt,string>` fails compilation with “Unavailable runtime
specialization”. The expected behavior is a typed hash retaining each handle.
In `modules/orm/mariadb/batch_sql.phs`, `SaveStatements` stores a
`SaveStatement` object containing the handle. When the specialization is
available, insert and retrieve a handle directly, remove the wrapper, and rerun
the save/rollback tests and the prepare/close counts in the transport benchmark.
Direct mysqli and mysqli_stmt properties on these two classes also emit
`::::scpp::mysqli` and `::::scpp::mysqli_stmt`, rejected by Clang. Each
object retains its handle in a typed closure until native fields compile.
On the provider pin `8c9b1a5ad`, `OpenM3QuerySession` in
`modules/orm/read/runtime/query.phs` uses the same connection closure and
`SaveStatement` holder for its single cached read statement. When direct
handle fields are available, retest connection switching, result ownership
and eviction with the invoice provider regression before simplifying these fields.

## Qualified ORM entry type in an expression companion

Resolved in [Simple C++ `8c9b1a5ad`](https://github.com/alexstanciu-1/simplecpp/commit/8c9b1a5ad).
At `25af154fd`, a generated PHP return declaration ending in
`): Omi\OpenM3\InvoiceProject\App {` failed with `Expected {` at the first
backslash. The compiler now parses the full model path. The original
`QueryProviderSession::respond` result works directly for both the projected
collection and the whole root. The [invoice regression](../samples/invoice/tests/query/provider/check.py)
exercises both paths against MariaDB.

## Typed mysqli result destinations in a query companion

On Simple C++ `8c9b1a5ad` with the experimental typed mysqli publication,
`db_read_one_int_string($stmt, $id, $item->Number)` fails in a generated
PHP companion with “Reference argument requires stable variable storage: a
named local or parameter”. The desired destination is the public string field.
`ProviderPlan::body` in `modules/orm/read/generator/query/plan.phs` supplies named
integer and string locals, then initializes the invoice fields after a hit.
If mutable field arguments become supported, rerun the invoice provider
regression with the property argument and benchmark it against the locals.
The optional invoice Id also needs a conversion from the non-null integer.

### Save-mode constants in parameter defaults

On Simple C++ `8c9b1a5ad`, a method parameter declared as
`string $items_mode = Orm::MERGE` fails with `Parameter defaults require literals`.
The typed string constant works in method bodies and at call sites. In
`samples/invoice/write/runtime/invoice_writes.phs`, both `Orm::db_save` and
`OrmTransaction::db_save` use the equivalent literal `"merge"` in their
signatures. When named constants become valid defaults, substitute `Orm::MERGE`
in both signatures and rerun `samples/invoice/tests/check_db_save.py` to verify
omitted arguments and explicit replacement on both entry points.

## Bulk item execution on dev002 with Connector/C 3.4.10

On Simple C++ `f8d641d09` with MariaDB 11.8.9 and Connector/C 3.4.10,
prepare a single-tuple item INSERT RETURNING on a fresh statement, populate a
mysqli_batch with three items and call `execute_batch`. In
`runtime/src/mysqli/mysqli.cpp::execute_typed_batch`, the pre-execution
`mysql_stmt_free_result` returns 1 and sets statement errno 5025 ("Statement
has no result set"). The runtime propagates the cleanup failure before issuing
the bulk write. The expected result is three generated item/owner pairs.
The affected OpenM3 call is `samples/invoice/write/runtime/invoice_writes.phs::AuthoredItemInserts::flush`.
Rollback left invoice, item, note and recipient tables empty.

For diagnosis only, an isolated copy of that runtime treated errno 5025 on
this cleanup call as an empty previous result and propagated all other errors.
A separate control ran the identical unmodified writer with Connector/C 3.3.17
on the same server. No OpenM3 workaround or shared library change was installed.

Resolved in the [upstream fix](https://github.com/alexstanciu-1/simplecpp/commit/9f29ef0d03728d8856aa931ae0c57a13f4c85c86), included in the invoice toolchain pin. On dev002 the first bulk execution and the 501-item tail passed with native 3.4.10. The runtime regression also checks that duplicate-key error 1062 propagates. The writer uses the ordinary upstream API. [Fixed-runtime comparison](../samples/invoice/bench/profile.md#dev002-upstream-fix-verification)


## Passing the graph step to a streaming row consumer

At `5524a021e`, calling `$run->consume($index, $this, $row)` inside an
`OpenM3GraphStep` method fails with “Owning this values for classes are deferred”.
The consumer needs the live step handle for its relationship layout. In
`modules/orm/read/runtime/graph.phs`, `openm3_consume_batch` accepts the
step handle explicitly and consumes either typed cursor through EOF. Retest the direct
method call when owning class receivers are supported. The loop may then move
onto the step while retaining cursor cleanup before rollback.

## Choosing a default selector from a readonly member

On Simple C++ `36474bbf3`, `$selector ?? InvoiceWriteModel::get()->selectors->all`
in `OrmTransaction::db_save` reports “Coalescing requires identical shared class
handle types”. The operands are a nullable InvoiceSaveSelection and a readonly
InvoiceSaveSelection member. The intended result is a nonnull selection.
The writer initializes from the cached default and overrides it after an explicit
null check. Retest the original expression on the next compiler update and
restore it when both omitted and explicit selectors pass the writer suite.
[Save entry point](../samples/invoice/write/runtime/invoice_writes.phs)

On `3f6c46ad9`, `InvoiceSaveSelection::__construct` in
[writer_model.phs](../samples/invoice/write/runtime/writer_model.phs) also rejects
`$root_fields ?? new SaveFieldMask($unrestricted, [])` with that diagnostic.
The optional mask and fallback refer to the same class. An empty vector
parameter default (`vector<int> $root_words = []`) also fails with “Parameter
defaults require literals”. The constructor uses a null check before storing
the mask. Retest the coalescing expression with both an omitted and a supplied
mask, then restore it when both compile and the root selector tests pass.

### Nullable uint32 identities

On Simple C++ `7fc9accb5`, a model with `public ?uint32 $Id;` and the
`numeric` runtime module fails with `Unavailable runtime specialization: nullable<uint32>`.
A required `uint32` field compiles. In `reader/generate.phs`, `generate_model`
therefore emits nullable `int` for the implicit identity and `class_field_type`
uses the same carrier for optional uint32 fields. This preserves the unsaved
null state and the complete SQL range. Required uint32 fields use the native
width. When the runtime publishes the nullable specialization, restore
`?uint32` in both emitter paths and retest generated classes, native row
decoding, ID publication on commit and rollback/retry at the uint32 boundary.

## Reading an ID vector's length before building its position index

On `47ffff815`, reading `$size = count($ids);` before
`$positions = index_positions($ids, index_strategy::hash);` reports
“Position index requires confined lookup and stable ID storage” at the
earlier read. Observing the length of the owned local leaves its storage
stable. In the benchmark's `page_loop`, count rows as they are appended
in all three variants. Retest the original length read and remove the
counter when the compiler recognizes it as a stable observation.
[Parent attachment benchmark](../samples/invoice/bench/qquery/parent_positions.py)

## Capping the Customer insert batch

On `v0.2/develop-php` at `4a07064f0`, using
`$end = min($begin + 500, $count);` with integer inputs in
`PendingCustomers::write` failed preparation with “Unknown function: min”.
The writer caps the exclusive end at the record count with an integer
comparison. When the PHP flavor supports the two-integer minimum, restore
the expression and verify the final short batch. [Batch calculation](../samples/invoice/write/runtime/invoice_writes.phs)

## Rebuilding tools after application source generation

At `c1f3c8010`, build the root invoice module, then build `reader.module.json` or
`query-provider.module.json` from the same directory. Simple C++ reports
“Cannot track a symlinked input directory” for `invoice-generated`. The two tools
declare explicit source lists and should build independently of the application's
published generation. `tools/tool_project.py::tool_project` stages their declared
sources and model dependency into their respective build directories. After an
upstream fix, repeat application → reader → provider builds in one checkout;
restore direct manifest builds and keep staging only for the historical typed-pair benchmark.

## Entry-relative writer selector declarations

At the OpenM3 pin `3f6c46ad9`, `parse php` accepts `return App::{*};`.
It rejects `return App::*;` with “Expected identifier” and `return *;` with
“Expected variable name”. OpenM3 writer declarations accept all three forms.
`selector_input` in [save_selectors.py](../samples/invoice/write/generator/save_selectors.py)
supplies the declared entry type and outer braces for shorthand before calling
the compiler. Fields, nesting and wildcards still pass through its selector
parser. If upstream adds entry-relative selector parsing, retest the three
forms and `Customers.{Email}` with the writer suite and remove the source
normalization once they return equivalent selector trees.

## Encoding the offline table maps

At `3f6c46ad9`, passing a `hash<string,string>` directly to `json_encode` fails
at compile time with “Unsupported first argument type for json_encode”. The
desired output is a JSON object with the hash's keys and values.
`reader/generate.phs::table_map_json` encodes each key and value through the
scalar JSON encoder. Retest direct encoding on a compiler with typed hash
support and replace the helper once `reader/tests/table_paths.py` passes.

## Configuring owned selectors and publishing optional identities

At Simple C++ `3f6c46ad9`, a fluent selector setter declared to return the
selector and ending in `return $this;` failed to compile. The expected
result is the same selector instance. In
`samples/invoice/write/runtime/writer_model.phs::InvoiceSaveSelection::set_owned_mask`
the setter returns void, and `samples/invoice/write/generator/save_selectors.py` emits a
separate call after construction. Retest a chained setter before folding
these calls into selector construction.

At the same revision, passing `$commit ? $row->allocated : null` to
`orm_finish_insert(?int)` failed type checking. The expected argument is a
nullable identity. In `samples/invoice/write/generator/owned_projection.py::bind_method`
the emitted commit callback calls the setter separately in each branch.
Retest the conditional argument with the native compiler and the rollback
and retry case before simplifying the callback.

### Billing purchase commitments and float-valued hashes

At the billing-small compiler pin `c1f3c8010`, declaring
`$units hash<float,int> = [];` fails with “Unavailable runtime specialization:
hash<float,int>”. The intended operation is to accumulate fractional quantities
by purchase-limit position. In `samples/billing-small/billing/purchasing.phs`,
`authorize_purchase` stores units and net cents together in a
`PurchaseCommitment` per position. Retest the scalar declaration on compiler
upgrade. The grouped record remains useful when both balances are needed.

### Billing party snapshot and coalescing optional names

At `c1f3c8010`, passing `$company->LegalName ?? $party->LegalName` to
`set_LegalName` when both operands are nullable strings produces “Coalescing
fallback requires the exact payload type or a matching nullable<int>”.
In `samples/billing-small/billing/issued_parties.phs`, `issue_party` initializes
the snapshot from the party and overrides it only for a present registration
name. After upgrading, retest the two-nullable-string expression with a
nullable-string setter and restore direct coalescing when supported.

The same float-valued hash limitation also occurs with string keys at
`c1f3c8010` (`hash<float,string>`). In
`samples/billing-small/billing/carrier_manifest.phs`, `receive_consignment`
uses a `DeliveryRejection` per numeric position so the delivery quantity and
condition travel together. Retest the scalar specialization on upgrade.
