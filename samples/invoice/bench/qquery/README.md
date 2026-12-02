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
