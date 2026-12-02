<?php
require __DIR__ . '/../../../invoice/bench/qquery/legacy.php';

/** Application root for the legacy Hotels collection. */
class Application extends Row {
	public $Properties;
	public $Hotels;

	public function setProperties($rows)
	{
		$this->Properties = $rows;
	}

	public function setProperties_Item_($row, $index, $id, $check)
	{
		$this->Properties[$index] = $row;
	}

	public function setHotels($rows)
	{
		$this->Hotels = $rows;
	}

	public function setHotels_Item_($row, $index, $id, $check)
	{
		$this->Hotels[$index] = $row;
	}
}

/** Hotel with its selected facility-link memberships. */
class Hotel extends Row {
	public $FacilitiesLinks;

	public function setFacilitiesLinks($rows)
	{
		$this->FacilitiesLinks = $rows;
	}

	public function setFacilitiesLinks_Item_($row, $index, $id, $check)
	{
		$this->FacilitiesLinks[$index] = $row;
	}
}

/** Membership row pointing to a shared facility. */
class HotelFacilityLink extends Row {
	public $Popular;
	public $Facility;

	public function setFacility($facility)
	{
		$this->Facility = $facility;
	}
}

/** Facility target hydrated through each selected link. */
class HotelFacility extends Row {
	public $Name;
}

register_tables(['Application' => 'Application', 'Hotel' => 'Hotels', 'HotelFacilityLink' => 'Hotels_Facilities', 'HotelFacility' => 'HotelFacilities']);
QModelQuery::$TypesCache['Application']['Hotels'] = children('Hotel', 'Hotels', 'AppId');
QModelQuery::$TypesCache['Hotel']['FacilitiesLinks'] = children('HotelFacilityLink', 'Hotels_Facilities', 'Hotels');
QModelQuery::$TypesCache['HotelFacilityLink']['Popular'] = scalarField('Popular', 'int');
QModelQuery::$TypesCache['HotelFacilityLink']['Facility'] = ['#' => true, 'rc' => 'Facilities',
	'rc_t' => [4, 'HotelFacility'], 'refs' => ['HotelFacility'], 'j' => ['HotelFacilities' => ['HotelFacility']]];
QModelQuery::$TypesCache['HotelFacility']['Name'] = scalarField('Name', 'string');
$db = new Storage();
$db->connection = new mysqli('localhost', 'root', '', 'hotel_read',0, $argv[1]);
$selector = trim(file_get_contents(__DIR__ . '/selector.qquery'));
if (($argv[2] ?? '') === 'rooms') {
	require __DIR__ . '/rooms.php';
	return;
}
if (isset($argv[2])) {
	require __DIR__ . '/../../../invoice/bench/qquery/bench.php';
	bench_qquery($db, $selector, 'Hotels', (int)$argv[2]);
	return;
}
$app = new Application();
$app->setId(1);
$data = [];
QQuery($selector, null, $app, $data, true, null, $db);
$first = null;
foreach ($app->Hotels as $hotel) {
	echo "hotel $hotel->Id\n";
	$links = iterator_to_array($hotel->FacilitiesLinks ?? new ArrayObject());
	usort($links, fn($a, $b) => $a->Id <=> $b->Id);
	foreach ($links as $link) {
		$f = $link->Facility;
		$first ??= $f;
		echo "link $link->Id $f->Id $f->Name ", (int)($f === $first), "\n";
	}
}
