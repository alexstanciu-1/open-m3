<?php
// Supply the generated model accessors and storage cache needed by the archived query engine.
require __DIR__ . '/../../../../v0.1/deps/omi-frame/src/functions/base.php';
foreach (['QModelQuery', 'QSqlParserQuery', 'QSqlParserModel'] as $class) {
	require __DIR__ . "/../../../../v0.1/deps/omi-frame/src/orm/query/model/$class.php";
}

/** Storage marker expected by the archive. */
interface QIStorage {}

/** Model marker expected by the public QQuery entry point. */
interface QIModel {}

/** Provide the database connection and the concrete fixture type IDs. */
class Storage implements QIStorage {
	public static array $types = [];

	public mysqli $connection;

	public function getTypeIdInStorage($name)
	{
		return self::$types[$name];
	}
}

/** The fixture has no polymorphic columns. */
class QSqlModelInfoType {
	public static function GetColumnsTypeInfo()
	{
		return [];
	}
}

/** Collection container used by the legacy generated-style setters. */
class QModelArray extends ArrayObject {
	public $_key;

	public function setModelProperty($prop, $parent)
	{
	}
}

/** Describe the identity column and storage table of a fixture row. */
class RowType {
	public string $class;
	public array $properties = [];

	public function getIdCn()
	{
		return "Id";
	}

	public function getTableName()
	{
		return QModelQuery::$TypesCache[$this->class]["#%table"];
	}
}

/** Identity accessors common to the fixture models. */
class Row implements QIModel {
	public $Id;

	public function getId()
	{
		return $this->Id;
	}

	public function setId($id)
	{
		$this->Id = $id;
	}

	public function init($full)
	{
	}

	public function getModelType()
	{
		$type = new RowType();
		$type->class = static::class;
		$type->properties = QModelQuery::$TypesCache[$type->class];
		return $type;
	}
}

function scalarField($name, $type)
{
	return ['vc' => $name, 'rc_t' => [$type], '$' => [$type]];
}
function children($class, $table, $owner)
{
	return ['[]' => ['#' => true, 'refs' => [$class]], 'o2m' => true, 'ct' => $table,
		'cf' => ['Id', [Storage::$types[$class], $class]], 'cb' => $owner];
}
/** Register concrete application models in the archived SQL cache format. */
function register_tables(array $tables): void
{
	foreach ($tables as $class => $table) {
		Storage::$types[$class] = count(Storage::$types) + 1;
		$type = [Storage::$types[$class], $class];
		QModelQuery::$TypesCache[$class] = ['#%table' => $table, '#%tables' => [$table => ['id' => 'Id', 'ty' => $type]],
			'#%id' => ['Id', $type], '#%misc' => [], 'Id' => scalarField('Id', 'int')];
	}
}
