<?php
// Driver for run.py's disposable, socket-only server.
mysqli_report(MYSQLI_REPORT_ERROR | MYSQLI_REPORT_STRICT);
[$script, $work, $rounds] = $argv;
$db = new mysqli('localhost', 'root', '', '', 0, "$work/db.sock");
[$allocation, $parents, $children] = json_decode(file_get_contents("$work/plan.json"), true, flags: JSON_THROW_ON_ERROR);
$payload = json_decode(file_get_contents("$work/input.json"), true, flags: JSON_THROW_ON_ERROR)['Invoices'];
$modes = ['auto_rows', 'auto_batch', 'seq_batch'];
$prepared = [];
foreach ($modes as $mode) {
    $db->query("CREATE DATABASE `$mode`");
    $db->select_db($mode);
    $ddl = file_get_contents($work . ($mode === 'seq_batch' ? '/seq.sql' : '/auto.sql'));
    $db->multi_query($ddl);
    while ($db->more_results()) { $db->next_result(); }
    $prepared[$mode] = [
        'parent' => $db->prepare($mode === 'seq_batch' ? $parents['sql'] :
            'INSERT INTO Invoices (Number, CustomerName) VALUES (?, ?)'),
        'child' => $db->prepare($mode === 'auto_rows' ?
            'INSERT INTO InvoiceItems (InvoiceId, Description, Quantity) VALUES (?, ?, ?)' : $children['sql']),
    ];
}

function writeGraph($db, $mode, $stmts, $allocation, $parents, $children, $injectFailure) {
    $db->begin_transaction();
    try {
        $ids = [];
        if ($mode === 'seq_batch') {
            foreach ($db->query($allocation['sql']) as $row) {
                $ids[$row['input_slot']] = (int)$row['allocated_id'];
            }
            $values = [];
            foreach ($parents['binding_rows'] as [$slot, $number, $customer]) {
                array_push($values, $ids[$slot['input_slot']], $number, $customer);
            }
            $stmts['parent']->execute($values);
        } else {
            foreach ($parents['binding_rows'] as [$slot, $number, $customer]) {
                $stmts['parent']->execute([$number, $customer]);
                $ids[$slot['input_slot']] = $db->insert_id;
            }
        }
        $values = [];
        foreach ($children['binding_rows'] as [$slot, $description, $quantity]) {
            $id = $ids[$slot['input_slot']];
            if ($injectFailure && $description === 'line-99-3') { $id = null; }
            if ($mode === 'auto_rows') {
                $stmts['child']->execute([$id, $description, $quantity]);
            } else {
                array_push($values, $id, $description, $quantity);
            }
        }
        if ($mode !== 'auto_rows') { $stmts['child']->execute($values); }
        $db->commit();
    } catch (Throwable $e) {
        $db->rollback();
        throw $e;
    }
}

function counts($db) {
    return $db->query('SELECT (SELECT COUNT(*) FROM Invoices), (SELECT COUNT(*) FROM InvoiceItems)')->fetch_row();
}
foreach ($modes as $mode) {
    $db->select_db($mode);
    try {
        writeGraph($db, $mode, $prepared[$mode], $allocation, $parents, $children, true);
        throw new RuntimeException('Expected NOT NULL failure');
    } catch (mysqli_sql_exception $e) {
        if (!in_array($e->getCode(), [1048, 1138], true)) { throw $e; }
    }
    if (array_map('intval', counts($db)) !== [0, 0]) { throw new RuntimeException("Partial write in $mode"); }
}

$times = [];
for ($i = 0; $i < $rounds + 3; ++$i) {
    foreach ($modes as $k => $_) {
        $mode = $modes[($k + $i) % 3];
        $db->select_db($mode);
        $start = hrtime(true);
        writeGraph($db, $mode, $prepared[$mode], $allocation, $parents, $children, false);
        $elapsed = (hrtime(true) - $start) / 1e6;
        if ($i >= 3) { $times[$mode][] = $elapsed; }
    }
}
foreach ($modes as $mode) {
    $db->select_db($mode);
    $runs = $rounds + 3;
    if (array_map('intval', counts($db)) !== [$runs * 100, $runs * 300]) {
        throw new RuntimeException("Incorrect counts for $mode");
    }
    $rows = $db->query('SELECT p.Id, p.Number, p.CustomerName, c.Description, c.Quantity
                        FROM Invoices p JOIN InvoiceItems c ON c.InvoiceId=p.Id ORDER BY p.Id,c.Quantity');
    $line = 0;
    foreach ($rows as $row) {
        $parent = $payload[intdiv($line, 3) % 100];
        $child = $parent['Items'][$line % 3];
        if ($row['CustomerName'] !== $parent['CustomerName'] || $row['Number'] !== $parent['Number']
            || $row['Description'] !== $child['Description'] || (float)$row['Quantity'] !== (float)$child['Quantity']) {
            throw new RuntimeException("Wrong parent or value at $mode row $line");
        }
        ++$line;
    }
    if ($line !== $runs * 300) { throw new RuntimeException("Incomplete join for $mode"); }
    sort($times[$mode]);
    $t = $times[$mode];
    $median = ($t[intdiv($rounds - 1, 2)] + $t[intdiv($rounds, 2)]) / 2;
    printf("%s median %.3f ms, p95 %.3f ms, %d graphs verified\n", $mode, $median, $t[(int)ceil(.95*$rounds)-1], $runs);
}
echo $db->server_info, " / rollback verified for all modes\n";
