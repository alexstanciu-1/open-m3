<?php
require __DIR__ . '/tf_methods.php';

// The measured callback runs inside the same outer transaction as OpenM3.
function q_transaction(callable $fn) { return $fn(); }
class QApp {
    public static function GetStorage() { return (object)['connection' => $GLOBALS['db']]; }
}
$records = array_map(fn($line) => explode("\t", $line), file($argv[2], FILE_IGNORE_NEW_LINES));
$db = new mysqli('localhost', 'root', '', 'session_bench', 0, $argv[1]);
$now = fn() => $db->query('SELECT UNIX_TIMESTAMP(NOW(6))')->fetch_row()[0];
$start = $now();
$db->begin_transaction();
try {
    $hotels = $offers = $data = $forward = $reverse = [];
    foreach ($records as $cells) {
        [$end, $id, $hotel] = $cells;
        $hotels[$id] = "(1, $id, $id, 1, '".$db->real_escape_string($hotel)."', 1, '7', 1)";
        for ($j = 0; $j < 3; ++$j) {
            [$price, $meal, $code, $json] = array_slice($cells, 3 + $j * 4, 4);
            $offers[] = [$id, $j+1, $db->real_escape_string($price), $db->real_escape_string($price),
                'yes', 'EUR', $db->real_escape_string($meal), 1, ''];
            $data[] = [$id, $j+1, $db->real_escape_string($code), 1, $db->real_escape_string($json)];
        }
        if ($end === '1') {
            \Omi\TF\TravelFuse_Search_v2::merge_response_batches('session_bench', $db, $hotels, $offers,
                $data, [1, 'bench'], 1, $forward, $reverse);
            $hotels = $offers = $data = [];
        }
    }
    $db->commit();
} catch (Throwable $e) {
    $db->rollback();
    throw $e;
}
echo $start, ' ', $now(), "\n";
