"""Generate one identity map and scalar decoder per stored application model."""


def map_for(root, target, indent):
    if target == root:
        return [], "$this"
    reader = f"$read_{target}"
    lines = [f"{reader} = $this->map_{target};", f"if ({reader} === null) {{",
             f"  {reader} = new OpenM3Read_{target}();", f"  $this->map_{target} = {reader};", "}"]
    return [indent + line for line in lines], reader


def model_relations(model, types):
    return [(slot, key, field["type"], field.get("type.list", False))
            for slot, (key, field) in enumerate(sorted(model["properties"].items()))
            if field["type"] in types]


def execution_members(name, models, qualified):
    """Emit typed attachment operations once per reachable collection owner."""
    owners = {}
    pending = [name]
    while pending:
        parent = pending.pop()
        if parent in owners:
            continue
        owners[parent] = model_relations(models[parent], models)
        pending.extend(target for _, _, target, many in owners[parent] if many)

    code = [f"  public vector<{qualified[name]}> $roots;"]
    targets = {target for relations in owners.values() for _, _, target, _ in relations}
    for target in sorted(targets - {name}):
        code.append(f"  private ?OpenM3Read_{target} $map_{target};")
    code += [f"  private function owner(int $index, OpenM3GraphStep $step, mysqli_cursor $row): {qualified[name]} {{",
             "    if ($index !== 0) { return $this->objects[$row->get_int($step->owner)]; }",
             "    $owner = $this->load($row, 0, $step->layout);", "    $this->roots[] = $owner;",
             "    return $owner;", "  }"]
    code.append("  public override function consume(int $index, OpenM3GraphStep $step, mysqli_cursor $row): void {")
    for parent, relations in owners.items():
        if parent == name or not any(many for _, _, _, many in relations):
            continue
        code += [f'    if ($step->producer > 0 && $step->owner_model === "{parent}") {{',
                 f"      $map = $this->map_{parent};",
                 '      if ($map === null) { throw new Exception("Missing collection owner map"); }',
                 f"      $this->apply_{parent}($map->objects[$row->get_int($step->owner)], $step->actions, $step, $row);",
                 "      return;", "    }"]
    code.append("    $owner = $this->owner($index, $step, $row);")
    if owners[name]:
        code.append(f"    $this->apply_{name}($owner, $step->actions, $step, $row);")
    code.append("  }")
    for parent, relations in owners.items():
        if not relations:
            continue
        code += [f"  private function apply_{parent}({qualified[parent]} $owner, const vector<OpenM3GraphAction> &$actions,"
                 " OpenM3GraphStep $step, mysqli_cursor $row): void {",
                 "    foreach ($actions as $action) {", "      switch ($action->edge) {"]
        for slot, prop, target, many in relations:
            code.append(f"      case {slot}:")
            if many:
                code += ["        if ($action->offset < 0) {", '          $state = "complete";',
                         '          if ($action->filtered) { $state = "filtered"; }',
                         f'          $owner->orm_load_relation("{prop}", $state);', "          break;", "        }"]
            else:
                code += [f'        $owner->orm_load_relation("{prop}", "complete");',
                         "        if ($row->is_null($action->offset)) { break; }"]
            lines, reader = map_for(name, target, "        ")
            code.extend(lines)
            load = f"{reader}->load($row, $action->offset, $action->layout)"
            dest = f"$owner->{prop}" + ("[]" if many else "")
            if many and owners[target]:
                code += [f"        $child_{prop} = {load};", f"        {dest} = $child_{prop};",
                         f"        $this->apply_{target}($child_{prop}, $step->references, $step, $row);"]
            else:
                code.append(f"        {dest} = {load};")
            code.append("        break;")
        code += ['      default: throw new Exception("Invalid graph relationship slot");', "      }", "    }", "  }"]
    code += ["  public override function consume_root(OpenM3GraphStep $step, dynamic $row): void {",
             "    $owner = $this->load_text($row, 0, $step->layout);", "    $this->roots[] = $owner;"]
    if owners[name]:
        code += ["    foreach ($step->actions as $action) {", "      switch ($action->edge) {"]
        for slot, prop, target, many in owners[name]:
            code.append(f"      case {slot}:")
            if many:
                code.append(f'        $owner->orm_load_relation("{prop}", $action->filtered ? "filtered" : "complete");')
            else:
                code += [f'        $owner->orm_load_relation("{prop}", "complete");',
                         "        if (is_null($row[$action->offset])) { break; }"]
                lines, reader = map_for(name, target, "        ")
                code.extend(lines)
                code.append(f"        $owner->{prop} = {reader}->load_text($row, $action->offset, $action->layout);")
            code.append("        break;")
        code += ['      default: throw new Exception("Invalid graph relationship slot");', "      }", "    }"]
    code.append("  }")
    return code


def graph_models(models, identities):
    kinds = {"int": "int", "integer": "int", "uint32": "int", "float": "float", "date": "string", "string": "string"}
    entry, = [m for m in models.values() if m.get("orm.entry")]
    roots = {p["type"] for p in entry["properties"].values() if p.get("type.list")}
    by_type = {m["name"]: m for m in models.values()}
    qualified_types = {n: m["namespace"] + "\\" + n for n, m in by_type.items()}
    direct_models = roots | {target for root in roots for _, _, target, many in model_relations(by_type[root], by_type)
                             if not many}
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
        base = " extends OpenM3GraphExecution" if name in roots else ""
        code = [f'class OpenM3Read_{name}{base} {{', f'  public hash<{qualified},int> $objects;',
                '  public function __construct() {', '    $this->objects->reserve(16);', '  }']
        if name in roots:
            code.extend(execution_members(name, by_type, qualified_types))
        for text in (False, True) if name in direct_models else (False,):
            method = "load_text" if text else "load"
            row_type = "dynamic" if text else "mysqli_cursor"
            read_id = "(int)$row[$offset]" if text else "$row->get_int($offset)"
            missing = "is_null($row[$column])" if text else "$row->is_null($column)"
            code += [
                     f'  public function {method}({row_type} $row, int $offset, OpenM3GraphLayout $layout): {qualified} {{',
                     f'    $id = {read_id};',
                     '    $object = hash_get_or_null($this->objects, $id);',
                     '    if ($object === null) {',
                     f'      $object = new {qualified}();',
                     f'      $object->{identity} = $id;',
                     '      $object->orm_remember_id();',
                     '      $this->objects[$id] = $object;',
                     '    }',
                     '    foreach ($layout->slots as $i => $slot) {', '      $column = $offset + $i + 1;', f'      $missing = {missing};',
                     '      if ($slot < 0) {', '        $slot = -1 - $slot;',
                     '        if ($missing) { throw new Exception("SQL NULL for required graph field"); }', '      }', '      switch ($slot) {']
            for slot, key, kind, required in fields:
                code.append(f'      case {slot}:')
                cast = "(uint32)" if model["properties"][key]["type"] == "uint32" and required else ""
                null = f'throw new Exception("SQL NULL for {name}.{key}");' if required else f'$object->{key} = null;'
                read = f"({kind})$row[$column]" if text else f"$row->get_{kind}($column)"
                code += [f'        if ($missing) {{ {null} }}',
                         f'        else {{ $object->{key} = {cast}{read}; }}', '        break;']
            code += ['      default: throw new Exception("Invalid graph field slot");', '      }', '    }', '    return $object;', '  }']
        code.append("}")
        yield f"{name}.graph.phs", "\n".join(code) + "\n"
