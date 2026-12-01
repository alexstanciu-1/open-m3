# TravelFuse search-session insert comparison

This benchmark takes the direct PHP hotel/offer merge and its three result-table
definitions from a TravelFuse checkout. The adapter uses OpenM3's transaction,
save-scoped statement cache and batch writer on the same table shape. Both
receive identical pre-serialized synthetic hotel and offer JSON. The timer
includes preparation of bindings or escaped tuples, ID readback, the existing
offer-index query, both offer writes, the progress counter and commit. Operator
API requests, object normalization, JSON serialization, fixture parsing, schema
creation and result verification take place outside the measured interval.

One outer transaction spans the response on both sides. The PHP harness supplies
the nested transaction callback and binds the real progress-counter method to a
fixture connection. Only the ID, count and timestamp columns of the auxiliary
progress table are needed. Both writers take the same packet-sized groups.
Each trial starts its own MariaDB instance with durable commits. After each save
the runner checks child ownership, counts, progress and an ordered digest of
every column in all three result tables.

Use the existing invoice benchmark toolchain. Stage these artifacts together on
the benchmark host, along with PHP mysqli and the Simple C++ binary's runtime
libraries. Run from the repository root to prepare a new staging directory.

```sh
stage=$(mktemp -d)
bench=samples/invoice/bench
python3 "$bench/search_session/prepare.py" "$TF_ECOMM_ROOT" "$stage"
python3 "$bench/throughput.py" "$SCPP_ROOT" "$TOOLCHAIN_JSON" "$INVOICE_PROGRAM" --build-search-writer "$stage/session-writer"
cp "$bench/search_session/compare.py" "$bench/search_session/direct.php" "$bench/temporary_db.py" "$stage/"
(cd "$stage" && python3 compare.py)
```

## dev002 results, 2026-12-01

TravelFuse checkout `af6c8486`, PHP 8.2, MariaDB 11.8.9, six trials per writer. Each trial inserted 5,600 hotels, 16,800 offers and 16,800 offer payloads in six chunks and one commit. The input contained 5,610,158 bytes of JSON. All twelve table digests matched.

| Writer | Median rows/s | Range | Median offers/s | Median seconds |
|---|---:|---:|---:|---:|
| tf | 39,852 | 39,128–40,790 | 17,079 | 0.984 |
| orm | 40,261 | 38,612–40,806 | 17,255 | 0.974 |
