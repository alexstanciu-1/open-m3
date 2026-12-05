# Typed results for the one-ID invoice query

The Simple C++ patch in this directory adds one mysqli operation to
`8c9b1a5ad`. Apply it to a separate compiler checkout. OpenM3 detects the
published header when building the provider. Build applications with the same
toolchain as their provider.

For `Invoices.{Number WHERE Id=$id}`, both paths execute the same prepared
statement and bind a fresh integer through `db_execute`. The typed operation
consumes the pending result, checks the two column types and enforces at most
one row. MariaDB fills fixed-size result buffers. Numbers longer than 128
bytes use a length-aware second fetch. A hit initializes the nullable invoice
Id and required Number from typed locals. A miss returns the empty collection.
SQL NULL retains the property-specific diagnostic. Other query shapes use
the existing decoder.

## Reproduce

From the OpenM3 repository root, set `STOCK` and `TYPED` to separate
Simple C++ checkouts of `8c9b1a5ad`. Configure both with JSON, filesystem,
and mysqli. Apply the patch before building the typed checkout.

```sh
git -C "$TYPED" apply "$PWD/prototypes/mysqli_typed_result/simplecpp-8c9b1a5ad.patch"
for compiler in "$STOCK" "$TYPED"; do
    (cd "$compiler" && cmake --preset default -DSCPP_ENABLE_JSON=ON -DSCPP_ENABLE_FILESYSTEM=ON -DSCPP_ENABLE_MYSQLI=ON && cmake --build --preset default)
done
python3 modules/orm/read/generator/query/build.py "$STOCK" /tmp/provider-stock
python3 modules/orm/read/generator/query/build.py "$TYPED" /tmp/provider-typed
python3 -B samples/invoice/tests/query/provider/check.py "$STOCK" /tmp/provider-stock/openm3-query-provider
python3 -B samples/invoice/tests/query/provider/check.py "$TYPED" /tmp/provider-typed/openm3-query-provider
python3 -B samples/invoice/bench/query_reuse.py "$TYPED" /tmp/provider-stock/openm3-query-provider \
    modules/orm/read/runtime/query.phs --typed-provider /tmp/provider-typed/openm3-query-provider --pairs 24 --reads 5000
```

The benchmark compiles both applications against the patched runtime, using
the stock-built provider to generate the dynamic baseline. It checks which
fetch was emitted and verifies the returned Id and Number on every read.

## Measurement

On local MariaDB 10.11.14 over a Unix socket with Clang `-O1`, 24 alternating
pairs of 5,000 reads followed 32 warm-up reads per connection. The median
end-to-end time was 150.75 µs/read for dynamic rows and 140.57 µs/read for
typed results. The median of the 24 within-pair latency reductions was 2.02%.
Each timed trial recorded 5,000 server executes, zero prepares and zero closes.
The timer covers DB, driver, ORM and result checks together. These measurements
do not isolate decoder CPU or allocation counts.
