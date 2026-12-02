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
