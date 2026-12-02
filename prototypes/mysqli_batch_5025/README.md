# Connector/C 3.4.10 error 5025 on the first mysqli_stmt::execute_batch

**Resolved in Simple C++ `9f29ef0d`.** The [upstream fix](https://github.com/alexstanciu-1/simplecpp/commit/9f29ef0d03728d8856aa931ae0c57a13f4c85c86) handles an empty previous result when starting typed execution and preserves diagnostics for genuine failures. On dev002 the first bulk insert fails during cleanup, before binding or execution. A fix to that cleanup check allowed both the standalone reproducer and the full OpenM3 graph save to pass.

## Verified reproducer

Tested with Simple C++ `v0.2/develop-php` at `f8d641d09ada45f39b514432fd380b95103965f8`, Linux x86-64, MariaDB Server **11.8.9**, and the host's native Connector/C **3.4.10**. The PHP-flavor fixture uses one temporary InnoDB table, one placeholder, and two owner values, 31 and 17. It prepares the statement once and calls `execute_batch` as its first execution. It prints the statement diagnostics before rollback on failure. [Standalone source](main.phs) · [Module manifest](module.json)

From this directory, use a mysqli-enabled Simple C++ build and its matching Clang toolchain JSON. Point `SOCKET` at a disposable MariaDB instance where the local root account can connect through that socket. The executable expects a database named `repro`. Confirm that the program resolves the native 3.4.10 client library.

```sh
out=$(mktemp -d)
php8.5 "$SCPP_ROOT/compiler/main.php" build "$PWD/module.json" \
    "$SCPP_ROOT/build/clang/native-layout/facts.json" "$out/cpp" "$out/native" "$TOOLCHAIN_JSON"
ldd "$out/native/program" | grep libmariadb
mariadb --no-defaults --socket="$SOCKET" -uroot -e 'CREATE DATABASE IF NOT EXISTS repro'
"$out/native/program" "$SOCKET"
```

| Runtime on dev002, native Connector/C 3.4.10 | Exit | Actual stdout |
|---|---:|---|
| Upstream `f8d641d09` | 1 | `5025 Statement has no result set` |
| Same build with the one-line diagnostic fix below | 0 | `1 31` and `2 17`, on separate lines |

## Failure and tested fix

A trace of the failing OpenM3 save recorded `mysql_stmt_free_result(n)` returning **1**, with statement errno **5025** and message **Statement has no result set**. In `execute_typed_batch`, that return immediately calls `stmt_fail(s)`. The ordinary prepared path also calls `mysql_stmt_free_result` but continues to parameter binding and execution. This accounts for a working single-item save and a failing first multi-item flush on the same host. [Pinned runtime source](https://github.com/alexstanciu-1/simplecpp/blob/f8d641d09ada45f39b514432fd380b95103965f8/runtime/src/mysqli/mysqli.cpp#L383)

The entire change tested in the isolated runtime was:

```diff
--- a/runtime/src/mysqli/mysqli.cpp
+++ b/runtime/src/mysqli/mysqli.cpp
@@ -401,7 +401,7 @@
     for (auto &column : data->columns)
         bindings.push_back(column.binding(row, bulk));
     s.result_available = false;
-    if (mysql_stmt_free_result(n))
+    if (mysql_stmt_free_result(n) && mysql_stmt_errno(n) != 5025)
         return stmt_fail(s);
     if (bulk && mysql_stmt_attr_set(n, STMT_ATTR_ARRAY_SIZE, &count))
         return stmt_fail(s);
```

The exception applies only to error 5025 **from this cleanup call**. Other cleanup errors and failures from attribute setup, binding, or execution still propagate. The numeric check documents exactly what we tested. Upstream can choose a supported symbolic constant or a lifecycle-aware cleanup implementation.

## Integration evidence and release gate

- With the unmodified runtime and native 3.4.10 client, a failed three-item graph save rolled back to zero invoices, items, delivery notes and recipient links. With the original binaries and Connector/C 3.3.17 on the same 11.8.9 server, every benchmark size passed.
- With the isolated fix and native 3.4.10, the full benchmark verified **451,670 item identities and owners**, including a 500-row bulk execution followed by one ordinary row on the same statement. Median paired latency improved **21.4%** for 750 items and **8.2%** for 6,000 items. [Full timing and compatibility results](../../samples/invoice/bench/profile.md#dev002-full-save-comparison-on-mariadb-1189)
- The upstream revision passed all three release checks on dev002. The standalone reproducer returned `1 31` and `2 17`, the full writer rollback/retry suite passed and the six-size comparison verified every generated item ID and owner. [Upstream-fix benchmark](../../samples/invoice/bench/profile.md#dev002-upstream-fix-verification)
