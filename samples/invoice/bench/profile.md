# Invoice write profile, 2026-12-01

Local WSL2, Ryzen 5 PRO 4650G, MariaDB 10.11.14, one Unix-socket connection,
Simple C++ v0.2 at `2f4c1b4fd`, Clang `-O1`, OpenM3 `34a07c0`. Each trial
created a fresh schema and inserted 20,000 invoices, each with three items,
one recipient link and one note. InnoDB flushed the log at every commit.
The runner rotated transport order and verified table counts, relationships,
quantity totals, null prices and the quote/backslash prefix in stored text.

| Invoices per commit | Item description | Prepare each time | Reuse by SQL on one connection | Plain multi-row INSERT |
|---:|---:|---:|---:|---:|
| 100 | 24 bytes | 53,172 | 70,323 | 65,732 |
| 100 | 220 bytes | 45,630 | 66,504 | 54,571 |
| 500 | 24 bytes | 79,510 | 95,451 | 93,825 |
| 500 | 220 bytes | 76,052 | 92,734 | 77,066 |

Figures are median committed rows/second over three trials per cell. The
100-invoice baseline with 220-byte descriptions ranged from 43,126 to 58,666
rows/s. Wall time includes process startup, building graphs, sequence allocation,
locks, statement execution and commit. At 500 invoices/commit, the writer still
caps each INSERT at 500 rows. It issues three item INSERTs per transaction.

At 100 invoices/commit the current writer prepared 800 statements per trial.
Reusing the four distinct SQL shapes reduced that to four prepares. With short
items, the current writer spent 42% of wall time in the INSERT execute call,
20% in commit, 16% in prepare, and 4% in parameter binding and result handling.
With long items the figures were 50%, 11%, 17% and 3%. These are client-side
elapsed times including server work and socket waits. They do not measure
server CPU or storage-device utilization separately.

The isolated production INSERT template builder generated 785 MB/s at the
100-invoice shape and 1,288 MB/s at the 500-invoice shape (decimal MB). The
100-invoice microbenchmark constructed and discarded four templates per iteration
for 100,000 iterations. The benchmark literal renderer, including values and
quote doubling, produced 109 and 134 MB/s for short and long descriptions.
The complete offline preview emitted about 2.2 MB/s of SQL text counting only
the SQL bytes against the whole run. Reading/parsing the JSON consumed about
25% and item validation/collection/grouping about 29–30% of that run.

## Reproduce

Use the compiled invoice CLI, a prepared Simple C++ checkout, its Clang build
toolchain JSON, MariaDB server and client tools, and Connector/C development
headers. Run from the repository root.

```sh
python3 -B samples/invoice/bench/throughput.py "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_PROGRAM" --profile
python3 -B samples/invoice/bench/throughput.py "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_PROGRAM" --profile --batch 500 --batches 40
```

The runner instruments a temporary copy of the compiled units and wraps
Connector/C calls at link time. The prepared baseline takes the ORM's existing
execution path. The alternatives use the same ORM-generated INSERT template and
bindings. The plain renderer supports the benchmark's controlled INSERTs and
uses SQL quote doubling under NO_BACKSLASH_ESCAPES for all runs. The cache belongs
to the benchmark process's sole connection. Both transports are experiments.

## One-second transactions and ORM overhead

Run the throughput command above with `--one-second` in place of `--profile`.
The harness builds the input first, checks the committed rows afterwards, and
times a single production db_save with its normal prepared INSERTs or UPDATEs.
Transaction throughput uses elapsed time from begin through commit. ORM-only
elapsed time uses the whole save (including ID publication) less all runtime
mysqli calls, including result fetching and parameter binding inside mysqli.
It includes client-side allocation and small timing-probe costs. Each run uses
a fresh writer process and schema. Update fixtures are seeded before timing.

Each row below is the median-throughput trial among three transactions within
0.95–1.05 seconds. Graph inserts write an invoice, three items, one recipient link
and one note. Graph updates change Number and three existing item quantities.

| Workload | Actual rows | Transaction (s) | Rows/s | Save (ms) | mysqli (ms) | ORM (ms) | ORM µs/row | Three in-band rates (rows/s) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| insert-parent | 67,530 | 0.997 | 67,713 | 1009.0 | 813.1 | 195.9 | 2.90 | 55,092, 67,713, 73,836 |
| update-parent | 69,650 | 1.000 | 69,684 | 1000.0 | 969.2 | 30.8 | 0.44 | 68,587, 69,684, 70,828 |
| insert-graph | 29,940 | 0.957 | 31,298 | 960.5 | 904.2 | 56.3 | 1.88 | 20,878, 31,298, 38,364 |
| update-graph | 72,320 | 1.001 | 72,241 | 1001.7 | 925.7 | 75.9 | 1.05 | 71,776, 72,241, 73,338 |

### Storage and insert-stage replay

`--replay-one-second` repeats the four reference counts above three times, keeping
the row count fixed as elapsed time varies. The runner analyzes the five application
tables before and after each save. Update baselines include all seeded rows.
Across three runs the data and secondary-index allocation deltas (decimal MB) were:

| Workload | Data | Secondary indexes | Combined |
|---|---:|---:|---:|
| Insert 67,530 invoices | 4.719 | 2.621 | 7.340 |
| Update 69,650 invoice numbers | 0 | 1.049 | 1.049 |
| Insert 4,990 graphs | 2.294 | 0.426 | 2.720 |
| Update 18,080 graphs | 0 | 1.130 | 1.130 |

In parent-only inserts the graph insert loop plus the scalar binder took 49–59%
of ORM-only elapsed time; adapting the generated invoice into a write object took
11–14%. The aggregate loop time includes argument preparation: the generated
caller copies the resolved-property hash by value before invoking the binder, and
its generated copy constructor allocates and copies the hash storage. The binder
then looks up each field by name. These measurements do not individually time
the hash copy. Stages exclude mysqli and nested stages are charged only once.

### dev002, reflection-backed scalar handles

The writer and a private MariaDB 11.8.9 instance ran together on dev002 over a
Unix socket with InnoDB commit flushing enabled. Both compiler builds used the
same Clang toolchain and the same timing hooks. The revised writer stores typed
scalar property handles on the cached write model for each resolved path.

Fixed-size replays used the original four workloads. Each figure comes from the
median-throughput transaction of three for that build. Storage figures are
decimal MB of InnoDB allocation on the optimized replay.

| Workload | Rows | ORM ms before | ORM ms after | Data MB | Secondary index MB |
|---|---:|---:|---:|---:|---:|
| Insert parents | 67,530 | 121.2 | 89.1 | 4.719 | 2.621 |
| Update parents | 69,650 | 27.3 | 25.9 | 0 | 1.049 |
| Insert graphs | 29,940 | 28.6 | 20.9 | 2.294 | 0.426 |
| Update graphs | 72,320 | 62.8 | 68.3 | 0 | 1.130 |

Separately calibrated transactions with the revised writer and normal prepared
statements produced the following median in-band rates over three trials.

| Workload | Transaction s | Rows/s | ORM ms | mysqli ms |
|---|---:|---:|---:|---:|
| Insert parents | 1.015 | 152,932 | 226.7 | 806.1 |
| Update parents | 1.005 | 110,962 | 48.2 | 957.3 |
| Insert graphs | 0.984 | 234,086 | 167.0 | 823.0 |
| Update graphs | 0.990 | 120,100 | 97.4 | 892.9 |

The separate INSERT transport experiment used the revised writer, nine trials
per cell, rotating the order within each group of three, with a fresh schema and
one commit per trial. Rates use elapsed db_save time including ID publication.
Use the throughput runner with `--single-save-transports --trials 9` to repeat.

| Workload | Prepare per batch | Reuse per connection | Plain SQL | Prepares before / reused |
|---|---:|---:|---:|---:|
| Insert 67,530 parents | 156,092 rows/s | 189,658 rows/s | 162,147 rows/s | 136 / 2 |
| Insert 4,990 graphs | 154,282 rows/s | 253,803 rows/s | 219,152 rows/s | 60 / 8 |

Parent-only results varied substantially. Observed rates ranged from 95k to
169k rows/s for prepare per batch and 139k to 218k for reuse. The reuse
experiment owns one connection and caches the full SQL text for its lifetime.

### Save-scoped prepared statements and Connector/C bulk execution on dev002

On MariaDB 11.8.9, each trial used the production graph writer on one socket
connection and one durable transaction. Each transport ran eight times per
workload with rotating order and freshly created tables. Rates below are
median rows per second over the full save, including publication of invoice IDs.

| Workload | Prepare per batch | Production save-scoped reuse | Plain INSERT | Connector/C array binding |
|---|---:|---:|---:|---:|
| 67,530 invoices | 162,347 | 205,621 | 173,262 | 227,697 |
| 4,990 graphs (29,940 rows) | 201,808 | 265,988 | 232,095 | 295,444 |

The production cache prepared and closed two statements for 136 parent INSERT
executions and eight for 60 graph INSERT executions. Bulk prepared and closed one
and four respectively, using the same execution counts and the same save scope.
Client-to-server bytes for the parent save fell from 3.575 MB with reuse to
3.110 MB with bulk. Graph traffic fell from 1.223 MB to 1.050 MB. These totals
come from session Bytes_received and are distinct from InnoDB page growth.

The benchmark builds a single-row INSERT template per table, binds typed
column arrays (including null indicators and string lengths), and executes up
to 500 rows at once through Connector/C. The existing sequence allocation,
locks, and transaction flow still run. The harness verifies prepare, execute,
close and commit counts and the committed graph. A separate 501-graph trial
rejects the final recipient link and verifies rollback for both transports.
Reproduce with the throughput runner's `--single-save-transports --trials 8`.

A separate production-cache run calibrated each workload to one transaction
within 5% of one second. The median-throughput trial of three in-band
transactions gave the following results. ORM and mysqli columns cover the full
save, including identity publication after commit.

| Workload | Transaction s | Rows/s | ORM-only ms | mysqli ms |
|---|---:|---:|---:|---:|
| Insert parents | 1.003 | 190,872 | 246 | 778 |
| Update parents | 1.019 | 121,439 | 47 | 972 |
| Insert graphs | 1.034 | 233,507 | 197 | 846 |
| Update graphs | 1.007 | 116,858 | 104 | 903 |

### Occurrence-specific binding on main 3c3b28d

The comparison used the 3c3b28d StorageMapping writer with identical local
save-scoped SQL statement reuse in both builds. Only the generated scalar
binder and its resolved handles changed. Dev002 ran MariaDB 11.8.9 with durable
commits. Both builds used Simple C++ 802514ac0 and identical Clang -O1 flags.

Each save inserted 20,000 invoices with three items, one recipient and one
delivery note each (120,000 rows). Each trial used an empty private schema and
one explicit transaction. The harness checked owner IDs, per-invoice item counts
and quantities, recipient links and note text. All trials sent 4,726,844 bytes.

| Independent median per metric | Name lookup per row | Handles per occurrence |
|---|---:|---:|
| Full save, 10 alternating pairs | 466.63 ms | 426.99 ms |
| All mysqli calls within save | 345.77 ms | 340.54 ms |
| Save less mysqli, computed per trial | 112.37 ms | 85.64 ms |
| Scalar binding, four separately instrumented pairs | 67.58 ms | 38.25 ms |

The full-save timer encloses db_save through publication of generated IDs.
The mysqli timer includes prepare, bind/execute, reads, close and commit.
The separate binder probe encloses each generated bind_fields call expression,
including argument construction and destruction; it excludes SQL execution.
The candidate won all ten latency pairs. With one complete invoice and a fresh
writer process per save, the 32-pair median was 0.6875 ms vs 0.6868 ms.

Across the ten paired graph trials the median ORM share of save latency fell
from 24.39% to 20.28%. For 32 single-invoice first saves it fell from 21.29%
to 20.83%. Each percentage is the median of (save time minus mysqli time)
divided by save time within each trial.

### Where the current graph save spends its time (0e83bae)

Dev002 ran five alternating pairs of the same 20,000 authored invoices (120,000
rows, one durable commit, 4,726,844 bytes received per save). Each process and
private schema started fresh. The harness verified every invoice's item count
and quantity sum, recipient, delivery note and invoice number. The lightly
instrumented control had median save latency of 433.24 ms, median non-mysqli
time of 82.78 ms and median non-mysqli share of 18.76% (computed per trial).

The following is the median-latency **detailed** trial. Its 507.67 ms includes
401.64 ms inside mysqli and 106.03 ms outside. ORM stage timings exclude mysqli
and nested stages. The fine-grained probes also cost time, especially around
per-row calls. Use the control for latency and the detailed trial for attribution.

| Exclusive ORM work | ms |
|---|---:|
| Scalar binders (item 24.71, invoice 11.73, note 3.67) | 40.11 |
| Parent and item loops outside measured callees | 19.52 |
| Adapt authored invoices, recipient IDs and notes | 10.91 |
| Note and recipient loops outside measured callees | 8.54 |
| Copy authored item fields to scratch, including numeric conversion | 8.52 |
| Match and validate allocated IDs outside mysqli | 6.07 |
| Claim objects and publish/release pending IDs | 4.36 |
| Batch execution helpers, SQL templates, statement cache and link flush helper | 3.24 |
| Cached model access including first construction | 0.13 |
| Other save work and timing residual | 4.64 |

Of the 401.64 ms inside mysqli, 240 execute_values calls took 379.02 ms.
A link-time probe around mysql_stmt_execute accounted for 335.82 ms of that
total. The other 43.20 ms includes client parameter conversion, native binding,
allocation and result bookkeeping. Query calls totaled 12.02 ms (42 calls),
result-row reads 5.21 ms (20,001 calls), statement preparation 4.87 ms
(four calls), and commit 0.46 ms. Connector/C execute elapsed time includes
the server and socket round trip. Server CPU and disk time were not isolated.

### Direct binding of authored invoice items

On dev002 (MariaDB 11.8.9), compare 0e83bae with the generated direct item
binder, using Simple C++ 802514ac0 and Clang -O1 for both. The authored graph,
statement cache, batch sizes, socket and durable transaction settings were the
same. Each large save inserted 20,000 invoices, 60,000 items, 20,000 links and
20,000 notes. Every trial verified the committed graph and sent 4,726,844 bytes.

| Independent median per metric | Scratch item | Direct item binding |
|---|---:|---:|
| Full save, 32 alternating pairs | 413.90 ms | 406.47 ms |
| All mysqli calls | 335.86 ms | 337.06 ms |
| ORM time, subtracting mysqli per trial | 78.76 ms | 69.12 ms |
| ORM share, calculated per trial | 18.95% | 16.73% |
| Prepare and append 60,000 authored item rows, five separately timed pairs | 36.56 ms | 27.49 ms |
| Single-invoice first save, 32 pairs | 0.745 ms | 0.739 ms |

The item probe includes scalar conversion, validation, appending the owner ID
and scalar fields, and the old scratch copy when present. Row completion and
SQL execution are outside this probe. Across the two blocks of 16 large pairs,
the direct path had lower ORM time in 29 pairs and lower full-save latency in
22 pairs. Median paired latency improvement was 6.36 ms. Single-invoice paired
latency differed by about one microsecond at the median.

### Direct binding experiment for authored invoices and delivery notes

Compared main at 74b0c69 with a candidate that bound parent and note scalars
from the authored objects on insert. It retained the invoice adapter for ID
tracking and left explicit data inputs on their existing path. On dev002,
each large trial started a fresh MariaDB 11.8.9 instance and verified the
committed rows after one transaction. The builds used the same compiler,
batch sizes and timing probes. Execution order alternated within each workload.
The single-invoice workload measured the first save in a fresh process.

| Workload | Variant | Median save | Median ORM | Median mysqli | Median ORM share |
|---|---|---:|---:|---:|---:|
| Single invoice, 32 pairs | Main | 0.771 ms | 0.157 ms | 0.608 ms | 20.23% |
| | Candidate | 0.751 ms | 0.156 ms | 0.590 ms | 20.97% |
| 67,530 parents, 20 pairs | Main | 331.04 ms | 84.02 ms | 247.70 ms | 25.19% |
| | Candidate | 329.67 ms | 79.28 ms | 248.64 ms | 24.31% |
| 20,000 complete invoices, 20 pairs | Main | 404.80 ms | 68.52 ms | 335.47 ms | 16.82% |
| | Candidate | 411.17 ms | 68.00 ms | 343.70 ms | 16.48% |

ORM time is full save minus all timed mysqli calls in each trial. The columns
report independent medians. Within pairs, the candidate saved 3.31 ms of ORM
time and 4.12 ms of full-save latency for parents alone. On the complete
120,000-row graph, it saved 1.30 ms of ORM time but took 1.92 ms longer
end to end at the paired median. Only 8 of 20 complete saves finished sooner.
Wire bytes matched for both variants in every large trial (3,575,312 for
parents and 4,726,844 for the graph). Keep the existing writer because the
candidate did not demonstrate a complete-graph latency improvement.

## Invoice writer generated from authored models

Compared main at `bc48db6` with occurrence records and typed binders generated
directly from the invoice definitions. Both used Simple C++ `8c9b1a5ad` and
the same Clang -O1 configuration. Six alternating clean production builds per
variant used separate fresh output directories. Each build was followed by adding
one nullable Invoice scalar, regenerating and rebuilding in place.

| Build measure (median) | Reflection writer | Model-driven writer |
|---|---:|---:|
| Regenerate writer | 1.644 s | 0.308 s |
| Clean app build and link | 14.232 s | 15.114 s |
| Regenerate and clean build, timed together | 15.827 s | 15.479 s |
| Regenerate and rebuild after scalar edit | 10.248 s | 8.234 s |
| Unique generated translation units and headers | 2,222,365 B | 2,135,582 B |
| Translation units | 33 | 32 |
| Executable | 1,961,232 B | 1,942,248 B |

On local MariaDB each pair alternated variant order. Each variant used a new
process and connection and started with empty invoice tables and one customer.
The timer covered the complete save, including its transaction and commit. Each
invoice had three items, one recipient and a delivery note. Each trial had 31,
5 or 4 saves for batches of 1, 2,000 or 20,000 invoices respectively.
Steady latency is the median after the first save in each trial. The table
reports median candidate/baseline ratios within pairs and bootstrap 95%
intervals. A fixed additional block of 200 single-invoice pairs followed
the original 100 to check the steady-state margin.

| Invoices/save | Pairs | First save change (95% interval) | Steady save change (95% interval) |
|---|---:|---:|---:|
| 1 | 300 | −3.19% [−5.64%, −0.29%] | +0.92% [−1.04%, +2.11%] |
| 2,000 | 60 | −0.78% [−2.33%, +1.58%] | +0.63% [−1.82%, +1.72%] |
| 20,000 | 28 | −0.69% [−4.04%, +0.49%] | −2.61% [−3.80%, +0.54%] |

The single-invoice steady interval crosses the 2% regression threshold. The
database checks verified invoice counts, owners, quantities, recipient and note
after each trial. The performance experiment covers graph inserts.

## Existing invoice saves with owned items

Local MariaDB 10.11.14, Unix socket, InnoDB flush-at-commit 1, Simple C++ `8c9b1a5ad`,
Clang -O1. Each invoice started with five items, one recipient and one delivery note.
All scenarios supplied the first four item IDs. Quantity merge set their Quantity to 2.
Mixed merge changed Quantity on three items, Description on the second and UnitPrice
on the third. Replacement made the same four Quantity edits as quantity merge,
removed the fifth item and inserted one new item per invoice.

Each observation measured one committed graph save in a new process on an already-open
connection. Graph construction, seeding and verification were outside the timer.
The database instance stayed up across trials. Before each save, the harness reset the
item table to identical IDs, owners and values. It verified all resulting item IDs,
owners, counts and supplied or preserved fields after every save. Median of 15 trials
per cell, with rotating scenario order. An additional replay per cell enabled MariaDB's
slow query log to count locking SELECTs and their result rows by connection. Logging
was disabled in timed trials.

| Invoices | Operation | Save ms | BEGIN through COMMIT ms | mysqli ms | ORM ms | ORM % | Parent checks | Item owner checks | Membership reads | Locking rows returned |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | quantity | 2.42 | 2.21 | 2.21 | 0.16 | 6.6 | 2 | 1 | 0 | 6 |
| 1 | mixed | 3.32 | 3.14 | 3.13 | 0.20 | 6.2 | 2 | 1 | 0 | 6 |
| 1 | replace | 2.95 | 2.77 | 2.77 | 0.19 | 6.4 | 2 | 1 | 1 | 11 |
| 10 | quantity | 3.76 | 3.56 | 3.51 | 0.26 | 6.8 | 2 | 1 | 0 | 60 |
| 10 | mixed | 5.11 | 4.92 | 4.83 | 0.33 | 6.5 | 2 | 1 | 0 | 60 |
| 10 | replace | 5.45 | 5.24 | 5.11 | 0.33 | 6.6 | 2 | 1 | 1 | 110 |
| 250 | quantity | 22.61 | 22.13 | 19.44 | 3.17 | 14.0 | 2 | 2 | 0 | 1500 |
| 250 | mixed | 28.81 | 28.48 | 25.28 | 3.43 | 12.3 | 2 | 2 | 0 | 1500 |
| 250 | replace | 36.79 | 36.43 | 32.87 | 4.09 | 11.3 | 2 | 2 | 1 | 2750 |
| 2,000 | quantity | 131.34 | 130.95 | 106.93 | 24.40 | 18.3 | 8 | 16 | 0 | 12000 |
| 2,000 | mixed | 160.54 | 160.20 | 133.79 | 27.73 | 17.0 | 8 | 16 | 0 | 12000 |
| 2,000 | replace | 205.62 | 205.14 | 177.09 | 29.47 | 14.1 | 8 | 16 | 4 | 22000 |

ORM time is the full save less all timed mysqli calls in that trial, including transaction
setup, fetches, statement preparation, binding/execution, close and commit in the mysqli
component. Columns report independent medians. Locking rows count server result rows
even when the caller checks only `num_rows`. Per invoice, each merge returns two parent
rows and four item ownership rows. Replacement additionally returns five membership
rows. Transaction-status reads and the IDs from INSERT RETURNING are outside these
locking-read counts.

The authored merge locks the owners, then the explicit item-edit executor checks the same
parents again. On replacement, the writer also already has locked membership rows when
it rechecks retained item ownership. For the 2,000-invoice replacement, reusing validated
owners and memberships within the transaction could remove 20 locking SELECTs returning
10,000 rows. This estimate counts overlapping reads. It is not a measured latency saving.
Direct merge still needs item ownership validation. Test reuse first, then profile the
string-keyed patch collection on mixed-field merges with the same four sizes.

Reproduce with the query expression provider configured for the current toolchain:

```sh
python3 samples/invoice/bench/throughput.py "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_PROGRAM" --existing-saves --trials 15
```

### Reusing ownership validation within a graph save

Compared the preceding writer with a candidate which reuses the parent locks for
authored merges and verifies replacement item IDs against the locked membership
read. Explicit item-edit commands still acquire their own parent and item locks.
The only validation shared between phases is for this save on this transaction.

Both binaries used the preceding compiler, toolchain, five-item fixture and timing
probes on one temporary local MariaDB instance. Each cell has 30 paired trials,
alternating binary order and rotating the three operations. Item data was restored
before each transaction and verified after commit. A separate pair per cell captured
locking queries with the slow log enabled. Times are medians, baseline → candidate.
The percentage is the median of within-pair changes in full save latency.

| Invoices | Operation | Save ms | Paired change | ORM ms | mysqli ms | BEGIN through COMMIT ms |
|---:|---|---:|---:|---:|---:|---:|
| 1 | quantity | 2.380 → 2.174 | -3.9% | 0.171 → 0.166 | 2.196 → 2.016 | 2.157 → 1.963 |
| 1 | mixed | 3.012 → 2.802 | -3.5% | 0.186 → 0.191 | 2.799 → 2.618 | 2.820 → 2.595 |
| 1 | replace | 3.203 → 3.008 | -10.7% | 0.212 → 0.211 | 2.988 → 2.802 | 2.968 → 2.792 |
| 10 | quantity | 3.622 → 3.479 | -3.3% | 0.256 → 0.262 | 3.381 → 3.236 | 3.381 → 3.294 |
| 10 | mixed | 4.566 → 4.458 | -1.9% | 0.297 → 0.299 | 4.174 → 4.147 | 4.358 → 4.206 |
| 10 | replace | 4.665 → 4.165 | -11.2% | 0.320 → 0.315 | 4.362 → 3.831 | 4.411 → 3.957 |
| 250 | quantity | 20.566 → 19.708 | -2.5% | 2.925 → 2.952 | 17.536 → 16.796 | 20.204 → 19.390 |
| 250 | mixed | 25.838 → 25.271 | -2.9% | 3.290 → 3.192 | 22.496 → 22.033 | 25.570 → 25.024 |
| 250 | replace | 31.581 → 24.439 | -22.9% | 3.641 → 3.620 | 27.806 → 20.673 | 31.212 → 24.092 |
| 2,000 | quantity | 130.279 → 124.728 | -5.1% | 24.072 → 23.533 | 105.597 → 100.633 | 129.958 → 124.346 |
| 2,000 | mixed | 162.783 → 154.889 | -4.0% | 27.829 → 27.916 | 133.030 → 127.157 | 162.469 → 154.428 |
| 2,000 | replace | 205.438 → 165.985 | -17.5% | 29.067 → 28.716 | 177.243 → 137.599 | 204.796 → 165.381 |

For one invoice, merge locking reads fell from 3 to 2 (6 to 5 returned rows)
and replacement fell from 4 to 2 (11 to 6 rows). With 2,000 invoices,
merge went from 24 to 20 reads (12,000 to 10,000 rows). Replacement went
from 28 to 8 (22,000 to 12,000 rows), comprising four parent locks and four
membership reads. The retained items were validated by both owner and ID.
The 95% paired bootstrap intervals for mixed merges of 10 and 250 invoices
spanned zero (−5.3% to +5.3% and −6.9% to +1.8%). Replacement intervals
were below zero at all four sizes.

## Simple C++ Connector/C publication on the invoice writer

Tested Simple C++ `v0.2/develop-php` at `f8d641d09` with Clang 18.1.3,
-O1, Connector/C 3.3.17 and a local MariaDB 10.11.14 Unix socket. Both
variants used the same updated compiler and a durable commit per save.
The upstream live mysqli fixture covers connection-local transaction status,
NULL, exact DECIMAL text, binary values, rollback, single-row execution and
bulk INSERT RETURNING. It also checks that status inspection sends zero commands.

### Existing graphs

20 alternating pairs per size and operation with the preceding membership-reuse
writer. The candidate changed only existing item scalar updates. It grouped the
same rows by supplied column, bound text values (including NULL indicators),
IDs and owners into a mysqli_batch, and executed a one-row UPDATE template
with both identity and owner in its WHERE clause. Both paths prepared each
column flush and kept the same locks, batch limit, inserts and transaction.
Counts and committed values were checked. ORM time excludes all instrumented
mysqli calls, including the new batch construction methods. Negative paired
changes favor the typed batch. Timings are baseline → candidate.

| Invoices | Operation | Save ms | Paired change | ORM ms | mysqli ms | BEGIN through COMMIT ms |
|---:|---|---:|---:|---:|---:|---:|
| 1 | quantity | 2.167 → 2.217 | +1.4% | 0.146 → 0.160 | 2.024 → 2.064 | 1.985 → 2.008 |
| 1 | mixed | 3.277 → 3.240 | +9.3% | 0.166 → 0.195 | 3.088 → 3.045 | 3.063 → 3.038 |
| 1 | replace | 2.901 → 2.910 | -5.0% | 0.191 → 0.190 | 2.704 → 2.627 | 2.722 → 2.702 |
| 10 | quantity | 3.640 → 4.200 | +13.2% | 0.259 → 0.240 | 3.387 → 3.964 | 3.399 → 3.988 |
| 10 | mixed | 4.700 → 5.288 | +15.1% | 0.287 → 0.304 | 4.414 → 4.976 | 4.497 → 5.057 |
| 10 | replace | 4.311 → 5.040 | +13.9% | 0.313 → 0.326 | 3.981 → 4.646 | 4.093 → 4.842 |
| 250 | quantity | 20.066 → 28.352 | +40.5% | 2.895 → 2.495 | 17.062 → 25.917 | 19.761 → 28.132 |
| 250 | mixed | 26.831 → 36.247 | +42.3% | 3.251 → 2.881 | 23.478 → 33.476 | 26.560 → 35.965 |
| 250 | replace | 24.390 → 36.088 | +48.4% | 3.488 → 3.258 | 21.024 → 33.042 | 24.146 → 35.778 |
| 2,000 | quantity | 130.863 → 199.603 | +52.1% | 25.902 → 22.017 | 107.068 → 177.904 | 130.475 → 199.099 |
| 2,000 | mixed | 160.188 → 244.637 | +60.1% | 27.432 → 24.363 | 131.043 → 220.784 | 159.802 → 244.333 |
| 2,000 | replace | 168.867 → 264.073 | +56.1% | 27.690 → 27.806 | 141.228 → 238.338 | 168.299 → 263.456 |

### Invoice item inserts with generated IDs

24 alternating pairs per size. Each trial truncated InvoiceItems and opened a
fresh connection to the same database. The timer covered begin, binding, execute,
reading returned IDs and owners, statement close and commit. Each row bound an
integer owner (three items per owner), distinct description, decimal quantity
as text and NULL price. Both transports used batches of up to 500. The baseline
reused a multi-VALUES prepared statement and the candidate reused a single-tuple
statement with execute_batch. Every returned ID was matched to the stored input
row after commit. AUTO_INCREMENT can leave gaps between batches. These are isolated
item inserts and exclude invoice allocation, graph traversal and other relation writes.

| Items in transaction | Multi-VALUES ms | Connector/C batch ms | Paired change |
|---:|---:|---:|---:|
| 1 | 2.356 | 2.525 | +8.8% |
| 10 | 3.584 | 2.937 | -11.5% |
| 250 | 6.842 | 4.871 | -25.0% |
| 2,000 | 37.166 | 31.986 | -14.3% |

Keep set-based CASE updates for owned items. Multirow INSERT RETURNING merits
a full graph comparison using the generated typed item binder, including single-item
saves. The measurements do not establish a safe crossover threshold in production.
The transaction registry still obtains a session UUID to distinguish aliased handles
and independent transactions across servers. The local status snapshot reports
availability, autocommit and transaction activity. A stable connection identity would
also be needed to replace the current combined registry query directly.

## Current db_save split by mysqli operation

Local MariaDB 10.11.14, Connector/C 3.3.17, Simple C++ f8d641d09 and Clang -O1.
The shipped save paths were instrumented in a temporary build. Each save used one
durable transaction on an open Unix-socket connection, with a fresh process and
the input graph built before timing. Each size had one warm-up per scenario and
12 measured saves per scenario, rotating scenario order and checking stored data
after each commit. Inserts wrote three items, one delivery note and one recipient
link per invoice. Existing invoices started with five items; the three edit
scenarios used the same fixture as the preceding membership benchmarks.

The first table reports independent medians. ORM time is elapsed db_save time
less all generated mysqli API calls in that save. ORM % is calculated per trial.
The two operation tables use arithmetic means so the components add to the total.
Native bind and execute were measured inside execute_values at the Connector/C
calls. The remaining execute_values time includes packing and converting parameters
and result/status bookkeeping. All three are charged to mysqli. Result materialization
and row fetch are timed at their own API boundaries. Connector timings include client,
Unix socket and MariaDB elapsed time. The probes do not separate server CPU or disk I/O.
These first-save profiles include timer overhead and do not measure warm connections
reused across successive saves.

| Invoices | Operation | Save ms | ORM ms | mysqli ms | ORM share |
|---:|---|---:|---:|---:|---:|
| 1 | insert | 3.17 | 0.20 | 2.96 | 6.3% |
| 1 | quantity | 2.26 | 0.16 | 2.09 | 6.6% |
| 1 | mixed | 2.91 | 0.18 | 2.71 | 6.2% |
| 1 | replace | 2.79 | 0.18 | 2.60 | 6.5% |
| 10 | insert | 10.73 | 0.31 | 10.42 | 2.9% |
| 10 | quantity | 3.76 | 0.26 | 3.52 | 6.8% |
| 10 | mixed | 4.85 | 0.31 | 4.55 | 6.5% |
| 10 | replace | 4.35 | 0.32 | 4.02 | 7.4% |
| 250 | insert | 26.55 | 1.57 | 25.04 | 6.1% |
| 250 | quantity | 19.49 | 2.80 | 16.70 | 14.3% |
| 250 | mixed | 24.67 | 3.26 | 21.40 | 13.1% |
| 250 | replace | 24.33 | 3.50 | 20.76 | 14.3% |
| 2,000 | insert | 263.54 | 14.19 | 249.39 | 5.6% |
| 2,000 | quantity | 160.32 | 31.99 | 128.33 | 19.0% |
| 2,000 | mixed | 203.75 | 36.77 | 169.53 | 17.6% |
| 2,000 | replace | 222.80 | 37.60 | 185.20 | 16.6% |

Mean milliseconds per save, 1 invoice

| Operation | Insert | Quantity merge | Mixed merge | Replace |
|---|---:|---:|---:|---:|
| ORM | 0.211 | 0.165 | 0.185 | 0.198 |
| Transaction status query | 0.158 | 0.255 | 0.249 | 0.251 |
| BEGIN | 0.096 | 0.089 | 0.109 | 0.106 |
| Prepare | 0.743 | 0.168 | 0.338 | 0.292 |
| Native bind | 0.002 | 0.001 | 0.002 | 0.002 |
| Parameter conversion and execution bookkeeping | 0.022 | 0.011 | 0.014 | 0.017 |
| Native prepared execute | 0.765 | 0.210 | 0.501 | 0.377 |
| Ownership, membership or reference reads | 0.192 | 0.486 | 0.486 | 0.432 |
| ID allocation or direct DELETE | 0.168 | 0.000 | 0.000 | 0.181 |
| Result materialization and fetch | 0.017 | 0.003 | 0.004 | 0.017 |
| COMMIT | 1.256 | 1.103 | 1.060 | 1.085 |
| Close and diagnostics | 0.040 | 0.025 | 0.071 | 0.056 |
| Full save | 3.671 | 2.516 | 3.020 | 3.013 |

Mean milliseconds per save, 2,000 invoices

| Operation | Insert | Quantity merge | Mixed merge | Replace |
|---|---:|---:|---:|---:|
| ORM | 15.390 | 32.053 | 35.962 | 38.824 |
| Transaction status query | 0.492 | 0.499 | 0.491 | 0.563 |
| BEGIN | 0.155 | 0.136 | 0.147 | 0.166 |
| Prepare | 7.098 | 20.927 | 26.280 | 24.469 |
| Native bind | 0.545 | 0.063 | 0.082 | 0.177 |
| Parameter conversion and execution bookkeeping | 8.903 | 2.396 | 3.052 | 3.264 |
| Native prepared execute | 230.856 | 59.887 | 84.756 | 107.596 |
| Ownership, membership or reference reads | 1.726 | 44.173 | 42.109 | 31.390 |
| ID allocation or direct DELETE | 1.585 | 0.000 | 0.000 | 13.905 |
| Result materialization and fetch | 3.511 | 0.004 | 0.006 | 3.225 |
| COMMIT | 3.580 | 4.314 | 6.992 | 5.605 |
| Close and diagnostics | 0.304 | 0.916 | 1.057 | 1.005 |
| Full save | 274.144 | 165.368 | 200.933 | 230.188 |

At 2,000 invoices the insert used four prepares for 24 executions, one allocation
query and four customer reference checks. The Quantity-only merge used 16 prepares
and executes, the mixed merge used 20, and both issued 20 locking reads. Replacement
used 17 prepares, 20 executes, eight locking reads and four direct DELETEs. Each
scenario also issued one transaction-status query, one BEGIN and one COMMIT.

## Connector/C for authored InvoiceItems in full db_save

Measured the lock-reuse writer with its existing multi-VALUES item transport against
a candidate changing only new authored item inserts. For 2–500 items per flush,
the candidate binds the owner column and generated scalar columns into a
`mysqli_batch` and executes a one-tuple INSERT RETURNING on a save-scoped statement.
A one-item flush uses the ordinary bind/execute path, including a one-item tail
following a bulk execution. No automatic replay occurs on a failed execution.
Both variants used Simple C++ f8d641d09, Clang -O1, Connector/C 3.3.17 and a local
MariaDB 10.11.14 socket with a durable commit.

Each trial timed one full graph save on a freshly opened connection, including
sequence allocation, parent inserts, three items per invoice (one in the single-item
control), one recipient, one note, commit and ID publication. Graph setup and
verification were outside the timer. The server stayed up while binary order
alternated. The seed graph, parent sequence start and empty invoice tables were
restored per trial. Each cell has one warm-up pair and 30 measured pairs. The
session used auto_increment_increment=3. Each item had a unique input label.
After commit the driver's published item and parent IDs were compared with the
stored item Id and InvoiceId for that exact label. Counts, parent identity, note,
recipient, quantity and nullable unit price were checked on every run.

Milliseconds are independent medians, baseline / candidate. ORM is elapsed save
minus all timed mysqli calls, including Connector/C batch construction, add-column,
NULL marking, execution and fetching. The final column is the median within-pair
change in save latency with a 95% paired bootstrap interval.

| Invoices | New items | ORM ms | mysqli ms | Full save ms | Paired change (95% interval) |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0.24 / 0.25 | 3.64 / 3.57 | 3.88 / 3.84 | +0.3% [-8.6%, +8.2%] |
| 1 | 3 | 0.24 / 0.22 | 3.74 / 3.87 | 4.01 / 4.11 | -0.1% [-10.4%, +8.7%] |
| 10 | 30 | 0.34 / 0.36 | 11.52 / 10.84 | 11.87 / 11.27 | -4.1% [-11.9%, +2.0%] |
| 167 | 501 | 1.65 / 1.38 | 24.73 / 20.72 | 26.21 / 22.11 | -15.6% [-19.4%, +3.7%] |
| 250 | 750 | 1.86 / 1.66 | 30.92 / 25.71 | 32.87 / 27.45 | -14.3% [-23.1%, -7.8%] |
| 2,000 | 6,000 | 13.77 / 11.33 | 236.32 / 214.18 | 250.30 / 224.73 | -8.9% [-13.6%, -4.4%] |

To reproduce, build the benchmark against each writer with the same compiler,
toolchain, query expression provider and benchmark entry point:

```sh
python3 samples/invoice/bench/throughput.py "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_PROGRAM" --build-item-insert-profile "$PROFILE_PROGRAM"
python3 samples/invoice/bench/authored_item_insert.py "$BASELINE_PROGRAM" "$CANDIDATE_PROGRAM" "$INVOICE_PROGRAM" --trials 30
```

### dev002 full-save comparison on MariaDB 11.8.9

Both programs ran locally on tf-dev002 with a private socket-only server, durable
commits, and the same fixture, 30 alternating measured pairs and one warm-up pair
per size as above. The server and application databases used by other processes
were outside this benchmark.

The original binaries were SHA-256 verified on arrival. With the host's native
Connector/C 3.4.10, the single-item control finished (paired −0.5%, 95% interval
−4.7% to +2.1%). The first three-item candidate save failed before bulk execution.
A separate three-item run traced the failure to mysql_stmt_free_result returning
error 5025 on a newly prepared statement. Rollback left zero parents, items,
notes and links. Consequently the original candidate has no native bulk timings.

**Native Connector/C 3.4.10, isolated runtime correction.** The baseline was
unchanged. The candidate was relinked with the sole runtime change described in
the [compatibility note](../../../docs/simple-cpp-workarounds.md#bulk-item-execution-on-dev002-with-connectorc-3410).
For each row, milliseconds are independent medians, baseline / candidate.
Percentages are medians of within-pair changes, with 95% paired bootstrap intervals.

| Invoices | Items | ORM ms | mysqli ms | Full save ms | Paired change (95% interval) |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0.11 / 0.11 | 0.86 / 0.85 | 0.97 / 0.97 | +4.9% [-3.9%, +10.6%] |
| 1 | 3 | 0.12 / 0.12 | 0.84 / 0.84 | 0.96 / 0.96 | +1.5% [-4.8%, +11.5%] |
| 10 | 30 | 0.16 / 0.15 | 1.78 / 1.71 | 1.94 / 1.86 | -3.3% [-5.2%, -0.3%] |
| 167 | 501 | 0.84 / 0.70 | 5.38 / 4.13 | 6.23 / 4.79 | -22.4% [-23.6%, -21.0%] |
| 250 | 750 | 1.20 / 1.00 | 7.30 / 5.65 | 8.41 / 6.64 | -21.4% [-23.3%, -20.3%] |
| 2,000 | 6,000 | 8.50 / 6.76 | 41.83 / 39.07 | 50.47 / 45.82 | -8.2% [-10.3%, -6.6%] |

**Connector/C 3.3.17 control on the same dev002 server.** Both original binaries
used the reference client library scoped to their processes. Every generated Id and
InvoiceId was checked against its labeled input on every successful run in both
complete comparisons (451,670 items per comparison including warm-ups).

| Invoices | Items | ORM ms | mysqli ms | Full save ms | Paired change (95% interval) |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0.11 / 0.11 | 0.82 / 0.84 | 0.92 / 0.96 | +1.5% [-1.1%, +9.0%] |
| 1 | 3 | 0.11 / 0.11 | 0.87 / 0.90 | 0.99 / 1.02 | +0.1% [-5.6%, +7.8%] |
| 10 | 30 | 0.15 / 0.14 | 1.70 / 1.64 | 1.85 / 1.78 | -5.6% [-8.0%, -2.1%] |
| 167 | 501 | 0.85 / 0.66 | 5.30 / 4.14 | 6.16 / 4.75 | -24.4% [-27.5%, -20.1%] |
| 250 | 750 | 1.22 / 0.95 | 7.24 / 5.75 | 8.43 / 6.71 | -20.4% [-23.6%, -16.4%] |
| 2,000 | 6,000 | 8.89 / 6.72 | 42.71 / 39.56 | 51.60 / 46.27 | -10.4% [-11.6%, -7.7%] |

## dev002 upstream fix verification

Both variants used Simple C++ `9f29ef0d03728d8856aa931ae0c57a13f4c85c86`, native Connector/C 3.4.10 and MariaDB 11.8.9. The reproducer and writer rollback/retry suite passed. The full-save benchmark alternated execution order across 30 measured pairs per size after one warm-up pair. It verified 451,670 item ID/owner pairs including warm-ups. Each save used one transaction. Times are median full-save milliseconds. Changes are medians of the within-pair changes. The single-item control uses the ordinary prepared path in both variants. [Benchmark driver](authored_item_insert.py) · [upstream fix](https://github.com/alexstanciu-1/simplecpp/commit/9f29ef0d03728d8856aa931ae0c57a13f4c85c86)

| Items | Multi-VALUES ms | Typed writer ms | Paired change |
|---:|---:|---:|---:|
| 1 | 0.903 | 0.913 | +0.4% |
| 3 | 0.975 | 0.918 | -3.2% |
| 30 | 1.756 | 1.705 | -3.5% |
| 501 | 6.183 | 4.651 | -24.3% |
| 750 | 8.549 | 6.778 | -22.6% |
| 6,000 | 51.355 | 46.697 | -7.9% |

## InvoiceItems RETURNING with a streaming cursor

OpenM3 `6fed003`, Simple C++ `5524a021e`, local MariaDB 10.11.14, Connector/C 3.3.17 and Clang 18.1.3 at `-O1`. Both binaries used the same runtime and graph writer. Only the result-consumption block in `AuthoredItemInserts::flush` differed. The candidate opened a cursor, checked every row against the expected owner, required increasing item IDs, checked clean EOF and the exact row count, and closed the cursor before statement reuse. [Benchmark driver](authored_item_insert.py) · [Cursor implementation](https://github.com/alexstanciu-1/simplecpp/commit/5524a021ed6f4f0e8c0f4edcd5fa3972d09e485a)

One warm-up pair and 30 alternating measured pairs per size used a single durable transaction per save. The result timer starts after SQL execution, immediately before opening the cursor or buffering the result, and runs through row conversion, validation, ID collection and batch cleanup. It measures once per batch. Full-save timing also includes commit and publication. Times below are independent medians in milliseconds. Changes and bootstrap 95% intervals use the within-pair latency ratios.

| Items | Buffered result ms | Cursor result ms | Paired result change | Buffered save ms | Cursor save ms | Paired save change (95% interval) |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0.0104 | 0.0099 | −3.4% | 3.26 | 3.33 | +0.3% [−1.8%, +8.2%] |
| 3 | 0.0140 | 0.0157 | −9.7% | 4.21 | 4.35 | +7.0% [−1.3%, +20.9%] |
| 30 | 0.0297 | 0.0295 | −5.3% | 11.58 | 11.21 | −0.9% [−8.3%, +4.3%] |
| 501 | 0.2572 | 0.2440 | −5.6% | 16.36 | 16.45 | −2.8% [−6.9%, +6.5%] |
| 750 | 0.3937 | 0.3532 | −8.2% | 27.05 | 24.30 | −2.7% [−7.0%, +6.0%] |
| 6,000 | 2.9860 | 2.7855 | −7.5% | 166.49 | 170.84 | −1.4% [−5.3%, +2.1%] |

A separate pass timed every mysqli call. Its median paired full-save changes in ascending size order were +6.5%, +2.6%, −6.5%, +8.1%, −0.8% and −2.5%. Each pass verified all 451,670 published item IDs and owners against stored rows, including warm-ups, with an auto-increment step of three. The 501-item case reused the statement for an ordinary single-row tail after a 500-row typed batch. The cursor candidate also passed the full writer rollback/retry and regenerated-model suite.

Keep the buffered writer. At 6,000 items, result handling took about 1.8% of the buffered save and streaming saved about 0.20 ms on that step. The full-save intervals include both improvement and regression at every size in the batch-timed pass. These measurements cover the local socket configuration.

### Buffered writer ORM overhead

The per-call timing pass measures the first save on a fresh connection. ORM time is full save latency minus elapsed time inside mysqli calls, including transaction control, statement preparation, binding, execution and result fetching. Each percentage is the median of 30 per-save shares. The fixture creates invoices, items, delivery notes and recipient links to an existing customer.

| Invoices | Items | Median full save ms | Median ORM ms | Median ORM share |
|---:|---:|---:|---:|---:|
| 1 | 1 | 3.380 | 0.222 | 6.6% |
| 1 | 3 | 3.853 | 0.234 | 6.7% |
| 10 | 30 | 15.216 | 0.442 | 2.8% |
| 167 | 501 | 23.125 | 1.375 | 6.4% |
| 250 | 750 | 27.188 | 1.706 | 6.3% |
| 2,000 | 6,000 | 230.335 | 11.865 | 5.4% |

## Three-way InvoiceItems RETURNING comparison on Simple C++ 36474bbf3

All three full graph writers used the same Simple C++ runtime, local MariaDB 10.11.14, Connector/C 3.3.17 and Clang 18.1.3 at `-O1`. The source was the current writer worktree based on `46db688`, including its pending relationship changes. B uses buffered `get_result()` and D streams dynamic rows with `open_cursor()`. T streams integer slots with `open_typed_cursor()`, using one immutable `mysqli_layout("ii")` cached in the write model. Only the item result consumer and the typed layout differed. [Runtime revision](https://github.com/alexstanciu-1/simplecpp/commit/36474bbf3577c8cc465aedc8a6fdfe60713e25e6)

For each size, one warm-up triplet preceded 30 measured triplets. All six execution orders occurred five times. Each process performed its first save in one durable transaction on a fresh socket connection. The result timer starts after statement execution and covers opening the result, fetching, verifying and collecting all IDs and owners, and batch cleanup. The full-save timer includes the first model preparation, reference and child writes, commit and ID publication. Independent medians are shown alongside median within-triplet changes and percentile bootstrap intervals for the latter.

| Items | Result ms (B / D / T) | Full save ms (B / D / T) | Typed vs buffered result | Typed vs buffered save (95% interval) |
|---:|---:|---:|---:|---:|
| 1 | 0.0116 / 0.0107 / 0.0083 | 4.15 / 3.76 / 3.60 | -37.4% | -4.1% [-10.6%, +1.4%] |
| 3 | 0.0176 / 0.0134 / 0.0081 | 4.68 / 3.97 / 4.10 | -52.1% | -16.0% [-26.8%, -3.8%] |
| 30 | 0.0315 / 0.0305 / 0.0122 | 10.52 / 10.55 / 10.83 | -59.9% | +1.8% [-6.4%, +4.8%] |
| 501 | 0.2497 / 0.2425 / 0.0635 | 15.72 / 15.44 / 15.52 | -74.4% | -1.4% [-5.5%, +7.9%] |
| 750 | 0.3896 / 0.3610 / 0.0863 | 21.96 / 22.91 / 21.39 | -77.2% | -4.6% [-7.3%, +3.4%] |
| 6,000 | 2.8639 / 2.7710 / 0.5660 | 158.38 / 155.18 / 149.96 | -80.2% | -3.7% [-6.5%, -2.0%] |

Both single-row and typed bulk execution used the same insert SQL across variants. With the auto-increment step set to three, all 677,505 published item/owner pairs matched the labeled stored rows, including the 501-item bulk-to-single tail. Verification also checked invoice association, quantities, prices, recipient links and delivery notes outside the timed save. [Graph and verification code](authored_item_insert.py)

For 6,000 items, typed output cut median result-handling time by 2.30 ms. Its paired full-save time was 3.7% lower than buffered and 2.2% lower than dynamic (typed vs dynamic 95% interval −4.4% to +1.2%). Transaction latency varied much more than the result step. In particular, the three-item median result saving is under 0.01 ms, too small to explain its observed end-to-end difference on its own.

### dev002 with native Connector/C 3.4.10

The same three executables ran on dev002 against a disposable, socket-only MariaDB 11.8.9 instance. Each binary loaded the host's Connector/C 3.4.10. The graph, transaction boundaries, verification, timing boundaries and balanced trial order matched the local comparison above.

| Items | Result ms (B / D / T) | Full save ms (B / D / T) | Typed vs buffered result | Typed vs buffered save (95% interval) |
|---:|---:|---:|---:|---:|
| 1 | 0.0057 / 0.0061 / 0.0046 | 0.96 / 0.98 / 0.98 | -21.0% | +3.2% [-0.8%, +5.5%] |
| 3 | 0.0064 / 0.0065 / 0.0045 | 0.99 / 0.96 / 0.97 | -32.8% | -1.5% [-4.6%, +2.5%] |
| 30 | 0.0191 / 0.0178 / 0.0069 | 1.85 / 1.83 / 1.82 | -62.2% | -2.3% [-5.9%, +0.7%] |
| 501 | 0.2513 / 0.2215 / 0.0502 | 4.69 / 4.67 / 4.49 | -80.1% | -4.8% [-10.3%, -1.1%] |
| 750 | 0.3845 / 0.3393 / 0.0748 | 6.42 / 6.38 / 6.11 | -80.6% | -5.5% [-7.8%, -3.4%] |
| 6,000 | 2.8681 / 2.5291 / 0.5528 | 45.42 / 45.33 / 44.10 | -80.9% | -3.4% [-5.8%, -2.6%] |

The main run verified 677,505 item ID/owner pairs including warm-ups. A separate repeat with 120 measured triplets per size checked another 1,452 pairs. Its paired full-save changes were −0.1% for one item (95% interval −2.1% to +1.5%) and +0.2% for three (−2.8% to +1.7%). Each triplet used fresh processes and connections.

At 6,000 items typed output saved 2.32 ms in the result consumer. The full save improved by a paired 3.4% over buffered and 1.8% over dynamic. The typed writer also passed the full transactional suite on dev002, including failure after 500 child inserts, same-object retry and renamed storage. The model reader failed during fixture generation on dev002, so both fixture binaries were generated and compiled locally at the pinned revision and executed against the native dev002 database with the suite's database assertions.

The invoice item writer now uses typed output for both returned integer columns on single-row and bulk inserts. The measurements cover first saves on a local socket.

### Adopted typed writer overhead on dev002

Thirty first-save transactions per size used the adopted writer and the per-call timer. ORM time is elapsed save time outside mysqli calls. The mysqli column includes Connector/C work and MariaDB waits. Each invoice had a delivery note and one recipient link. Times and per-save ORM percentages are independent medians.

| Invoices | Items | ORM ms | mysqli ms | Full save ms | ORM share |
|---:|---:|---:|---:|---:|---:|
| 1 | 1 | 0.138 | 0.837 | 0.975 | 14.2% |
| 1 | 3 | 0.149 | 0.895 | 1.070 | 14.3% |
| 10 | 30 | 0.179 | 1.752 | 1.934 | 9.0% |
| 167 | 501 | 0.709 | 4.186 | 4.919 | 14.0% |
| 250 | 750 | 0.940 | 5.388 | 6.340 | 14.6% |
| 2,000 | 6,000 | 6.763 | 38.418 | 45.040 | 15.0% |

### Scoped input borrows on dev002

On OpenM3 `5d5761e` and Simple C++ `7fc9accb5`, the candidate passed the bulk owner vector by const reference and the dynamic values buffer by writable reference to the generated scalar binders. Compiler diagnostics confirmed the explicit references, including the live receiver for the owner vector and the retained batch owner for the writable buffer. Both variants used the same typed result slots, SQL, transaction and graph. The fixture used MariaDB 11.8.9 and native Connector/C 3.4.10 on dev002.

Each size had one warm-up pair and 30 measured pairs in alternating order. One pass measured ORM time as save time outside mysqli calls. A separate pass timed the full save with only begin and commit instrumented. Milliseconds are medians. The paired change is the median percentage change within pairs from the full-save pass, with a percentile bootstrap 95% interval.

| Items | ORM ms, current / borrowed | Full save ms, current / borrowed | Paired full-save change |
|---:|---:|---:|---:|
| 1 | 0.135 / 0.131 | 0.950 / 0.941 | −1.2% [−3.5%, +1.6%] |
| 3 | 0.137 / 0.136 | 0.980 / 0.945 | −3.0% [−7.3%, +0.8%] |
| 30 | 0.166 / 0.165 | 1.959 / 1.928 | −2.2% [−4.7%, +2.6%] |
| 501 | 0.643 / 0.642 | 4.691 / 4.580 | +0.1% [−1.9%, +2.7%] |
| 750 | 0.920 / 0.916 | 6.344 / 6.315 | −0.7% [−7.8%, +2.2%] |
| 6,000 | 6.293 / 6.292 | 43.602 / 45.128 | +2.1% [+0.7%, +5.0%] |

The paired ORM-time intervals covered zero at every size. Both passes verified every published item ID and owner against its labeled stored row, including the 501-item bulk-to-single tail. The candidate passed the full local writer suite, including rollback, same-object retry and regenerated storage names.

A separate 30-pair repeat at 6,000 items reversed the starting order. The paired full-save change was −1.0% [−3.8%, +3.0%]. The initial apparent slowdown did not reproduce. The production writer retains its existing binder signatures because these runs showed no repeatable save-time improvement.

### Owned Items replacement with detached position indexes

Keep the current item-ID-to-owner map. The detached hash index gave no consistent full-save improvement. Direct indexing was sensitive to the distance between IDs. On the largest sparse fixture it increased median ORM time from 22.490 to 43.653 ms while DB time stayed around 159 ms.

The comparison used the OpenM3 writer based on `567e858` with the Recipients selector, WSL, Simple C++ `47ffff815` for all three binaries, Clang `-O1`, Connector/C 3.3.17 and a local MariaDB 10.11.14 socket. Each invoice started with five items. One full replacement transaction updated four retained items, removed one and inserted one. Stored IDs started at 2³¹ and advanced by the indicated stride. The candidate writers built parallel vectors of retained uint32 item IDs and expected owners, then used the position returned by the index for the ownership check. Direct indexing had a 16 MiB budget per reconciliation batch of up to 500 invoices.

Each cell gives independent median **ORM / DB / full save times in milliseconds**. ORM time includes collecting keys and building the map or index. DB time includes timed mysqli calls through Connector/C, from transaction begin through commit, including prepare, bind, execution and result handling. Graph construction and fixture setup happen outside the save timer.

| Invoices | Stored items | ID stride | Current map | Detached hash | Direct index |
|---:|---:|---:|---:|---:|---:|
| 1 | 5 | 1 | 0.204 / 2.788 / 2.993 | 0.218 / 2.599 / 2.824 | 0.212 / 2.674 / 2.871 |
| 1 | 5 | 1024 | 0.193 / 2.463 / 2.658 | 0.202 / 2.547 / 2.727 | 0.203 / 2.622 / 2.832 |
| 10 | 50 | 1 | 0.290 / 3.841 / 4.146 | 0.303 / 3.820 / 4.137 | 0.322 / 3.848 / 4.171 |
| 10 | 50 | 1024 | 0.277 / 3.687 / 3.967 | 0.311 / 3.838 / 4.154 | 0.544 / 3.787 / 4.315 |
| 250 | 1250 | 1 | 3.065 / 22.367 / 25.588 | 2.954 / 22.158 / 25.117 | 2.937 / 22.721 / 25.698 |
| 250 | 1250 | 1024 | 2.938 / 21.768 / 24.724 | 2.977 / 22.195 / 25.101 | 7.840 / 22.322 / 30.326 |
| 2000 | 10000 | 1 | 23.002 / 160.944 / 184.248 | 22.871 / 162.341 / 185.536 | 23.337 / 161.877 / 183.849 |
| 2000 | 10000 | 1024 | 22.490 / 159.034 / 181.764 | 22.507 / 157.891 / 180.311 | 43.653 / 159.559 / 202.327 |

Each size and stride used one warm-up per variant and 18 measured rounds with balanced execution order. Each save ran in a fresh process against a warm database with durable commits. All 432 measured saves and 24 warm-ups verified the retained IDs, owners and field values, removal of omitted items and one new item per invoice. Direct indexing was slower than the current map in all 18 paired full saves at both sparse sizes of 250 and 2,000 invoices.
