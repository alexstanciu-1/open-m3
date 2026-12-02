"""Generate one identity map and scalar decoder per stored application model."""


def execution_members(name, qualified, relations):
    code = [f"  public vector<{qualified}> $roots;"]
    targets = sorted({target for _, _, target, _ in relations if target != name})
    for target in targets:
        code.append(f"  private ?OpenM3Read_{target} $map_{target};")
    code += [f"  private function owner(int $index, OpenM3GraphStep $step, dynamic $row): {qualified} {{",
             "    if ($index !== 0) { return $this->objects[(int)$row[$step->owner]]; }",
             "    $owner = $this->load($row, 0, $step->layout);",
             "    $this->roots[] = $owner;", "    return $owner;", "  }",
             "  public override function consume(int $index, OpenM3GraphStep $step, dynamic $row): void {",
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
                         "        if (is_null($row[$action->offset])) { break; }"]
            reader = "$this"
            if target != name:
                reader = f"$read_{target}"
                code += [f"        {reader} = $this->map_{target};", f"        if ({reader} === null) {{",
                         f"          {reader} = new OpenM3Read_{target}();",
                         f"          $this->map_{target} = {reader};", "        }"]
            dest = f"$owner->{prop}" + ("[]" if many else "")
            code += [f"        {dest} = {reader}->load($row, $action->offset, $action->layout);", "        break;"]
        code += ['      default: throw new Exception("Invalid graph relationship slot");', "      }", "    }"]
    return code + ["  }"]


def graph_models(models, identities):
    kinds = {"int": "int", "integer": "int", "float": "float", "date": "string", "string": "string"}
    entry, = [m for m in models.values() if m.get("orm.entry")]
    roots = {p["type"] for p in entry["properties"].values() if p.get("type.list")}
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
        code = [f'class OpenM3Read_{name}{base} {{', f'  public hash<{qualified},int> $objects;']
        if name in roots:
            code.extend(execution_members(name, qualified, relations))
        code += [
                 f'  public function load(dynamic $row, int $offset, OpenM3GraphLayout $layout): {qualified} {{',
                 '    $id = (int)$row[$offset];',
                 f'    if (!hash_contains($this->objects, $id)) {{ $this->objects[$id] = new {qualified}(); }}',
                 '    $object = $this->objects[$id];', f'    $object->{identity} = $id;',
                 '    foreach ($layout->slots as $i => $slot) {', '      $cell = $row[$offset + $i + 1];',
                 '      if ($slot < 0) {', '        $slot = -1 - $slot;',
                 '        if (is_null($cell)) { throw new Exception("SQL NULL for required graph field"); }', '      }', '      switch ($slot) {']
        for slot, key, kind, required in fields:
            code.append(f'      case {slot}:')
            null = f'throw new Exception("SQL NULL for {name}.{key}");' if required else f'$object->{key} = null;'
            code += [f'        if (is_null($cell)) {{ {null} }}',
                     f'        else {{ $object->{key} = ({kind})$cell; }}', '        break;']
        code += ['      default: throw new Exception("Invalid graph field slot");', '      }', '    }', '    return $object;', '  }', '}']
        yield f"{name}.graph.phs", "\n".join(code) + "\n"
