# OpenM3 model reader

The Simple C++ reader accepts the invoice sample's object literals, arrays, identifier
or double-quoted keys, JSON strings, booleans, null, and inline JS-flavor `fn` values.
It writes one JSON object per input file, in argument order. Each function value
records its parameter names, the half-open byte range of its braced body, and the
offset at which the reader resumed. Offsets refer to the original file.

Prepare the runtime as described below, then build with Linux Clang/libc++, a 64-bit PHP 8.5+ CLI, and a
prepared Simple C++ checkout at the revision in [simplecpp.rev](../simplecpp.rev).
Set `SCPP_ROOT` to that checkout. OpenM3 takes this dependency as a build argument.
The build uses that checkout's default Clang runtime, generated headers and native facts.
The invoice application emits plain typed models. Its compiled query provider obtains storage and relationship metadata from the generated schema catalog. The standalone reflection tool enables attributes for native reference consumers.
The invoice writer uses its prepared occurrence records and scalar binders with the compiler default.

```sh
python3 reader/build.py "$SCPP_ROOT" /tmp/openm3-model-build
/tmp/openm3-model-build/model-reader "$(command -v php8.5)" "$SCPP_ROOT/compiler/host/fragment_worker.php" samples/invoice/src/model/invoice.model
python3 reader/check.py /tmp/openm3-model-build/model-reader "$SCPP_ROOT"
```

The Linux reader opens one compiler fragment worker for the invocation and registers the
original bytes once per input file. OpenM3 parses the surrounding syntax. At each `fn`,
it passes the file handle and byte offset to the compiler, records the returned parameters
and body span, and resumes at the returned byte. Syntax diagnostics identify the input
file and byte. Worker failures propagate as exceptions. The storage-only command runs
without opening a fragment session.

## Build the invoice application from authored models

From the repository root, build both tools against the pinned compiler and register their absolute paths.

```sh
python3 reader/build.py "$SCPP_ROOT" /tmp/openm3-model-build
python3 modules/orm/read/generator/query/build.py "$SCPP_ROOT" /tmp/openm3-provider-build
export SCPP_SOURCE_GENERATORS='{"openm3.models":"/tmp/openm3-model-build/openm3-modelgen"}'
export SCPP_EXPRESSION_PROVIDERS='{"openm3.orm":{"executable":"/tmp/openm3-provider-build/openm3-query-provider"}}'
python3 reader/diagnostics.py php8.5 "$SCPP_ROOT/compiler/main.php" build module.json \
    "$SCPP_ROOT/build/clang/native-layout/facts.json" /tmp/invoice-cpp /tmp/invoice-native \
    /tmp/openm3-model-build/toolchain.json
```

The compiler runs the generator before discovering sources. The generator emits the model classes, rule bodies,
maps, graph adapters, writer code and query schema into a staging directory. The invoice save selector catalog
uses one compiler invocation. A successful generation publishes the complete tree at `invoice-generated/`.
The query provider consumes its `metadata.json`. The diagnostic driver preserves JSON and translates mapped
ranges to half-open byte offsets in the authored file. The tracked invoice snapshot remains available for
benchmarks and tests that deliberately edit generated code.

## Preview occurrence-based table names

Run `model-reader --table-paths App NAMESPACE MANIFEST.json` with the same JSON array
of model file paths used by `--storage`. The output contains `by_path` and
`by_table` JSON objects. This offline preview implements the new naming design.
The invoice writer uses the entry mapping for supplied App scalars and the owned
one-to-one mappings for Address on new and existing Customers and Invoices.
A new parent and its address can be saved together. Their IDs become visible
on the objects when the outer transaction commits. Other
relationship writes in the checked-in sample use the existing invoice storage mappings. Run the boundary checks with
`python3 reader/tests/table_paths.py /tmp/openm3-model-build/model-reader`.

To preview the MariaDB schema, use the same arguments with `--occurrence-ddl`.
Use `--entry-init` separately to print the transaction that creates the
default App row with ID 1. Both commands work offline. The invoice fixture
for this design adds an App scalar and an owned Address under both Customer
and Invoice. Run these commands from the repository root with the built
`model-reader` on your path:

```sh
model-reader --occurrence-ddl App 'Omi\OpenM3\InvoiceProject' samples/invoice/occurrence-schema/manifest.json
model-reader --entry-init App 'Omi\OpenM3\InvoiceProject' samples/invoice/occurrence-schema/manifest.json
```

The two Address tables share one MariaDB sequence, and each has a unique owner
column. The preview targets a fresh schema. Existing installations require
explicit data migration before switching writers or allocators.

## Generate and compile the invoice class

The Simple C++ emitter uses the JSON runtime to read the model and its source
spans. Prepare the compiler checkout once before building the reader:

```sh
(cd "$SCPP_ROOT" && cmake --preset default -DSCPP_ENABLE_IO=ON -DSCPP_ENABLE_PROCESS=ON -DSCPP_ENABLE_NUMERIC=ON -DSCPP_ENABLE_JSON=ON -DSCPP_ENABLE_FILESYSTEM=ON -DSCPP_ENABLE_MYSQLI=ON && cmake --build --preset default --target scpp_io scpp_process scpp_json scpp_filesystem scpp_mysqli scpp_runtime scpp_layout_facts)
```

Generate the classes, compile with the invoice test entry, and run the native program:

```sh
models=samples/invoice/src/model
python3 reader/generate.py /tmp/openm3-model-build/model-reader "$SCPP_ROOT" /tmp/invoice-build \
    "$models"/*.model --storage --metadata-dir samples/invoice/model --entry reader/tests/invoice_rule.phs
/tmp/invoice-build/program
```

The five files under `samples/invoice/src/model/` are the authored sample.
The command regenerates its checked-in runtime JSON in `samples/invoice/model/`.
The native invoice application loads those files without PHP. Both the class emitter
and ORM consume `ModelDefinition` from the Model module. Legacy JSON spelling
`type.name` and authored `type` resolve to the same property type.
A path refinement such as `App.Invoices.Items.Quantity.required` applies at that use.
The generated `InvoiceItem.Quantity` field uses its declaration's optionality.

PHP-flavor Simple C++ (`.phs`) is the default. Each model is a typed `data class`.
The default emits plain classes with compiler reflection disabled. Pass `--reflection` for the native reflection exporter. The native `--storage` and `--library` modes also request reflection.
In that output, typed attributes expose the table and ID sequence, property type and
declaration flags, relation storage, and the method implementing `readonly_if`.
For a JS-authored rule, the PHP method calls a typed function in a generated
`.rules.js` companion. The compiler builds both units together and the body retains
its original byte map.

The invoice application marks its existing `App` model with `"orm.entry": true`.
The invoice provider finds this marker in `metadata.json`. The reflection tool also emits `#[orm.entry()]` on that declaration. With `--flavor js`, the
marked model uses a PHP-flavor declaration because the compiler accepts
reflection attributes in PHP syntax. Other classes and their rules use JS.

Application reflection and native compilation use the same generated
`openm3.module.json` and Clang target facts. The reflection command is:

```sh
php8.5 "$SCPP_ROOT/compiler/main.php" reflection project /tmp/invoice-build/openm3.module.json \
    "$SCPP_ROOT/build/clang/native-layout/facts.json" openm3 orm --require-one=orm.entry
```

Include `openm3_reflection.hpp` and bind `constexpr const auto& root =
App::metadata::module_openm3::entry_model;`. Each element of `root.properties`
provides its field and relationship target. For setup across the module,
`App::metadata::module_openm3::group_orm::visit(consumer)` visits matching ORM
annotations. The native [reflection test](tests/reflection.cpp) uses both APIs.
The previous include name `reflection.hpp` forwards to the application header.
Pass `--library` to generate a header without requiring a root.

Omit `--entry` to generate classes, metadata and maps without linking an application.
Without `--metadata-dir`, runtime JSON is written under `OUTPUT/model/`.
Each map identifies the original model and gives half-open UTF-8 byte ranges.
Generated signatures map to their authored declarations. Copied rule bodies map
byte for byte, so compiler diagnostics can be reported at the original expression.
For this slice a model date uses string storage, optional scalars use nullable
types, and list fields use vectors of their declared element type.

## Offline ORM schema preview

After generating the invoice models in PHP flavor, build the read-only preview
with the same prepared compiler. The adapter reads the generated reflection header
at build time and emits a PHP-flavor model factory for the existing path resolver,
schema builder and MariaDB DDL printer. The invoice sample registers its five model
types in the adapter. The executable starts at `App` and runs from any directory.

```sh
python3 samples/invoice/offline/build.py "$SCPP_ROOT" /tmp/invoice-build /tmp/invoice-preview
/tmp/invoice-preview/schema-preview 'Omi\OpenM3\InvoiceProject' --sql
/tmp/invoice-preview/schema-preview 'Omi\OpenM3\InvoiceProject' --resolve App.Invoices.Items.Quantity
python3 samples/invoice/offline/check.py /tmp/invoice-preview/schema-preview /path/to/compiled/invoice
```

The generated `openm3.required_paths` model attribute carries two space-separated
lists of relative dotted identifiers. The first sets required to true at those
paths and the second sets it to false. Field attributes continue to describe the
declaration itself. The parity check runs the reflected executable in an empty
directory and compares its output with the JSON-backed invoice sample.

## Saving the generated invoice graph

The invoice model generator resolves storage once for reads and writes. The scripts in
`samples/invoice/write/generator/` emit typed binders, prepared writer records and save-selector masks.
The invoice save operations and cached writer metadata live in `samples/invoice/write/runtime/`.
Reusable graph deletion lives in `modules/orm/write/runtime/`.

After editing an authored model, refresh the checked-in
inputs and rebuild the invoice application. Use `--check` to verify regeneration.

```sh
python3 samples/invoice/refresh_writer.py /tmp/openm3-model-build/model-reader "$SCPP_ROOT"
```

For a database created with `--occurrence-ddl`, set `layout` to `occurrence` in
`samples/invoice/writer-storage.json` and rebuild. The compiler tracks this
file as a generator input. For a standalone snapshot, use
`refresh_writer.py MODEL_READER SCPP_ROOT --storage occurrence --output DIR`. The checked-in writer and the
sample's `--sql` command use the legacy layout. Layout selection happens at
build time. It involves no schema probes during a save.

In the fresh layout, `App.Invoices.Items` maps to `Invoices_Items`. Its
`InvoiceId` column scopes membership and deletes. The database supplies
`Id` from the default `NEXT VALUE FOR InvoiceItem_Id_seq` and returns the
identity and owner on insert. Merge, replacement and invoice deletion use
the same prepared storage records. The application generator publishes the selected layout,
model definitions and physical read occurrences in its versioned `metadata.json` catalog.
The compiled query provider loads this declared input from the generator output directory once per
session. Legacy fixture manifests may also supply individual model documents. Each prepared graph
step uses the selected occurrence's keys; a reference carries its canonical home for the next join.
See the [reader migration and acceptance tests](../docs/orm-reader-occurrence-migration.md).

Pass a generated invoice-project `App` to `Orm::db_save($db, $app)`. Put new
invoices in `$app->Invoices`, new items in each invoice's `Items`, and existing
customer objects with a persistent `Id` in `Recipients`. An optional new
`DeliveryNote` shares the invoice's database key. The writer publishes each
invoice's sequence ID on its original object when the outer transaction commits.
A rolled-back graph can be retried on the same objects.

For new invoices, assign the same authored Customer object to each invoice's
`Customer` property in one `db_save`. It can also appear in `App.Customers`.
The writer inserts it once, binds its generated ID to each invoice through the
declared reference column and publishes the IDs after commit. A failed save
can be retried with those same objects. An ID-bearing singular target is
validated in the transaction. On an existing invoice, `set_Customer($customer)`
reassigns the reference to the customer's existing ID, and `set_Customer(null)`
clears it. Omitting the setter preserves the stored reference. Both customer
rows survive reassignment and clearing.

On an existing authored invoice, `Orm::db_save($db, $app)` merges Items and
Recipients. Pass a list of model paths to select collections for replacement,
or call `Orm::db_replace` to replace membership of every supplied writable
collection. The transaction equivalents are `$tx->db_save($app, $replace_paths)`
and `$tx->db_replace($app)`.

```php
$invoice->set_Recipients([$customerB, $customerC]);
Orm::db_save($db, $app, ["App.Invoices.Recipients"]); // Items still merge
```

The invoice writer accepts `App.Invoices.Items` and `App.Invoices.Recipients`.
An empty path list merges both. An unknown path fails the save. The legacy
`Orm::db_save($db, $app, Orm::REPLACE)` selects only the Items path.

`db_replace` keeps omitted collections and scalar fields untouched. For a
supplied Items list it retains matching item IDs and deletes omitted owned
rows. For supplied Recipients it removes obsolete links and preserves customer
rows. Explicitly setting a list to `[]` clears it. A reader-filtered collection
must be explicitly supplied via its setter before replacement.

For scalar patches on existing authored invoices, declare a reusable selector in
`samples/invoice/src/selectors` and regenerate the writer. For example,
`item_quantity.phs` contains `return Invoice::{Items.{Quantity}};`. The
generator consumes the pinned compiler's parsed selector and resolves it to
numeric masks against the authored model. Each declared selector is available
on the cached write model:

```php
$selection = InvoiceWriteModel::get()->selectors->item_quantity;
Orm::db_save($db, $app, Orm::MERGE, $selection);
```

An omitted starting type resolves to the model marked `orm.entry`. For example,
`return Customers.{Email};` and `return App::{Customers.{Email}};` prepare the
same customer field mask. Selector members name properties of the current type.
`*` selects direct writable scalars and the IDs of singular stored references.
Collections and owned subobjects require an explicit path. On the invoice App, `return *;`, `return App::*;` and `return App::{*};`
select `Misc_Scalar`. Only its setter marks it for update. Within `Invoices.{*}`, the wildcard includes invoice scalars
and the Customer reference ID. Omitting the selector from `db_save` still saves
the supplied graph.

After provisioning `$App` and initializing row 1, call `$app->set_Misc_Scalar($value)`
and `$invoice->set_Number($number)` on an existing invoice in the same graph.
The prepared `app_scalar_number` selector or a default `db_save` updates both
in one transaction. Explicit null clears the optional entry field. A missing
entry row fails the save. Legacy databases require the entry table and row
before saving App scalars.

The transaction method takes the selector after the replacement mode too. The
default selects all writable fields. A narrow selector updates the intersection
of selected and supplied scalars. IDs still match rows and verify ownership.
`Invoice::{Id,Number,Items.{*}}` includes the parent number and directly writable
item scalars. Omitted siblings survive merge. An existing invoice may mix identified items and new items in the same list.
For each new item the writer binds the selected scalar values, supplies the owner
ID, and publishes the generated item ID after commit. Unselected optional columns
use their storage defaults. A missing required value or an excluded required
field fails the whole save with its occurrence path. Use `Invoice::{Number,CustomerName,Items.{*}}` to
create an invoice and patch an existing invoice in one selected save. New roots
bind their selected scalar values and receive sequence IDs. The writer attaches
selected items using those IDs and publishes all generated IDs after commit.
Unselected references, recipient links and delivery notes are skipped.

For an existing invoice, `Invoice::{DeliveryNote.{Text}}` is available as
`InvoiceWriteModel::get()->selectors->delivery_note_text`. A supplied note text
updates the owned row. Omitting the note preserves it. Calling `set_DeliveryNote(null)`
explicitly deletes it. A supplied invoice number is outside this selection.

Partial saves use `AppData` to record which fields, links and owned rows the
caller intends to change. Assign the generated root to `$changes->graph` to
combine new invoices and explicit edits in the same `db_save`. Generated
`float` properties have the language's floating-point precision. The decimal
text inputs on the existing write commands remain available for exact values.

Inside `q_transaction`, use `$tx->db_save($app)` or
`$tx->db_delete_records($invoices)`. The static equivalent for deleting generated
invoice objects is `Orm::db_delete_records($db, $invoices)`. The ORM locks weak
references, batches rows by table and owns the delete order. Its write metadata
and the offline write planner both use the same prepared occurrence records. The sample
still defines the supported root collections and edit operations.

Run the MariaDB suite with the optional model reader to include regeneration with
renamed storage, an added scalar and a changed path refinement. The suite uses
a disposable, socket-only database. Configure the [query expression provider](../modules/query/README.md#compiled-query-expressions) for the filtered read/write regression.

```sh
python3 samples/invoice/tests/check_db_save.py "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_PROGRAM" /tmp/openm3-model-build/model-reader
```

For an ORM application, `--storage` also emits `openm3_storage.hpp`. The table,
column, and relationship records come from the same Simple C++ `StorageMapping`
used at build time to prepare writer occurrences. A column has one reflected destination across
routes. Each occurrence stores only the slots whose required flag differs
from the declaration. Regenerate the native header and the writer's prepared
records together after changing a model.
