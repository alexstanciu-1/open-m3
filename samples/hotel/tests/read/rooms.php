<?php
/** Property carrying the selected rooms. */
class Property extends Row {
	public $Rooms;

	public function setRooms($rows)
	{
		$this->Rooms = $rows;
	}

	public function setRooms_Item_($row, $index, $id, $check)
	{
		$this->Rooms[$index] = $row;
	}
}

/** Room carrying the selected rate indexes. */
class Room extends Row {
	public $Rates_Indexes;

	public function setRates_Indexes($rows)
	{
		$this->Rates_Indexes = $rows;
	}

	public function setRates_Indexes_Item_($row, $index, $id, $check)
	{
		$this->Rates_Indexes[$index] = $row;
	}
}

/** One room membership in a rate plan. */
class RateIndex extends Row {
	public $Rate_Plan;

	public function setRate_Plan($plan)
	{
		$this->Rate_Plan = $plan;
	}
}

/** Identity shared by multiple rate indexes. */
class RatePlan extends Row {
	public $Name;
}

register_tables(['Property' => 'Properties', 'Room' => 'Rooms', 'RateIndex' => 'RateIndexes', 'RatePlan' => 'RatePlans']);
QModelQuery::$TypesCache['Application']['Properties'] = children('Property', 'Properties', 'AppId');
QModelQuery::$TypesCache['Property']['Rooms'] = children('Room', 'Rooms', 'PropertyId');
QModelQuery::$TypesCache['Room']['Rates_Indexes'] = children('RateIndex', 'RateIndexes', 'RoomId');
QModelQuery::$TypesCache['RateIndex']['Index'] = scalarField('Index', 'int');
QModelQuery::$TypesCache['RateIndex']['Rate_Plan'] = ['#' => true, 'rc' => 'PlanId',
	'rc_t' => [Storage::$types['RatePlan'], 'RatePlan'], 'refs' => ['RatePlan'], 'j' => ['RatePlans' => ['RatePlan']]];
QModelQuery::$TypesCache['RatePlan']['Name'] = scalarField('Name', 'string');

$app = new Application();
$app->setId(1);
$data = [];
QQuery(trim(file_get_contents(__DIR__ . '/rooms.qquery')), null, $app, $data, true, null, $db);
$first = null;
foreach ($app->Properties as $property) {
	echo "property $property->Id\n";
	$rooms = iterator_to_array($property->Rooms ?? new ArrayObject());
	usort($rooms, fn($a, $b) => $a->Id <=> $b->Id);
	foreach ($rooms as $room) {
		echo "room $room->Id\n";
		foreach ($room->Rates_Indexes ?? [] as $rate) {
			$plan = $rate->Rate_Plan;
			$first ??= $plan;
			if ($plan !== $first) { throw new Exception('Expected shared rate plan'); }
			echo "rate $rate->Id $plan->Id $plan->Name\n";
		}
	}
}
