<?php
/** Open and close a read-only snapshot for every measured graph on our private connection. */
function qquery_snapshot(Storage $storage, string $selector): Application
{
	$db = $storage->connection;
	$db->query('BEGIN NOT ATOMIC SET TRANSACTION ISOLATION LEVEL REPEATABLE READ; START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY; END');
	try {
		$app = new Application();
		$app->setId(1);
		$data = [];
		QQuery($selector, null, $app, $data, true, null, $storage);
		$db->commit();
		return $app;
	} catch (Throwable $failure) {
		$db->rollback();
		throw $failure;
	}
}

/** Time warm reads between two server timestamps, reusing one connection. */
function bench_qquery(Storage $db, string $selector, string $root, int $reads): void
{
	for ($i = 0; $i < 10; $i++) {
		qquery_snapshot($db, $selector);
	}
	$clock = "SELECT CAST(UNIX_TIMESTAMP(NOW(6))*1000000 AS UNSIGNED) AS bench_clock";
	$start = (int)$db->connection->query($clock)->fetch_row()[0];
	$count = 0;
	for ($i = 0; $i < $reads; $i++) {
		$count += count(qquery_snapshot($db, $selector)->$root);
	}
	$end = (int)$db->connection->query($clock)->fetch_row()[0];
	echo ($end - $start), ' ', $count, "\n";
}
