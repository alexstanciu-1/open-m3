<?php
require __DIR__ . '/../../../bench/qquery/legacy.php';

/** Root object supplied to QQuery. */
class Application extends Row {
	public $Invoices;

	public function setInvoices($rows)
	{
		$this->Invoices = $rows;
	}

	public function setInvoices_Item_($row, $index, $id, $check)
	{
		$this->Invoices[$index] = $row;
	}
}

/** Selected invoice fields and the generated-style collection setters used by Omi. */
class Invoice extends Row {
	public $Number;
	public $Items;

	public function setItems($rows)
	{
		$this->Items = $rows;
	}

	public function setItems_Item_($row, $index, $id, $check)
	{
		$this->Items[$index] = $row;
	}
}

/** Selected and filtered line-item fields. */
class InvoiceItem extends Row {
	public $Description;
	public $UnitPrice;
}

$modelDir = __DIR__ . '/../../../../../v0.1/samples/invoice_project/src/model/';
$invoice = json_decode(file_get_contents($modelDir . 'invoice.json'), true, flags: JSON_THROW_ON_ERROR);
$item = json_decode(file_get_contents($modelDir . 'invoice_item.json'), true, flags: JSON_THROW_ON_ERROR);
$itemsTable = $item['storage']['table'];
register_tables(['Application' => 'Application', 'Invoice' => $invoice['storage']['table'], 'InvoiceItem' => $itemsTable]);
QModelQuery::$TypesCache['Application']['Invoices'] = children('Invoice', $invoice['storage']['table'], 'AppId');
QModelQuery::$TypesCache['Invoice']['Items'] = children('InvoiceItem', $itemsTable, $invoice['properties']['Items']['storage']['oneToMany']);
QModelQuery::$TypesCache['Invoice']['Number'] = scalarField('Number', $invoice['properties']['Number']['type.name']);
foreach (['Description', 'UnitPrice'] as $field) {
	QModelQuery::$TypesCache['InvoiceItem'][$field] = scalarField($field, $item['properties'][$field]['type.name']);
}
$db = new Storage();
$db->connection = new mysqli('localhost', 'root', '', 'invoice_read', 0, $argv[1]);
$selector = trim(file_get_contents(__DIR__ . '/selector.qquery'));
if (isset($argv[2])) {
	require __DIR__ . '/../../../bench/qquery/bench.php';
	bench_qquery($db, $selector, 'Invoices', (int)$argv[2]);
	return;
}
$app = new Application();
$app->setId(1);
$data = [];
QQuery($selector, null, $app, $data, true, null, $db);
foreach ($app->Invoices as $invoice) {
	echo "invoice $invoice->Id $invoice->Number\n";
	$items = iterator_to_array($invoice->Items ?? new ArrayObject());
	usort($items, fn($a, $b) => $a->Id <=> $b->Id);
	foreach ($items as $item) {
		echo "item $item->Id $item->Description\n";
	}
}
