# Invoice read with archived Omi-frame

Run [omi.php](omi.php) to read the same invoice page as the compiled OpenM3
fixture. Both readers consume [selector.qquery](selector.qquery).

```php
QQuery('Invoices.{Id, Number, Items.{Id, Description WHERE UnitPrice>10 ORDER BY Id} ORDER BY Id LIMIT 2}',
    null, $app, $data, true, null, $db);
```

The example reads the invoice and item table names, scalar types and Items
owner column from the [v0.1 invoice model](../../../../../v0.1/samples/invoice_project/src/model/invoice.json)
and its sibling item model. It calls the archived QQuery parser, planner, SQL
executor and hydrator. The fixture supplies model setters, type IDs and the SQL
metadata cache normally supplied by an installed application. The two readers
use the same seeded tables and ordinary integer IDs.

The first returned invoice, INV-007, has items 71 (paper) and 72 (ink).
The child predicate excludes item 73. INV-011 remains on the page with no
qualifying items. The third invoice has a qualifying item outside the page.

On a **disposable local MariaDB socket** the following runs just the Omi sample.
The fixture creates a new database named `invoice_read`.

```sh
mariadb --no-defaults -uroot --socket="$SOCKET" < samples/invoice/tests/query/omi/fixture.sql
php -d 'error_reporting=E_ERROR|E_PARSE' samples/invoice/tests/query/omi/omi.php "$SOCKET"
```

For the automated comparison, the [benchmark runner](../../../bench/qquery/compare.py)
creates its own temporary server, verifies the complete results and times
repeated reads over the same Unix socket.

## Ordering collection members

The child-order regression runs both readers on one schema and compares their
iteration order directly. With `Items.{Id, Description WHERE UnitPrice>10
ORDER BY UnitPrice DESC, Id DESC}`, invoice 7 returns items 74, 72, 71.
The first two have the same price. Invoice 11 has no qualifying items, and
invoice 20 returns 203, 201, 202. OpenM3 orders each batch by owner, then by
the declared child keys, appending target identity ascending when omitted.
Specify an explicit tie-breaker for portable ordering of ties across engines.

```sh
python3 -B samples/invoice/tests/query/omi/child_order.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

## Nested row membership

The nested-row regression runs `(Id, (CustomerName, Number))` against the
same three invoice rows with both readers. Invoice 20 is paired with invoice
7’s customer and number in the query. IN returns 7 and 11. NOT IN returns 20.

```sh
python3 -B samples/invoice/tests/query/omi/nested_rows.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

## Graph reads by local and related ID lists

The ID-list regression compares both operators against QQuery using
`[11, 7, 7, 999]`. It checks invoice and item iteration order and uses the
temporary server's command log to verify direct root execution and the absence
of child commands for empty root IN. The child cases select invoices through
ID 11 and filter Items by `[72, 201, 72, 999]`. They compare the nonempty list
with QQuery and check both empty-list cases and the filtered relationship
state in OpenM3. The description cases use a quoted value, a duplicate, a missing value and
empty vectors, and keep an invoice with no items in the result. The server
log verifies prepared root and direct child reads.

```sh
python3 -B samples/invoice/tests/query/omi/graph_id_list.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```


The same test puts the item list in the invoice WHERE and adds an invoice
with no items. Both readers exclude that invoice. On NOT IN, Omi returns
invoice 7 twice because two items qualify. OpenM3 returns it once and the
second one-invoice page contains invoice 11. Both load the complete Items
collection for each returned invoice.

## Flat invoice-number lists

The [string-list regression](string_list.py) compares both operators against
archived QQuery using a quoted invoice number, a duplicate, and an absent
number. It also checks empty vectors and counts the actual MariaDB commands.

```sh
python3 -B samples/invoice/tests/query/omi/string_list.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```
