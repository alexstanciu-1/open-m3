"""Generate typed adapters for scalar records owned singly by root collection members."""
from write_projection import literal, scalar_type, source_value


def owned_properties(app, models):
    for collection, prop in app["properties"].items():
        if not prop.get("type.list") or prop.get("struct.weakref"):
            continue
        parent = models[scalar_type(prop)]
        for field, edge in parent["properties"].items():
            target = models.get(scalar_type(edge))
            if target and not (edge.get("type.list") or edge.get("struct.weakref") or
                               edge.get("storage", {}).get("oneToOne")):
                yield collection, parent, field, target


def bind_method(target, models):
    """Emit the child value binding and deferred identity publication once per target type."""
    name = target["name"]
    code = [f"    private function bind_{name}({target['namespace']}\\{name} $source, int $owner, WriterOccurrence $route,"
            " SaveFieldMask $mask, DatabaseTransaction $tx): OwnedOneEdit {",
            "        $source->orm_check_write_id($route->path . '.Id');",
            "        $row = new OwnedOneEdit($owner, $source->Id);"]
    for slot, (key, prop) in enumerate(sorted(target["properties"].items())):
        if key == "Id" or scalar_type(prop) in models or prop.get("type.list"):
            continue
        word, bit = divmod(slot, 16)
        code.extend([f"        if (($mask->word({word}) & {1 << bit}) !== 0 && ($row->id === null || $source->orm_has({literal(key)}))) {{",
                            f"            $row->fields[{literal(key)}] = new ItemFieldValue({source_value(key, prop)});",
                            "        }"])
    return [*code, "        if ($row->id === null) {",
            "            if (!$source->orm_claim_insert()) { throw new Exception('Repeated owned record at ' . $route->path); }",
            "            $tx->on_finish(function(bool $commit) use ($source, $row): void {",
            "                if ($commit) { $source->orm_finish_insert($row->allocated); }",
            "                else { $source->orm_finish_insert(null); }", "            });", "        }",
            "        return $row;", "    }"]


def owned_adapters(app, models):
    """Prepare physical routes once and compile typed graph access for each declared edge."""
    members, init, methods, calls = [], [], [], []
    parts = {}
    binders = {}
    for index, (collection, parent, field, target) in enumerate(owned_properties(app, models)):
        parts.setdefault(collection, []).append(field)
        path = f"{app['name']}.{collection}.{field}"
        base = f"{app['name']}.{collection}"
        members.extend([f"    private WriterOccurrence $route_{index};", f"    private WriterOccurrence $parent_{index};"])
        init.extend([f"        $this->route_{index} = writer_occurrence({literal(path)});",
                     f"        $this->parent_{index} = writer_occurrence({literal(base)});"])
        calls.append(f"        $this->save_{index}($graph, $selection, $statements, $tx, $parents);")
        methods.extend([f"    private function save_{index}({app['namespace']}\\{app['name']} $graph, InvoiceSaveSelection $selection,"
                        " SaveStatements $statements, DatabaseTransaction $tx, OwnedParentIds $parents): void {",
                        f"        $route = $this->route_{index};",
                        "        $mask = $selection->owned_mask($route->path);",
                        "        if ($mask === null) { return; }",
                        "        $rows vector<OwnedOneEdit> = [];",
                        f"        foreach ($graph->{collection} as $position => $parent) {{",
                        f"            $source = $parent->{field};",
                        "            if ($source === null) {",
                        f"                if ($parent->orm_has({literal(field)})) {{ throw new Exception('Explicit removal is unsupported at ' . $route->path); }}",
                        "                continue;", "            }",
                        f"            $parent->orm_check_write_id({literal(base + '.Id')});",
                        "            $owner = $parent->Id;",
                        f"            if ($owner === null) {{ $owner = $parents->get($this->parent_{index}->path, $position); }}",
                        f"            $rows[] = $this->bind_{target['name']}($source, $owner, $route, $mask, $tx);",
                        "            if (count($rows) === 500) {",
                        f"                save_owned_one_batch($statements, $this->parent_{index}, $route, $rows);",
                        "                $rows = [];", "            }", "        }",
                        f"        if (count($rows) > 0) {{ save_owned_one_batch($statements, $this->parent_{index}, $route, $rows); }}", "    }"])
        if target["name"] not in binders:
            binders[target["name"]] = bind_method(target, models)
    for collection, prop in app["properties"].items():
        if prop.get("type.list") and not prop.get("struct.weakref"):
            parent = models[scalar_type(prop)]
            supplied = " || ".join(f"$parent->{field} !== null" for field in parts.get(collection, []))
            methods.extend([f"    public function has_{collection}({parent['namespace']}\\{parent['name']} $parent): bool {{",
                            f"        return {supplied or 'false'};", "    }"])
    for code in binders.values():
        methods.extend(code)
    return "\n".join(["class OwnedOneRoutes {", *members, "    public function __construct() {", *init, "    }",
                      f"    public function save({app['namespace']}\\{app['name']} $graph, InvoiceSaveSelection $selection,"
                      " SaveStatements $statements, DatabaseTransaction $tx, OwnedParentIds $parents): void {", *calls, "    }", *methods, "}", ""])
