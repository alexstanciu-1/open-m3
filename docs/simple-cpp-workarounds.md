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
json_encode”. In [invoice_write_plan.phs](../samples/invoice/app/invoice_write_plan.phs),
`add_write_row` builds the grouping key from the operation and length-prefixed
field names. If the PHP flavor gains typed vector encoding, compile a direct
`json_encode($fields)` call and rerun the mixed-patch grouping check before
simplifying that key.

## Preserving SQL NULL in dynamic bindings

On `v0.2/develop-php` at `668d88ad8`, appending a nullable string field directly
to a dynamic list (`$bindings[] = $item->UnitPrice`) lowers to an unconditional
`.value()` and throws `carrier_no_value` for NULL. The expected list element
is boxed null. [invoice_writes.phs](../samples/invoice/app/invoice_writes.phs) uses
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

## Delete input with two typed vector shapes

On `v0.2/develop-php` at `668d88ad8`, a parameter declared
`vector<int>|vector<InvoiceData>` reports “Union requires two distinct required
classes with a common class base”. The desired call accepts either collection
under the same method name. In [invoice_writes.phs](../samples/invoice/app/invoice_writes.phs),
`Orm::db_delete_objects` extracts persistent IDs and delegates to
`Orm::db_delete`. Once the compiler accepts vector unions or typed method
overloads, put both forms under `db_delete` and rerun the MariaDB delete tests.

## Nullable fields in an item patch

On `v0.2/develop-php` at `668d88ad8`, declaring `hash<?string,string>`
reports “Unavailable runtime specialization: hash<nullable<string>,string>”.
An item patch needs a map that distinguishes omitted fields from explicit SQL
NULL. In [item_edits.phs](../samples/invoice/app/item_edits.phs),
`InvoiceItemPatch::set_field` wraps the nullable string in `ItemFieldValue`. When
the specialization is available, store nullable values directly and rerun the
owned-item save test for omitted fields and explicit NULL.

## Binding the transaction connection

On `v0.2/develop-php` at `668d88ad8`, a `private mysqli $connection`
field lowers to `::::scpp::mysqli` and Clang reports “expected unqualified-id”.
In [transaction.phs](../modules/orm/transaction.phs), `DatabaseTransaction::__construct`
captures the connection in a typed zero-argument function. The grouped
`execute` reads the same handle on each invocation. Once a native mysqli
field compiles, store the connection directly,
and rerun the grouped commit, rollback and ID-publication checks.

## Looking up an active group by connection

On `v0.2/develop-php` at `668d88ad8`, comparing two `mysqli` handles with
`$a === $b` reports “Unsupported binary operands or operator”. In
[transaction.phs](../modules/orm/transaction.phs), `DatabaseTransaction::run` uses a MariaDB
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
