# Omi QQuery versus compiled OpenM3 reads

Local MariaDB 10.11.14, Unix domain socket, PHP 8.5.7, native Clang `-O1`,
Simple C++ `f9140e212`. The table gives medians across seven alternating
pairs of 500 warm reads per engine per fixture.

| Graph | Reader | End-to-end µs/read | Client process CPU µs/read | Client peak RSS MiB |
|---|---|---:|---:|---:|
| Hotel | Omi | 1,283 | 780 | 38.5 |
| Hotel | OpenM3 | 726 | 260 | 7.8 |
| Invoice | Omi | 2,107 | 1,140 | 39.6 |
| Invoice | OpenM3 | 1,098 | 340 | 7.8 |

OpenM3 reduced full-read latency by 43.4% on the Hotel fixture and 47.9% on
the invoice fixture (ratios of medians). Peak RSS includes each language
runtime and its database client. CPU includes process startup and ten warmups
amortized over the measured batch. Each engine has a dedicated connection,
begins a read-only repeatable-read snapshot and commits every graph. The wall
clock surrounds the batch using two server timestamps. It includes client code,
the driver, socket and MariaDB. Client CPU and wall time cannot be subtracted
to recover server execution time.

An untimed general-log trace found five server commands per warm graph for
both engines on both fixtures. Omi issued snapshot setup, three text SELECTs
(application root, parents, children) and commit. OpenM3 issued a transaction
state SELECT, snapshot setup, two prepared SELECT executions (parents and
children), and commit. Warm prepare count was zero. Omi builds SQL and
population actions on each read. OpenM3 reuses its compiled graph plan and
connection-local statements. The fixture measures their combined effect.

Before timing, the runner checks both full outputs against the same expected
rows, including shared Facility identity and empty filtered collections.
Measured iterations consume the root count and use fresh graphs. The Omi
runtime uses fixture model accessors and a preloaded SQL metadata cache.
These are small, warm page reads over local fixture data.

```sh
python3 -B samples/invoice/bench/qquery/compare.py \
    "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER" --reads 500 --trials 7
```

[Hotel selector and fixture](../../../hotel/tests/read/README.md) ·
[Invoice QQuery example](../../tests/query/omi/README.md)

## Larger invoice page

With Simple C++ `9bb9e9042`, the invoice fixture used
`ORDER BY Id LIMIT 100` and the same independent `UnitPrice>10` item filter.
The database held 120 invoices with 24 items each. The first 99 invoices
returned 18 items each and invoice 100 had an empty collection. Both readers
matched the expected ordered IDs, invoice numbers, item descriptions and
memberships for all 1,782 returned items before timing.

Seven alternating trials of 25 reads per engine, with ten warmups per process,
gave median uninstrumented latencies of **4.99 ms for OpenM3** and **12.27 ms
for Omi**. Each warm page took five server commands on the private Unix socket.

| Phase per page | OpenM3 ms | OpenM3 share | Omi ms | Omi share |
|---|---:|---:|---:|---:|
| MariaDB client calls including buffered row fetch | 3.682 | 75.0% | 3.113 | 24.6% |
| ORM hydration | 0.914 | 18.6% | 8.627 | 68.1% |
| Other client work | 0.313 | 6.4% | 0.929 | 7.3% |
| Profiled total | 4.909 | 100% | 12.669 | 100% |

Each percentage uses the median-latency **instrumented** trial for that engine.
The DB timer surrounds snapshot commands, query or prepared execution, buffering
and fetch calls. It includes driver conversion and socket waits. Hydration times
OpenM3's generated row consumer and Omi's population loop with fetch time
removed. The remainder includes plan or SQL setup, owner-key bookkeeping outside
the consumer, destruction and profiling overhead. The benchmark instruments
temporary copies of the generated native code and legacy PHP.

```sh
python3 -B samples/invoice/bench/qquery/page.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

### MariaDB client calls on the 100-invoice page

Seven alternating trials of 50 warm pages reproduced a 0.543 ms client-call
gap. The table uses the median **whole-page** profiled trial for each engine.
Percentages use that engine's total timed MariaDB client calls as the denominator.

| Call per page | OpenM3 µs | Share | Omi µs | Share | OpenM3 minus Omi µs |
|---|---:|---:|---:|---:|---:|
| Check transaction state, including its single-row fetch | 217 | 5.9% | 0 | 0% | +217 |
| Set isolation and start snapshot | 160 | 4.4% | 185 | 5.9% | −25 |
| Prepare on a warm connection | 0 | 0% | 0 | 0% | 0 |
| Execute data statements, including OpenM3 parameter binding | 1,676 | 45.7% | 1,243 | 39.8% | +433 |
| Buffer results | 911 | 24.8% | 880 | 28.2% | +30 |
| Fetch data rows from buffered results | 498 | 13.6% | 583 | 18.7% | −85 |
| Commit snapshot | 205 | 5.6% | 231 | 7.4% | −26 |
| **Timed client calls** | **3,667** | **100%** | **3,123** | **100%** | **+543** |

Deltas use unrounded timings. The profiled Omi copy splits the three buffered
data SELECTs into `real_query()` and `store_result()` before `fetch_assoc()`.
The control uses the archived `query()`. OpenM3 binds and executes two cached
statements, buffers and converts their cells in `stmt_get_result()`, and builds
a dynamic row in `fetch_row()`. Both forms passed the full page comparison.
The execute measurements include waiting for the server. They do not isolate
bind conversion, server execution or the cost of the different SQL shapes.

### OpenM3 row hydration on the same page

On the pinned build, nine rotating trials of 50 warm pages gave 0.914 ms/page
with the outer hydration timer alone and 0.895 ms with sampled stage timers.
The earlier 0.943 ms is a separate run. The whole-page medians were 4.461 ms
without probes, 4.579 ms with the coarse profile, and 4.581 ms with sampling.

| Hydration stage | Estimated µs/page | Share of sampled hydration |
|---|---:|---:|
| Read object ID, probe identity map, insert and retrieve object | 333 | 37.2% |
| Look up the parent invoice for each item | 85 | 9.5% |
| Assign ID and selected scalar, including layout dispatch, null checks and conversion | 176 | 19.7% |
| Construct invoice and item objects | 27 | 3.0% |
| Append loaded items to their parent's vector | 25 | 2.8% |
| Remaining row-consumer work and measurement residual | 249 | 27.8% |

Each page constructs 100 invoices and 1,782 items. Each identity first appears
once in this selector. Parent lookups are hits. The residual includes root
appends, relation-state marking, action dispatch, ownership and temporaries.
The probes leave these costs grouped. Graph destruction after the row consumer
returns is outside this timing boundary.

The runner stages probes in generated code, samples every 31st row separately
for roots and children, checks event counts, subtracts the mean empty probe
cost for each step, and scales both strata to a full page. Figures are medians
of stage estimates across trials. The residual reconciles them to the sampled
hydration median. All three builds must return the expected full graph.

```sh
python3 -B samples/invoice/bench/qquery/hydration.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

### Identity-map change and an unbuffered transport experiment

The hydration breakdown above predates the identity-map change. Generated
adapters now call `hash_get_or_null` once. A miss constructs the object, sets
its ID, stores it, and continues with the local handle. A hit hydrates newly
selected fields on the existing object. A miss still probes during insertion.

In 11 interleaved trials of 75 warm pages per build, median hydration went from
0.950 to 0.871 ms (8.3%). Median uninstrumented full-page latency went from
4.853 to 4.809 ms (0.9%). The new build won five of 11 paired full-page trials,
so the total latency gain is inconclusive. The Hotel shared-Facility regression
and invoice Customer/Recipients shared-object and field-merge checks passed.

A second experiment held the new identity map, prepared statements, binds, SQL
and transaction boundaries constant. It compared two builds with the same
fetch-until-EOF graph loop. The buffered connector took 4.581 ms/page and a
private streaming connector took 4.040 ms/page, 11.8% less time. The ordinary
buffered row-count loop took 4.566 ms in that run. Each variant returned the
expected full page and all 11 paired trials favored streaming. The prototype
skips both `mysql_stmt_store_result` and the connector's complete row cache,
and builds the current dynamic row as it fetches. The benchmark drains each
statement before starting the next one. This measures the combined effect of
those changes. The publication used for that prototype benchmark was buffered.

### Remaining hydration work after the identity-map change

On the same buffered 100-invoice page, the original core-stage probes left
253 µs/page unassigned after the optimization. A second run measured the gaps
between the generated calls. The coarse hydration control took 899 µs/page.
The model loader, child-to-parent lookup and item append accounted for about
649 µs, leaving 251 µs on that control scale.

| Remaining interval | Estimated µs/page | Share of 251 µs |
|---|---:|---:|
| Return from the row consumer after the action loop, including local and parameter cleanup | 64.9 | 25.9% |
| Enter the consumer, call the owner helper and receive its result, excluding lookup and load | 56.1 | 22.4% |
| Obtain the item adapter and prepare the loader call | 27.1 | 10.8% |
| Mark Items filtered on the 100 invoice objects | 24.8 | 9.9% |
| Iterate and dispatch relationship actions, including loop completion | 17.5 | 7.0% |
| Return the model from its loader and pass it to the append site | 14.8 | 5.9% |
| Append invoices to the root vector | 0.4 | 0.2% |
| Unresolved difference against the coarse control | 45.2 | 18.0% |

These are exclusive time intervals in the generated reader. The return
interval includes releasing handles and row parameters, but does not measure
individual destructors. Graph destruction after hydration is outside the timer.
The comparison uses medians from nine rotating trials of 50 warm pages for
each build. Empty marker costs are subtracted before scaling the sampled root
and child rows independently. The detailed build's outer hydration timer read
952 µs versus 899 µs for the coarse control. Sampling, clock overhead and
run variation limit precision. The unexplained difference is left unassigned.
Each build returned the expected ordered graph with 1,782 items.

```sh
python3 -B samples/invoice/bench/qquery/hydration_remaining.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

### Published prepared-result cursor

At Simple C++ `5524a021e`, 11 alternating pairs of 75 warm reads on one local
MariaDB Unix socket gave median page latency of **5.007 ms buffered** and
**4.578 ms streamed** (8.6% lower). Streaming won all 11 pairs. Both executables
used the same compiler, native flags, current identity map, provider, schema and
fixture. The buffered build used the graph executor from OpenM3 `0d3cbcf`.
The runner checked all 100 invoices and 1,782 items against the expected graph.
Both traces recorded one status check, one snapshot start, two prepared data
executions and one commit per warm graph. No prepares occurred in the warm trace.
The earlier 11.8% figure was measured with the private prototype.

The `page.py` profiler now counts opening a cursor (OpenM3) or buffering a result
(Omi) under `result_setup`. Fetch includes cursor advancement and row conversion.

### Typed cursor output slots

On the 100-invoice page with 1,782 selected items, uninstrumented median
latency fell from **3.967 ms to 2.735 ms** (31.1%). Typed slots won all nine
alternating pairs of 60 warm reads. Both readers used Simple C++ `36474bbf3`,
Clang `-O1`, the same MariaDB Unix socket and the same expected ordered graph.
The packed-row control used OpenM3 `b99ed54`. Each warm read executed the two
prepared data statements, one status check, one snapshot start and one commit.

| Instrumented phase per page | Packed cursor | Typed slots |
|---|---:|---:|
| Driver calls excluding fetch | 1.910 ms (47.3%) | 1.955 ms (66.6%) |
| Fetch / advance | 1.143 ms (28.3%) | 0.191 ms (6.5%) |
| Model hydration | 0.778 ms (19.2%) | 0.584 ms (19.9%) |
| Other work outside driver calls | 0.211 ms (5.2%) | 0.206 ms (7.0%) |
| Total | 4.042 ms | 2.936 ms |

Phases come from the median-total trial of each instrumented reader.
The driver boundary includes Connector/C and runtime conversion. Typed
getters inside the model consumer count toward hydration. Other work includes
execution setup, teardown and instrumentation outside the measured calls.
Outside-driver time fell from 0.988 ms to 0.790 ms. Its share rose from
24.5% to 26.9% because the fetch path shrank more.

A separate run of `hydration.py` measured 585 µs of coarse hydration per
page. With sampled probes enabled, identity lookup and insertion took an
estimated 248 µs/page, field assignment 80 µs, parent lookup 50 µs, object
construction 30 µs and item append 23 µs. These are sampled intervals.
The probes raised the hydration median to 623 µs.

### Input binds on a warm typed cursor

At Simple C++ `36474bbf3`, we compared the input paths on the invoice model
using local MariaDB over a Unix socket and Clang `-O1`. Every timed read
checked the returned ID and Number. One-ID trials alternated IDs 7 and 11.
Warm statement counters showed one execution per read and zero prepares.

| Compiled selector | Packed `db_execute` µs/read | Candidate µs/read | Median paired latency reduction | Candidate wins |
|---|---:|---:|---:|---:|
| `Invoices.{Number LIMIT 1}` | 152.70 | 144.75, direct execute | 5.74% | 22/31 |
| `Invoices.{Number WHERE Id=$id}` | 138.43 | 139.76, one-row integer batch | −0.98% | 15/31 |

The compiled comparison alternated baseline and candidate program order over
31 pairs of 1,000 reads, with 32 warmups per invocation. Both builds used the
same runtime, connection-local statement cache, typed cursor and model decoder.
Timings include session lookup, execute, fetch, hydration and the result check.
The table reports each arm's median and the median change within pairs.

The separate `query_inputs.py` benchmark holds the **same statement handle**
for both arms of each shape, with cache lookup outside the timer. In 40 pairs
of 1,500 reads the paired gains were 0.62% for direct execute (23 wins) and
0.67% for the typed batch (27 wins). The initial 15 pairs of 2,000 reads gave
0.59% and 2.26%. Small input-bind differences are sensitive to run variation.

OpenM3 uses direct execute for flat model reads and graph steps with no
placeholders. One-ID reads retain packed inputs. The page's child SELECT
still packs its owner IDs, and this experiment does not measure a page speedup.

```sh
python3 -B samples/invoice/bench/query_inputs.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER" --pairs 40 --reads 1500
```

### Identity lookup versus insertion

On the same page, nine rotating trials of 50 warm reads each gave an
uninstrumented median of 2.968 ms/page, 595 µs of coarse hydration, and
630 µs of hydration with the sampling probes enabled. With the lookup and
insertion counters separated in `hydration.py`, their estimated medians
were 73 and 184 µs/page respectively. Lookup includes extracting the ID
from the cursor. Insertion includes the generated hash's second key probe,
capacity growth when necessary and storing the model handle. This fixture
has 1,882 distinct row identities. It exercises misses in the model loader
and hits in the separate child-to-parent lookup.

Field assignments took 80 µs, parent lookup 50 µs, model construction 31 µs
and item attachment 26 µs. The attachment timer includes vector growth.
These are sampled intervals with empty-timer cost subtracted, and do not
measure allocation counts or attribute individual hash resizes.

### Explicit field borrowing and identity-hash capacity

Three native readers compiled with Simple C++ `46a03cdcd` read the same 100
invoices and 1,782 items over a local MariaDB socket. The control used the
current generated model adapters. The borrow variant stored the slot vector
directly on each step/action and passed its field to the model loader as
`const vector<int> &$layout`. The capacity experiment used the control source
and modified only the two generated C++ identity hashes. On first insertion
it reserved 100 and 1,782 entries and initialized indexes with 256 and 4,096
buckets respectively, including the correct bucket width. The fixture supplied
the exact cardinalities. All three returned the complete expected ordered graph.

| Median per page | Control | Borrow layout slots | Pre-size identity hashes |
|---|---:|---:|---:|
| Uninstrumented read (ms) | 3.109 | 3.256 | 3.031 |
| Coarse hydration (µs) | 604 | 610 | 501 |
| Median paired end-to-end reduction vs control | — | −2.38% | 3.41% |
| Faster than control, uninstrumented trials | — | 7/18 | 11/18 |

Each comparison used 65 warm pages per program invocation and repeated all six
execution orders three times. The profile below used a separate nine rotating
trials of 50 pages, sampling every 31st row by step and subtracting the empty
timer cost. Values are per-phase median estimates in µs/page.

| Sampled operation | Control | Borrow layout slots | Pre-size identity hashes |
|---|---:|---:|---:|
| Insert identity | 182 | 180 | 72 |
| Assign fields | 78 | 77 | 85 |
| Extract ID and look up identity | 73 | 73 | 44 |
| Find parent | 50 | 51 | 50 |
| Construct model | 31 | 31 | 27 |
| Append item | 25 | 25 | 27 |
| Total hydration with probes | 641 | 625 | 533 |

The compiler trace reported a shared layout handle retain in the control and a
borrow of the vector with its enclosing owner retained in the variant. The
control already iterated the slot vector by reference. Keep the current adapter.
The capacity prototype establishes what accurate sizing can buy; child counts
after filtering are generally unknown. A production trial needs a bounded
estimate, a memory measurement, and sparse and dense pages.

### Published hash reservation

At Simple C++ `7fc9accb5`, the generated adapter can call
`$this->objects->reserve($expectedEntries)` directly. We compared the current
reader with a temporary build that reserved 100 invoice identities and 1,782
item identities in their adapter constructors. Both returned the entire
expected ordered graph over a local MariaDB socket. Across 18 alternating
pairs of 65 warm reads, the median page times were 3.650 ms with ordinary
growth and 3.351 ms with reservation. The median within-pair reduction was
2.47%, with reservation faster in 13 pairs. The exact counts came from the
fixture. The control in this comparison grew its identity maps on demand.

With a fixed initial reservation of 16 entries per graph adapter, the same
page took 3.735 ms versus 3.682 ms with ordinary growth. Across 18 alternating
pairs of 65 warm reads, reserve-16 won 8 pairs and was 0.86% slower by median
paired latency. Both builds returned the expected ordered graph. On this pin
a fresh hash reserves 16 entry slots and 32 buckets for this hint. A hint of
15 reserves 15 slots and 30 buckets. The fixed hint skips early growth but
showed no end-to-end speedup on this page.

### Building the identity index at EOF

`deferred_index.py` specializes temporary adapters for the page fixture.
Each root and selected item occurs once by primary key, and the query has a
single child batch. Children attach as their rows arrive in every variant.
The deferred parent variants reuse the executor's owner-ID vector and the
adapter's root-object vector. At root EOF they reserve exactly the number
of returned IDs and populate the index. The two-list child variant also
stages each item's ID and shared handle, builds the child hash at child EOF
and releases the staging vectors. The position variant stores child-parent
lookup destinations as positions into the ordered root vector.

| Variant | Median ms/page | Paired reduction vs eager | Wins / 20 | Median peak RSS, KiB |
|---|---:|---:|---:|---:|
| Current eager identity maps, reserve 16 | 2.851 | — | — | 8,576 |
| Deferred parent map, eager items | 2.848 | 1.11% | 11 | 8,448 |
| Deferred parent map, two item lists then hash | 2.787 | 2.14% | 11 | 8,448 |
| Deferred parent map, omit the item map | 2.763 | 5.23% | 15 | 8,320 |
| Parent ID to root-vector position, eager items | 2.876 | −0.43% | 8 | 8,448 |

Simple C++ `7fc9accb5`, MariaDB Unix socket, 20 rotating trials per variant,
65 timed warm pages per invocation. Each executable returned the expected
ordered graph of 100 invoices and 1,782 items including the empty collection.
Peak RSS covers the whole client process, including allocator and startup
variation. It cannot resolve the size of one staging vector.

For general lowering, the planner would need to prove each leaf ID is unique
and no other occurrence or later step can revisit that model identity. A
shared Customer reached through different relationships requires canonical
objects. Deferred bulk indexing is a separate possibility when later lookups
really are needed. The current hash stores key/value entries together.
A future immutable index over parallel vectors could build only buckets of
positions and keep both vectors alive and stable for the index lifetime.

```sh
python3 -B samples/invoice/bench/qquery/deferred_index.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

### Detached position indexes for parent attachment

The [parent lookup benchmark](parent_positions.py) reads 100 invoices and
1,782 items through two cached SQL statements on the same connection. It checks
the entire ordered graph, including the empty item list on the 100th
invoice in both datasets. The sparse fixture spaces parent IDs by 4,096
while preserving each item's ID, payload, filter and membership.

The stock control uses the production graph executor. The three matched builds
use the same two-step loop, owner binds and item identity map. The map control
uses the generated invoice adapter's eager ID-to-object map. The hash and
direct builds collect the unique parent IDs locally alongside the ordered
invoice objects, then attach by position without constructing the parent map.
This experiment uses the reader's existing 64-bit cursor IDs. The direct table
has a 2 MiB budget and needs 400 bytes on the dense page and 1,622,020 bytes
on the sparse page. Both variants keep `find(id) ?? -1` together. The benchmark
checks that the compiler emitted exactly one native `find_position` call site.

Timing uses 10 warmups and 45 timed pages per process, with each variant in
each run position six times over 24 trials. Separate instrumented builds time
the row loop bodies after cursor advance and include position-index construction.
Total read measurements use ordinary builds without these timers.

```sh
python3 -B samples/invoice/bench/qquery/parent_positions.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

Measured locally on Simple C++ `4a07064f0` and MariaDB 10.11.14 over a Unix
socket. Times are median milliseconds per page. Wins compare uninstrumented
total time against the matched map loop in the same trial.

| ID stride | Parent lookup | Hydration ms | Total ms | Wins / 24 |
|---:|---|---:|---:|---:|
| 1 | stock | 0.594 | 4.208 | 10 |
| 1 | map | 0.600 | 3.584 | — |
| 1 | hash | 0.608 | 3.605 | 14 |
| 1 | direct | 0.596 | 3.570 | 13 |
| 4,096 | stock | 0.627 | 2.786 | 12 |
| 4,096 | map | 0.605 | 2.781 | — |
| 4,096 | hash | 0.653 | 2.813 | 9 |
| 4,096 | direct | 0.812 | 3.033 | 1 |

Keep the production map for this shape. Dense totals varied substantially
across runs and neither position strategy won consistently. With sparse IDs
direct addressing initializes 405,505 slots for 100 parents and won one total
trial. Hash positions avoid the range-sized allocation but showed no repeatable
end-to-end benefit here.

## Direct typed cursor on the 100-invoice page

The comparison uses the `page.py` seed and selector with 100 invoices, 1,782 selected items and one empty Items collection. For the direct variant, add `AND Id NOT IN ($excluded)` to the Items predicate and `WHERE Id NOT IN ($excluded)` before root ordering, with `$excluded = [99999999]`. This forces both SELECTs through the text protocol and preserves the exact result and ordering.

| Transport for root and items | Buffered-direct implementation, ms/page | Shared typed decoder, ms/page | Change in total | New faster / 16 pairs |
|---|---:|---:|---:|---:|
| Direct SQL | 4.717 | 3.139 | −33.5% | 16 |
| Prepared control | 2.953 | 2.986 | +1.1% | 7 |

Uninstrumented end-to-end medians from 16 alternating pairs, 10 warmups and 50 measured reads per process. Both applications were compiled with Simple C++ `433ea63a5`; the baseline used OpenM3 `0302e56`. Both ran on the same MariaDB 10.11.14 Unix socket. The benchmark checked ordered IDs and field values before timing and counted 5,000 returned invoices per timed run. The server log showed one transaction-state SELECT, snapshot start and commit in each variant, plus two direct SELECTs or two prepared executions respectively. The original prepared page showed no consistent latency improvement.

## Prepared child owner-ID slices

On the same 100-invoice page, compare the pre-slice reader at Simple C++ `433ea63a5` with the reader using `6f41cceb5`. The latter borrows the 100 owner IDs for the prepared child SELECT. Both implementations use typed output cursors. The same fixture, Unix socket, transaction scope and timing procedure as the direct cursor comparison above were used in a fresh paired run.

| Root and child transport | Previous binder, ms/page | Owner-slice build, ms/page | Change in median total | Slice build faster / 16 pairs |
|---|---:|---:|---:|---:|
| Prepared | 2.988 | 2.920 | −2.3% | 11 |
| Direct control | 3.077 | 3.052 | −0.8% | 10 |

Each prepared read still executed two SELECT statements and returned 100 invoices and 1,782 items. This page fits in a single owner batch. The separate 501-owner regression covers statement caching across a 500-ID batch and a one-ID tail. These timings include the compiler revision change and normal run-to-run variation.
