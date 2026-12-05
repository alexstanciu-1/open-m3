"""Generate typed graph access for owned records and their nested collections."""
from .write_projection import literal, scalar_type, source_value


def owned_properties(app, models, fresh=False):
    for collection, prop in app["properties"].items():
        if not prop.get("type.list") or prop.get("struct.weakref"):
            continue
        parent = models[scalar_type(prop)]
        for field, edge in parent["properties"].items():
            target = models.get(scalar_type(edge))
            if target and not (edge.get("type.list") or edge.get("struct.weakref") or
                               (not fresh and edge.get("storage", {}).get("oneToOne"))):
                yield collection, parent, field, target


def bind_method(target, models, owner_match=False):
    """Emit the child value binding and deferred identity publication once per target type."""
    name = target["name"]
    binder = name + ("_by_owner" if owner_match else "")
    code = [f"    private function bind_{binder}({target['namespace']}\\{name} $source, int $owner, WriterOccurrence $route,"
            " SaveFieldMask $mask, DatabaseTransaction $tx): OwnedOneEdit {"]
    if owner_match:
        code.extend(["        $source->orm_check_id($route->path . '.Id');",
                     "        if ($source->orm_create_requested() && $source->Id !== null) { throw new Exception('Expected a new record at ' . $route->path); }"])
    else:
        code.append("        $source->orm_check_write_id($route->path . '.Id');")
    code.append("        $row = new OwnedOneEdit($owner, $source->Id);")
    if owner_match:
        code.extend(["        $row->match_owner = !$source->orm_create_requested();",
                     "        $row->require_existing = $source->orm_update_requested();"])
    for slot, (key, prop) in enumerate(sorted(target["properties"].items())):
        if key == "Id" or scalar_type(prop) in models or prop.get("type.list"):
            continue
        word, bit = divmod(slot, 16)
        supplied = f"$source->orm_has({literal(key)})"
        if not owner_match:
            supplied = f"($row->id === null || {supplied})"
        code.extend([f"        if (($mask->word({word}) & {1 << bit}) !== 0 && {supplied}) {{",
                            f"            $row->fields[{literal(key)}] = new ItemFieldValue({source_value(key, prop)});",
                            "        }"])
        if owner_match:
            code.extend([f"        if ($row->id === null && ($mask->word({word}) & {1 << bit}) !== 0 && !{supplied}) {{",
                         f"            $row->create_fields[{literal(key)}] = new ItemFieldValue({source_value(key, prop)});",
                         "        }"])
    return [*code, "        if ($row->id === null) {",
            "            if (!$source->orm_claim_insert()) { throw new Exception('Repeated owned record at ' . $route->path); }",
            "            $tx->on_finish(function(bool $commit) use ($source, $row): void {",
            "                if ($commit) { $source->orm_finish_insert($row->allocated); }",
            "                else { $source->orm_finish_insert(null); }", "            });", "        }",
            "        return $row;", "    }"]


def nested_lists(parent, models, path):
    """Emit owned lists in parent-before-child order, retaining the full occurrence path."""
    for field, edge in parent["properties"].items():
        target = models.get(scalar_type(edge))
        if not target or not edge.get("type.list") or edge.get("struct.weakref"):
            continue
        child = (*path, field)
        yield child, parent, field, target
        yield from nested_lists(target, models, child)


def nested_method(parent, field, target, slot, children):
    method = [f"    private function list_{slot}({parent['namespace']}\\{parent['name']} $source, OwnedOneEdit $parent,"
              " InvoiceSaveSelection $selection, OwnedCollectionWrites $writes, DatabaseTransaction $tx): void {",
              f"        $route = $this->list_{slot};", "        $mask = $selection->owned_mask($route->path);",
              "        if ($mask === null) { return; }",
              f"        $supplied = $source->orm_has({literal(field)});",
              f"        $state = $source->orm_relation_state({literal(field)});",
              "        $replace = hash_contains($writes->replace, $route->path);",
              '        if ($replace && !$supplied && $state === "filtered") { throw new Exception("Cannot replace filtered " . $route->path); }']
    delete = bool(parent["properties"][field].get("storage", {}).get("oneToMany"))
    pending = f" && !$source->orm_has_deletes_{field}()" if delete else ""
    method.extend([f'        if (count($source->{field}) === 0{pending} && !($replace && ($supplied || $state === "complete"))) {{ return; }}',
                   "        $edit = new OwnedListEdit($parent, $replace);",
                   "        $writes->add($route, $edit);"])
    if delete:
        method.extend([f"        if ($source->orm_has_deletes_{field}()) {{",
                       '            if ($replace) { throw new Exception("Explicit delete requires merge at " . $route->path); }',
                       f"            $removed = $source->orm_take_deletes_{field}();",
                       "            $edit->remove = $removed;",
                       "            $tx->on_finish(function(bool $commit) use ($source, $removed): void {",
                       f"                if (!$commit) {{ $source->orm_restore_deletes_{field}($removed); }}",
                       "            });", "        }"])
    method.extend([f"        foreach ($source->{field} as $child) {{",
                   f"            $row = $this->bind_{target['name']}($child, 0, $route, $mask, $tx);",
                   "            $edit->members[] = $row;"])
    method.extend(f"            $this->list_{index}($child, $row, $selection, $writes, $tx);" for index in children)
    return [*method, "        }", "    }"]


def owned_adapters(app, models, fresh=False):
    """Prepare physical routes once and compile typed graph access for each declared edge."""
    members, init, methods, calls = [], [], [], []
    parts = {}
    binders = {}
    singles = list(owned_properties(app, models, fresh))
    lists = {}
    if fresh:
        for collection, _, field, owner in singles:
            for path, parent, key, target in nested_lists(owner, models, (app["name"], collection, field)):
                lists[path] = (len(lists), parent, key, target)
    def children(path):
        return [spec[0] for child, spec in lists.items() if child[:-1] == path]

    for path, (slot, parent, key, target) in lists.items():
        members.append(f"    private WriterOccurrence $list_{slot};")
        init.append(f"        $this->list_{slot} = writer_occurrence({literal('.'.join(path))});")
        methods.extend(nested_method(parent, key, target, slot, children(path)))
        binders[target["name"]] = bind_method(target, models)
    list_arg = ", OwnedCollectionWrites $writes" if lists else ""
    writes_arg = ", $writes" if lists else ""
    path_names = ", ".join(literal(".".join(path)) for path in lists)
    methods.append(f"    public function collection_paths(): vector<string> {{ return [{path_names}]; }}")
    for index, (collection, parent, field, target) in enumerate(singles):
        owner_match = bool(parent["properties"][field].get("storage", {}).get("oneToOne"))
        binder = target["name"] + ("_by_owner" if owner_match else "")
        parts.setdefault(collection, []).append(field)
        path = f"{app['name']}.{collection}.{field}"
        base = f"{app['name']}.{collection}"
        members.extend([f"    private WriterOccurrence $route_{index};", f"    private WriterOccurrence $parent_{index};"])
        init.extend([f"        $this->route_{index} = writer_occurrence({literal(path)});",
                     f"        $this->parent_{index} = writer_occurrence({literal(base)});"])
        calls.append(f"        $this->save_{index}($graph, $selection, $statements, $tx, $parents{writes_arg});")
        methods.extend([f"    private function save_{index}({app['namespace']}\\{app['name']} $graph, InvoiceSaveSelection $selection,"
                        f" SaveStatements $statements, DatabaseTransaction $tx, OwnedParentIds $parents{list_arg}): void {{",
                        f"        $route = $this->route_{index};",
                        "        $mask = $selection->owned_mask($route->path);",
                        "        if ($mask === null) { return; }",
                        "        $rows vector<OwnedOneEdit> = [];",
                        f"        foreach ($graph->{collection} as $position => $parent) {{",
                        f"            $source = $parent->{field};",
                        f"            if ($source === null && (!$parent->orm_has({literal(field)}) || $parent->Id === null)) {{ continue; }}",
                        f"            $parent->orm_check_write_id({literal(base + '.Id')});",
                        "            $owner = $parent->Id;",
                        f"            if ($owner === null) {{ $owner = $parents->get($this->parent_{index}->path, $position); }}",
                        "            if ($source === null) {",
                        "                $rows[] = new OwnedOneEdit($owner, null, true);",
                        "            } else {",
                        f"                $row = $this->bind_{binder}($source, $owner, $route, $mask, $tx);",
                        "                $rows[] = $row;",
                        *(f"                $this->list_{slot}($source, $row, $selection, $writes, $tx);"
                          for slot in children(tuple(path.split(".")))),
                        "            }",
                        "            if (count($rows) === 500) {",
                        f"                save_owned_one_batch($statements, $this->parent_{index}, $route, $rows);",
                        "                $rows = [];", "            }", "        }",
                        f"        if (count($rows) > 0) {{ save_owned_one_batch($statements, $this->parent_{index}, $route, $rows); }}", "    }"])
        if binder not in binders:
            binders[binder] = bind_method(target, models, owner_match)
    for collection, prop in app["properties"].items():
        if prop.get("type.list") and not prop.get("struct.weakref"):
            parent = models[scalar_type(prop)]
            supplied = " || ".join(f"$parent->{field} !== null" for field in parts.get(collection, []))
            methods.extend([f"    public function has_{collection}({parent['namespace']}\\{parent['name']} $parent): bool {{",
                            f"        return {supplied or 'false'};", "    }"])
    for code in binders.values():
        methods.extend(code)
    if lists:
        calls = ["        $writes = new OwnedCollectionWrites();", "        $writes->replace = $replace;", *calls,
                 "        $writes->save($statements);"]
    return "\n".join(["class OwnedOneRoutes {", *members, "    public function __construct() {", *init, "    }",
                      f"    public function save({app['namespace']}\\{app['name']} $graph, InvoiceSaveSelection $selection,"
                      " SaveStatements $statements, DatabaseTransaction $tx, OwnedParentIds $parents, hash<bool,string> $replace): void {", *calls, "    }", *methods, "}", ""])
