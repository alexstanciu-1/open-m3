# OpenM3 query parser

Call `(new QueryParser())->parse($source)` to read a query shape. Each selection
stores its field and clause spans as half-open byte offsets into the owned query
source. Dotted selectors expand into child selections. Diagnostics report the
byte at which parsing failed.

```text
root       = name ".{" selections [WHERE expression] [ORDER BY order-list] [LIMIT page [OFFSET page]] "}"
selection  = name ["." (selection | "{" selections [WHERE expression] "}")]
selections = selection ("," selection)*
order-list = name [ASC | DESC] ("," name [ASC | DESC])*
page       = unsigned-integer | "?"
```

WHERE supports parenthesized AND/OR expressions with SQL precedence, scalar
comparisons, IS [NOT] NULL, [NOT] LIKE, and [NOT] IN (?) with a list argument.
Comparison operands can be binds, numbers or single-quoted strings. Double a
single quote inside a string. Keywords are case-insensitive. Identifiers are
ASCII, and bind indices follow source order across all scopes. Root pagination
also accepts LIMIT offset,count. Root ordering uses mapped scalar fields and
adds the primary key as a deterministic tie-breaker. Child WHERE clauses filter
a relationship for each selected owner. Relationship paths in a parent condition
use correlated EXISTS. A singular relationship itself supports IS [NOT] NULL.

From the repository root, build and run the scope and diagnostic tests using a
prepared Simple C++ v0.2 Clang checkout. Add `--bench` to compare native tree
construction with the archived Omi-frame PHP tokenizer on identical text.

```sh
python3 samples/invoice/tests/query/check.py "$SCPP_ROOT" --bench
```

The benchmark reports median microseconds per query across five runs of
100,000 iterations. Each run includes one process startup. The legacy column
times `QModelQuery::Parse`, which tokenizes the input. Its relational planning,
hydration, and database access are outside the measurement.

## Prepare a MariaDB read

The standalone invoice C++ reference reader reads the typed parser tree and the application's generated
`openm3_storage.hpp`. This header binds the shared storage mapping to
`openm3_reflection.hpp` at compile time. The invoice consumer in
`samples/invoice/tests/query/read_plan.cpp` uses both generated interfaces:

```cpp
auto tree = App::parse_query_(scpp::string("Invoices.{Number,Items.Description WHERE Id>=?}"));
auto plan = openm3::read::prepare(*tree.operator->());
```

A step describes a collection and its result columns. Its identity slot can
also supply the input IDs for any child step referencing it. A child has an
owner slot for attachment. Bind its owner IDs in order, followed by its
optional predicate input. `batch_sql(n)` expands only those owner placeholders.
An empty batch needs no statement. Numeric literals are owned by the plan and
caller placeholders retain their query-wide index. The parsed tree can then be
released. A filtered child records partial membership. Apply the step's
completion status to **every registered owner** after successful execution,
including owners with zero matching rows.

`RowDecoder<Owner>` binds projected columns to the generated model's scalar
members once. Its text-row view borrows MariaDB value and length arrays.
Decoding creates an owned native object. The step records selected fields,
including selected nulls, and identity/owner slots for graph assembly.
Keep that projection information with partial results passed to persistence.

This slice prepares root collections, owned one-to-many branches, and collections
stored through a junction. For `Invoices.{Recipients.{Id,Name}}`, the second
statement selects the invoice key from InvoiceRecipients and the customer ID
and Name from Customers. A WHERE inside Recipients filters its memberships.
A root WHERE on Recipients compiles to a correlated EXISTS and qualifies invoices.

Prepare a `JunctionDecoder<Collection, Row>` once for the child step. Pass the
registered invoice IDs and the executed cursor to `load`. Its result contains
a collection for each owner ID, including empty selections, and a complete or
filtered membership status. Publish those collections after successful fetch.
The planner orders the child result by target identity, so the decoder retains
one customer handle while attaching all links to that customer in this result.
Identity sharing in this low-level decoder is scoped to one load. Shared-key
singular reads use the child identity as the owner key.

## Execute an invoice page

Application code uses compiled `query {}` sites with typed captures. The following sample C++ API retains runtime selector strings, positional values, and selection metadata on empty results. The [retirement plan](../../docs/native-reader-retirement-plan.md) records the API decisions.

Include `samples/invoice/app/invoice_reader.hpp` after the compiled model and
parser definitions, using the sample’s bundled benchmark headers. Keep the
MariaDB connection alive for the lifetime of the reader.

```cpp
using namespace openm3::read;
openm3::invoice::InvoiceReader reader(db,
    "Invoices.{Number,Items.Description,Recipients.Name,DeliveryNote.Text "
    "WHERE CustomerName=? ORDER BY IssueDate DESC LIMIT ? OFFSET ?}");
std::array<Argument, 3> params{Scalar(std::string("Acme")), Scalar(20), Scalar(0)};
auto page = reader.run(params);
```

Construct the reader once and reuse it with new values. The executor fetches the
root page first, then only its selected relationships in batches of up to 500
owners. It retains one MariaDB statement shape per step and shares customer
objects across owner batches in the same graph. A multi-step read on an idle
autocommit connection uses a read-only repeatable-read snapshot. On a
caller-managed connection the caller controls isolation and transaction lifetime.

The result owns its graph and projection. An object's identity is hydrated even
if Id was omitted. `delivery_note_state(i)` distinguishes unloaded, present,
absent, and no match under a filtered selection. `selected(field)` reports
collection completeness or omission. These states belong to the read result;
partial saves still use the writer's explicit edits. Pass a `std::vector<Scalar>`
as the argument for IN (?). An empty list matches no rows (NOT IN matches all).
Values, including strings and pagination arguments, travel as prepared binds.

```sh
python3 -B samples/invoice/tests/query/read_plan.py "$MODEL_READER" "$SCPP_ROOT" --db --bench
python3 -B samples/invoice/tests/query/read_plan.py "$MODEL_READER" "$SCPP_ROOT" --compare-provider "$QUERY_PROVIDER"
```

The optional database check executes the prepared SQL against a temporary
MariaDB instance. The optional microbenchmark measures preparation from an
already parsed tree and decoding a single invoice from borrowed buffers.

### Recipient junction benchmark

The database check also reads 1,000 invoices, 3,200 memberships and 100 distinct
customers. Two hundred invoices have no recipients. The projection fetches invoice
Id and recipient Id and Name. The local MariaDB socket run used three warmups
and 31 measured reads per transport. Both SQL steps and their decoders were reused.

| Transport | Read through graph attachment, p50 | Execute and buffer both results, p50 (DB + connector) |
|---|---:|---:|
| Prepared | 2.86 ms | 2.54 ms |
| Direct | 3.00 ms | 2.66 ms |

The full timer includes binding, fetch, decode and attachment. It ends before
verification and graph destruction. These are independent medians from one run.

## Profile a complete invoice read

```sh
python3 -B samples/invoice/tests/query/read_plan.py "$MODEL_READER" "$SCPP_ROOT" --profile
```

The benchmark requires MariaDB Connector/C development headers and a local
MariaDB server binary. It seeds a temporary database with 1,000 invoices
and 4,000 items. Every fifth invoice has no items. Half have a null issue
date. It loads the first 1, 100, or 1,000 invoices and attaches the selected
items to generated invoice objects. Before timing it checks all selected
values and the membership of each collection.

The native client keeps one Unix-socket connection open and disables the query
cache. Fresh reads parse, plan and prepare two server statements each time.
Prepared reads use native integer key and double quantity result bindings.
Direct reads use MariaDB's text protocol and render only the benchmark's
integer inputs. Reused plans retain decoders and, for the prepared protocol,
connection-local statements of the same SQL shape. An ascending batch of three
or more consecutive owner IDs uses two inclusive bounds. Sparse batches use
the exact ID list. The harness runs both distributions on the same data.

Client DB-call timings include execution, transfer and result buffering.
Driver fetch includes conversion to bound buffers for the prepared protocol.
The independent server-only pass uses MariaDB session profiling for 12 reused
reads of each shape and protocol. These measurements overlap the client DB
calls and must not be added to them. Decode allocates the native objects and assigns their fields.
Attachment includes building the parent index. Release covers result buffers,
the returned graph, and per-read resources. Other includes per-row timing
overhead and unclassified work.

Phase times are arithmetic means in microseconds across 51 reads after five
warmups per mode. Interleaved controls run the same workload with only the
end-to-end timer and report p50 and p95. Connection setup and seeding are
outside the measurement.

### Invoice benchmark result at Simple C++ `802514ac0`

MariaDB 10.11.14, local Unix socket, December 1, 2026. Times below are
milliseconds. Direct fresh rebuilds the ORM plan. Direct reused caches that
plan and still sends SQL text on every execution.

| Result | Scope | Prepared fresh p50 | Prepared reused p50 | Direct fresh p50 | Direct reused p50 |
|---|---|---:|---:|---:|---:|
| 1 invoice, 5 items | End-to-end | 0.572 | 0.264 | 0.319 | 0.310 |
| 100 invoices, 400 items, consecutive IDs | End-to-end | 1.256 | 0.953 | 0.955 | 0.912 |
| 1,000 invoices, 4,000 items, consecutive IDs | End-to-end | 5.006 | 4.607 | 4.266 | 4.061 |
| 1,000 invoices, 4,000 items, sparse IDs | End-to-end | 6.250 | 5.198 | 8.720 | 8.738 |

The same-host baseline for 1,000 consecutive invoices was 7.939 ms fresh
and 6.821 ms reused with prepared statements. After the changes the
corresponding reused p95 went from 7.357 to 5.677 ms. The direct reused
p95 was 4.817 ms for consecutive IDs and 9.628 ms for sparse IDs.

| Stage, fresh read of 1,000 consecutive invoices | Attribution | Prepared share | Direct share |
|---|---|---:|---:|
| Parse, plan and set up decoders | ORM | 0.3% | 0.4% |
| Prepare statements and bind result buffers | DB + connector | 10.7% | 0.0% |
| Input binding or rendering | Client | 0.1% | 0.1% |
| Execute both queries and buffer results | DB + transfer + connector | 45.4% | 59.2% |
| Fetch buffered rows | Connector | 13.6% | 2.9% |
| Decode models and attach items | ORM | 15.2% | 22.3% |
| Release resources, other work and instrumentation | Mixed client | 14.7% | 15.1% |

Percentages use instrumented mean totals of 5.918 ms and 5.121 ms respectively.
The server-only measurements below come from a separate pass on reused queries.

| 1,000 invoices | Attribution | Prepared root | Prepared items | Direct root | Direct items |
|---|---|---:|---:|---:|---:|
| Consecutive IDs | MariaDB server | 0.578 | 2.013 | 0.588 | 2.112 |
| Sparse IDs | MariaDB server | 0.598 | 2.823 | 0.671 | 6.778 |

## Compiled query expressions

The invoice provider uses the `v0.2/develop-php` revision in [simplecpp.rev](../../simplecpp.rev).
Point `SCPP_ROOT` at a checkout of that revision. Rebuild the runtime publication
with process support for model fragments, I/O for the provider, JSON and filesystem for the schema, and mysqli for the invoice application.
From the OpenM3 root, run:

```sh
test "$(git -C "$SCPP_ROOT" rev-parse HEAD)" = "$(cat simplecpp.rev)" &&
  (cd "$SCPP_ROOT" && cmake --preset default -DSCPP_ENABLE_PROCESS=ON -DSCPP_ENABLE_IO=ON -DSCPP_ENABLE_NUMERIC=ON -DSCPP_ENABLE_JSON=ON -DSCPP_ENABLE_FILESYSTEM=ON -DSCPP_ENABLE_MYSQLI=ON &&
   cmake --build --preset default --target scpp_process scpp_io scpp_json scpp_filesystem scpp_mysqli scpp_runtime scpp_layout_facts) &&
  python3 reader/build.py "$SCPP_ROOT" /tmp/openm3-model-build &&
  python3 modules/orm/read/generator/query/build.py "$SCPP_ROOT" /tmp/openm3-provider
export SCPP_SOURCE_GENERATORS='{"openm3.models":"/tmp/openm3-model-build/openm3-modelgen"}'
export SCPP_EXPRESSION_PROVIDERS='{"openm3.orm":{"executable":"/tmp/openm3-provider/openm3-query-provider"}}'
```

The invoice module registers `query` and its model and storage inputs. Set the
environment for builds using that module, including staged writer tests.
The executable reads the registered runtime model JSON in the application
directory, finds its single entry and builds OpenM3's storage mapping.
On a changed build the compiler discovers query signatures first. A local
inferred from one query result can therefore be captured by a later query.
After discovery the compiler pipelines one protocol-v1 `generate` request per
freshly parsed site. A reusable site needs no handle in the new process. OpenM3 replies to each line immediately in order,
using its parsed handle and the application storage mapping shared by the
session. Each reply retains its own request ID and diagnostic offset.
An unchanged build can reuse the bundle without launching OpenM3.
A comment edit invalidates the query sites in the edited source. Changing a
capture type in another file invalidates the sites that use the changed type.
Editing a declared schema input or changing the provider executable invalidates
all sites. Protocol v1 reports a boolean capture as `bool_t`. Simple C++ spells
the parameter `bool` in the generated PHP-flavor declaration.

Run the 20-file, 1,000-site acceptance check against the native invoice provider.
Each invocation keeps one output directory across its sequence of edits.

```sh
python3 samples/invoice/tests/query/provider/site_reuse.py "$SCPP_ROOT" /tmp/openm3-provider/openm3-query-provider
python3 samples/invoice/tests/query/provider/site_reuse.py "$SCPP_ROOT" /tmp/openm3-provider/openm3-query-provider --resident
```

Select the application's connection with `OpenM3Query::use_connection($db)`.
A PHP expression such as `query { Invoices.{Number WHERE Id=$id} }` returns
the invoice collection. JS uses `Id=id`. Prefix the query with `ROOT` to
receive the application graph. The provider emits a prepared scalar collection
read with typed field assignments. It supports mapped root collections,
scalar projections, captured scalar comparisons, grouped conditions, null
tests and scalar ordering. Flat model reads accept `Id IN ($ids)` and
`Id NOT IN ($ids)` on the mapped integer identity. JS uses `Id IN (ids)`.
The capture can be a vector of int (int64), int32 or uint32. The parser marks the entire compiled query
ineligible for prepared statements when it sees either membership operator.
For supported flat reads the provider emits a direct SELECT, renders integer IDs
as decimal literals, and streams typed output slots by column position. Empty
IN is false and empty NOT IN is true, including inside grouped conditions.
Flat reads also accept `Number IN ($numbers)` and `Number NOT IN ($numbers)`
when the mapped field is a string and the capture is a `vector<string>`.
Date fields also accept string vectors. Integer and decimal fields accept integer and floating-point vectors respectively, including in scoped child and related-field predicates. Floating-point list values use SQL approximate-number literals to match the bound-double comparison.
Each string element uses the existing UTF-8 hex literal encoder, including an empty
string or a value containing a quote. Empty vectors follow the same empty-set
rules as ID vectors. Repeated values preserve SQL membership semantics. Ordinary scalar-only reads
remain eligible for prepared execution. Future dynamic SQL blocks should clear
the same parser flag when their syntax is introduced.

Compiled graph reads also accept an integer vector on the root identity, for
example `Invoices.{Number, Items.{Description} WHERE Id IN ($ids)}`. The root
SELECT uses direct SQL within the graph snapshot. Its typed cursor feeds the same graph decoder and execution-local model maps as prepared child cursors. Returned
owner IDs drive the prepared child batches. An empty IN predicate qualifies
no owners on its own, so the executor issues no child SELECT. An empty NOT IN
predicate allows all otherwise qualifying owners.

Prepared child batches use `execute_id_slice(ownerIds, offset, count, scalarFormat, ...)`. The type string covers only the trailing captures. For a filtered singular join in a child step the planner restricts the owner table first, keeping the ID placeholders ahead of the joined predicate. The plan retains the scalar binding operation, and each connection caches the full and tail statement shapes within its bounded graph cache. Attachment uses the owner column's compiled ordinal. An empty owner page schedules no child statement.

A list on a collection's mapped identity filters its returned members:
`Invoices.{Items.{Id WHERE Id IN ($itemIds)} WHERE Id IN ($invoiceIds)}`.
Each SELECT with a captured list uses direct SQL. A child-only list leaves the
root eligible for prepared execution. An empty child IN gives each qualifying
parent an empty collection. Empty NOT IN admits all otherwise matching items.
Both mark the selected collection as filtered. A local mapped string field
supports the same child filter, for example
`Invoices.{Id, Items.{Id WHERE Description IN ($labels)}}` with
`vector<string>` labels. Only the child SELECT needs direct SQL in this example.

In the parent WHERE, `Items.Id IN ($ids)` and `Items.Id NOT IN ($ids)`
qualify invoices through a correlated EXISTS before ordering and pagination.
Either form requires at least one qualifying item. An invoice with no items
therefore fails both predicates, including NOT IN with an empty list.
An unfiltered Items selection loads all items of each qualifying invoice.

Flat compiled reads also accept explicit rows, for example
`(CustomerName, Number) IN (('Acme', $number), ($customer, 'B'))`.
Each row has one non-null literal or scalar capture per mapped column, in
the same order. The provider checks column names, row widths and cell types.
Both IN and NOT IN compare whole rows and run as direct SQL. An empty outer
list follows the scalar membership rules above.

A single vector of typed records can supply the rows in either host flavor:
`(CustomerName, Number) IN ($keys)` in PHP or `(CustomerName, Number) IN (keys)`
in JS. Each record supplies public scalar members named `CustomerName` and
`Number`. The query tuple determines their order. The generated companion
reads those members directly and passes them to typed SQL literal encoders.
An empty vector makes IN false and NOT IN true.

Explicit rows can nest, for example
`(Id, (CustomerName, Number)) IN ((7, ('Acme', $number)), (11, ('Other', 'INV-011')))`.
Every row must match the column tuple at each level. The same form works with
NOT IN. Captured record vectors currently require a flat column tuple.

For both host flavors, the provider returns `Omi\OpenM3\InvoiceProject\App`
as the root type. The compiler projects `Invoices` when `result_property` is
`"Invoices"` and returns the whole graph when it is `null`. Run the full
invoice regression on the pinned compiler:

```sh
python3 -B samples/invoice/tests/query/provider/check.py "$SCPP_ROOT" /tmp/openm3-provider/openm3-query-provider
```

The test checks source diagnostics, changes the mapped invoice table, checks
incremental publication, and executes PHP, JS and whole-root expressions against
a disposable MariaDB.

### One-ID invoice statement reuse

`OpenM3Query::use_connection($db)` starts a query session. Within that session,
consecutive reads with identical SQL reuse the most recent prepared statement
and bind fresh values on each call. A different SQL shape replaces the cached
handle. Selecting a connection starts a fresh cache, including when reselecting
the same handle. An execution or result-fetch setup failure evicts the statement.
Model-returning queries drain a forward-only cursor before returning.

On local MariaDB 10.11.14 over a Unix socket, the benchmark alternated IDs 7
and 11 and verified the hydrated ID and Number on every read. Both builds used
Simple C++ `8c9b1a5ad`, Clang `-O1`, and byte-identical generated query
companions. Each trial used one connection, 32 warm-up reads, and 2,000 timed
reads. The build order was fixed and execution order alternated across 12 pairs.

| Per timed trial | Prepare every call | Reuse |
|---|---:|---:|
| Median elapsed µs/read (DB, driver and ORM combined) | 276.3 | 145.1 |
| Server prepares | 2,000 | 0 |
| Server executes | 2,000 | 2,000 |
| Server closes | 2,000 | 0 |

The median paired latency reduction was **47.8%**. The first prepare for reuse
occurred during warm-up. Elapsed time spans the lookup loop and result checks,
using a server timestamp at each end. It excludes connection setup. This run
did not separately instrument driver, server or decoding time.

To reproduce from the repository root:

```sh
git show ca82cb6:modules/query/provider/runtime.phs > /tmp/openm3-query-baseline.phs
python3 -B samples/invoice/bench/query_reuse.py "$SCPP_ROOT" \
    /tmp/openm3-provider/openm3-query-provider /tmp/openm3-query-baseline.phs
```

The [typed result prototype](../../prototypes/mysqli_typed_result/README.md)
specializes the one-ID invoice projection when the build toolchain publishes
a typed mysqli fetch. The general model reader uses typed cursor slots from Simple C++ `36474bbf3`. The provider emits one output kind per SQL column, including owner and joined identity columns. Graph steps retain the immutable layout with the query plan. Flat model reads cache their most recent layout on the session. Each execution owns its cursor buffers. Generated adapters test SQL NULL and read integers, floats and strings directly into model fields.

### Computed and grouped projections

A compiled query can select local scalar columns, `LENGTH(expr)`,
`CONCAT(expr, ...)` and `COUNT(*)` or `COUNT(expr)`. Give each computed
output an explicit `AS` alias. Aliasing a stored column also requests a
projection. The provider returns an `OpenM3Projection` cursor and emits one
shared runtime call with SQL, bind information, labels and result kinds.
Resolve an alias once before iterating. Each typed getter returns a nullable
value. Plain unaliased field selections still hydrate models.

```php
$minimum = 2;
$groups = query { Invoices.{CustomerName, COUNT(*) AS InvoiceCount GROUP BY CustomerName HAVING COUNT(*)>$minimum} };
$name = $groups->slot("CustomerName");
$count = $groups->slot("InvoiceCount");
while ($groups->next()) {
    echo $groups->text($name), " ", $groups->integer($count), "\n";
}
```

WHERE accepts scalar function operands and bound comparisons. GROUP BY takes
local columns, HAVING accepts one aggregate comparison, and projection ORDER
BY takes selected labels. Internal SQL aliases are ordinal. Grouped SQL has
no automatic identity column or identity ordering. This first version handles
one table and uses the pinned mysqli buffered row transport. Relationship
aggregates and typed native projection buffers remain open.

Run the paired benchmark with the stock provider and compiler from the invoice
provider regression:

```sh
python3 -B samples/invoice/tests/query/provider/check.py "$SCPP_ROOT" "$PROVIDER" --bench
```

On the local MariaDB socket, eleven alternating pairs of 1,000 grouped reads
returned one group from seven seeded invoices. Both versions used the same
SQL, connection, shared statement cache, input bind and result checks. Median
end-to-end time was 521.77 µs/read for handwritten decoding and 536.11 µs/read
for the projection. The median within-pair overhead share was 1.12%
(`(projection - handwritten) / projection`). This measures the incremental
projection layer on a small grouped query. It includes DB and driver time in
the denominator and excludes costs common to both implementations from the
difference.

### Compiled relationship graphs

```php
$invoices = query {
    Invoices.{Number, Customer.{Name}, Recipients.{Name, Email},
        Items.{* WHERE UnitPrice>$minPrice} WHERE Items.Quantity>$minQuantity}
};
```

The graph provider resolves each occurrence from the application storage mapping.
A singular owner-side reference declares its physical column with
`storage.reference`, e.g. `CustomerId` for the optional invoice customer. The
root query joins singular targets and uses a correlated EXISTS for the
quantity condition. Each selected collection uses a separate owner-key batch.
An item can qualify its invoice while a different item passes the price filter.
Each step retains its own capture indexes. In this example the root binds
capture 1 and the item step binds capture 0 after its owner IDs.

The model build (`reader/generate.py --storage`) emits one `<Model>.graph.phs` source per mapped model,
containing its typed decoder and identity map. Each graph adapter reserves 16 identities on construction.
The root adapter is allocated per execution, and related adapters are created when needed. Include those sources
and `modules/orm/read/runtime/graph.phs` in the application manifest.
Each graph companion supplies capture values, a fresh root adapter and a compiled
descriptor. The descriptor contains the root occurrence, SQL fragments, bind
positions, scalar slots, owner columns and attachment instructions. Its exact
contents key the plan cache. On first use the runtime decodes the descriptor
into readonly steps and actions. Equivalent sites reuse that plan even when
their capture variables have different names. The model adapter implements
relationship assignment once per schema. A selected collection adds a SQL step
and attachment data to the descriptor. Each call still performs a lookup using
the full descriptor string.

Invoice keeps the grouped native layout. Editing one host file reruns provider work for its sites.
[Companion measurements](../../docs/simple-cpp-compiler-requests.md#query-companion-compilation-and-remaining-invalidation-cost). A common executor drives
the steps, reuses prepared handles on the active connection and batches up
to 500 owner identities per child query. Each collection step identifies the
earlier step that loaded its owners. When a room appears in a selected property,
for example, its ID feeds the rate-index step. A shared room contributes its ID
once to that occurrence. Leaf steps retain no list of output IDs. Each execution shares a single identity map per
model across all occurrences and batches, so selecting additional fields
through a second route enriches the same object. Each graph step opens a direct or prepared typed cursor and hydrates rows through EOF before executing the next batch. A fetch or hydration error releases the cursor on stack unwind before the executor rolls back an owned snapshot. SQL projections remain buffered so callers can retain or interleave them. The model's `orm_relation_state("Items")` reports
`filtered`, `complete` or `unloaded` independently of the collection size.

This path supports sibling relationships, scalar wildcards and local or
single-edge qualification. A selected collection can join singular references
in its batch. Root ORDER BY and LIMIT/OFFSET apply before batching, so a
child filter cannot shorten the root page. For multi-step reads
it opens a read-only repeatable-read snapshot on an idle autocommit connection.
It checks transaction ownership, then sends the isolation setting and snapshot
start in one MariaDB anonymous block. On success it waits for COMMIT before
returning the connection to the caller. A caller-managed transaction keeps
its existing isolation and lifetime.

Use `Items.{Id ORDER BY UnitPrice DESC LIMIT 2 PER OWNER}` to return up to
two matching items for each selected parent. Owned and junction collections
accept a literal count or an integer capture. MariaDB filters the child rows,
then ranks the selected rows within each owner using the requested order and
the child identity as a tie-breaker. The typed cursor receives the usual
columns. A limited collection has state `filtered`, including when it is empty.
Root predicates can cross several mapped edges. A singular target with selected relationships gets a batched step so its ID can drive the next traversal. Repeated unfiltered paths such as `Items.Description,Items.Quantity` share one step. Plain child LIMIT, child offsets and graph grouping remain open.
The [Hotel read parity test](../../samples/hotel/tests/read/README.md) compares
a paged graph against the archived QQuery implementation.

The regression changes the physical invoice table, reference column and
junction table before compiling. It checks optional and shared customers,
three memberships, independent qualification and collection filtering,
empty roots and 503 owners spanning two batches. To compare it with a
handwritten SQL and hydration control on the same transport, run:

```sh
python3 -B samples/invoice/tests/query/provider/check.py "$SCPP_ROOT" "$PROVIDER" --graph-bench
```

One local MariaDB socket run of 11 alternating pairs of 250 reads measured
1,702.53 µs/read for the handwritten control and 1,670.38 µs/read for the
compiled query (separate medians). The median within-pair overhead share was
1.19%. Both paths reused their immutable plan and hydrated the same two invoices and shared identical SQL,
prepared handles, batching, snapshot handling and result transport. This small
fixture measures incremental plan setup and hydration above that common cost.
