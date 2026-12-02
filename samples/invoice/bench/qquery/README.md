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
