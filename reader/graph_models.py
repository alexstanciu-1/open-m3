"""Generate one identity map and scalar decoder per stored application model."""


def map_for(root, target, indent):
    if target == root:
        return [], "$this"
    reader = f"$read_{target}"
    lines = [f"{reader} = $this->map_{target};", f"if ({reader} === null) {{",
             f"  {reader} = new OpenM3Read_{target}();", f"  $this->map_{target} = {reader};", "}"]
    return [indent + line for line in lines], reader


def execution_members(name, qualified, relations, nested, qualified_types):
    code = [f"  public vector<{qualified}> $roots;"]
    targets = sorted(({t for _, _, t, _ in relations} |
                      {t for refs in nested.values() for _, _, t in refs}) - {name})
    for target in targets:
        code.append(f"  private ?OpenM3Read_{target} $map_{target};")
    code += [f"  private function owner(int $index, OpenM3GraphStep $step, mysqli_cursor $row): {qualified} {{",
             "    if ($index !== 0) { return $this->objects[$row->get_int($step->owner)]; }",
             "    $owner = $this->load($row, 0, $step->layout);",
             "    $this->roots[] = $owner;", "    return $owner;", "  }",
             "  public override function consume(int $index, OpenM3GraphStep $step, mysqli_cursor $row): void {",
             "    $owner = $this->owner($index, $step, $row);"]
    if relations:
        code += ["    foreach ($step->actions as $action) {", "      switch ($action->edge) {"]
        for slot, prop, target, many in relations:
            code.append(f"      case {slot}:")
            if many:
                code += ["        if ($index === 0) {",
                         '          $state = "complete";',
                         '          if ($action->filtered) { $state = "filtered"; }',
                         f'          $owner->orm_load_relation("{prop}", $state);',
                         "          break;", "        }"]
            else:
                code += [f'        $owner->orm_load_relation("{prop}", "complete");',
                         "        if ($row->is_null($action->offset)) { break; }"]
            lines, reader = map_for(name, target, "        ")
            code.extend(lines)
            load = f"{reader}->load($row, $action->offset, $action->layout)"
            dest = f"$owner->{prop}" + ("[]" if many else "")
            if many and nested.get(target):
                code += [f"        $child_{prop} = {load};",
                         f"        $this->references_{target}($child_{prop}, $step, $row);",
                         f"        {dest} = $child_{prop};"]
            else:
                code.append(f"        {dest} = {load};")
            code.append("        break;")
        code += ['      default: throw new Exception("Invalid graph relationship slot");', "      }", "    }"]
    code.append("  }")
    for parent, refs in nested.items():
        code += [f"  private function references_{parent}({qualified_types[parent]} $owner, OpenM3GraphStep $step, mysqli_cursor $row): void {{",
                 "    foreach ($step->references as $ref) {", "      switch ($ref->edge) {"]
        for slot, prop, target in refs:
            code += [f"      case {slot}:", f'        $owner->orm_load_relation("{prop}", "complete");',
                     "        if ($row->is_null($ref->offset)) { break; }"]
            lines, reader = map_for(name, target, "        ")
            code.extend(lines)
            code += [f"        $owner->{prop} = {reader}->load($row, $ref->offset, $ref->layout);", "        break;"]
        code += ['      default: throw new Exception("Invalid nested reference slot");', "      }", "    }", "  }"]
    return code


def graph_models(models, identities):
    kinds = {"int": "int", "integer": "int", "uint32": "int", "float": "float", "date": "string", "string": "string"}
    entry, = [m for m in models.values() if m.get("orm.entry")]
    roots = {p["type"] for p in entry["properties"].values() if p.get("type.list")}
    by_type = {m["name"]: m for m in models.values()}
    qualified_types = {n: m["namespace"] + "\\" + n for n, m in by_type.items()}
    for model in models.values():
        table = model.get("storage", {}).get("table")
        if table not in identities:
            continue
        identity = identities[table]
        name = model["name"]
        qualified = model["namespace"] + "\\" + name
        properties = sorted(model["properties"].items())
        fields = [(slot, key, kinds[p["type"]], p.get("required", False))
                  for slot, (key, p) in enumerate(properties)
                  if p["type"] in kinds and not p.get("type.list") and key != identity]
        relations = [(slot, key, p["type"], p.get("type.list", False))
                     for slot, (key, p) in enumerate(properties) if p["type"] not in kinds]
        base = " extends OpenM3GraphExecution" if name in roots else ""
        code = [f'class OpenM3Read_{name}{base} {{', f'  public hash<{qualified},int> $objects;',
                '  public function __construct() {', '    $this->objects->reserve(16);', '  }']
        if name in roots:
            nested = {}
            for target in sorted({t for _, _, t, many in relations if many}):
                refs = [(slot, key, field["type"]) for slot, (key, field) in
                        enumerate(sorted(by_type[target]["properties"].items()))
                        if field["type"] in by_type and not field.get("type.list")]
                if refs:
                    nested[target] = refs
            code.extend(execution_members(name, qualified, relations, nested, qualified_types))
        code += [
                 f'  public function load(mysqli_cursor $row, int $offset, OpenM3GraphLayout $layout): {qualified} {{',
                 '    $id = $row->get_int($offset);',
                 '    $object = hash_get_or_null($this->objects, $id);',
                 '    if ($object === null) {',
                 f'      $object = new {qualified}();',
                 f'      $object->{identity} = $id;',
                 '      $object->orm_remember_id();',
                 '      $this->objects[$id] = $object;',
                 '    }',
                 '    foreach ($layout->slots as $i => $slot) {', '      $column = $offset + $i + 1;', '      $missing = $row->is_null($column);',
                 '      if ($slot < 0) {', '        $slot = -1 - $slot;',
                 '        if ($missing) { throw new Exception("SQL NULL for required graph field"); }', '      }', '      switch ($slot) {']
        for slot, key, kind, required in fields:
            code.append(f'      case {slot}:')
            cast = "(uint32)" if model["properties"][key]["type"] == "uint32" and required else ""
            null = f'throw new Exception("SQL NULL for {name}.{key}");' if required else f'$object->{key} = null;'
            code += [f'        if ($missing) {{ {null} }}',
                     f'        else {{ $object->{key} = {cast}$row->get_{kind}($column); }}', '        break;']
        code += ['      default: throw new Exception("Invalid graph field slot");', '      }', '    }', '    return $object;', '  }', '}']
        yield f"{name}.graph.phs", "\n".join(code) + "\n"
