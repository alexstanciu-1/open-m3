"""Generate invoice scalar binders and prepared writer records from the authored schema."""


def literal(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def scalar_type(prop):
    return prop.get("type", prop.get("type.name"))


def relation_kind(prop):
    storage = prop.get("storage", {})
    if storage.get("reference"):
        return "reference"
    if storage.get("oneToOne"):
        return "part"
    if prop.get("type.list"):
        return "list"
    return "scalar"


def source_value(key, prop):
    value = f"$source->{key}"
    kind = scalar_type(prop)
    if kind in ("string", "date"):
        return value
    if kind not in ("int", "integer", "uint32", "float"):
        raise ValueError(f"Unknown writer scalar {kind} at {key}")
    if prop.get("required"):
        return "(string)" + value
    converter = "invoice_decimal_text" if kind == "float" else "invoice_integer_text"
    return f"{converter}({value})"


def selected_field(slots, key, *, item):
    word, bit = divmod(slots[key], 16)
    return f"($selection->word({str(item).lower()}, {word}) & {1 << bit}) !== 0"


def bulk_item_binder(name, fields, slots, guard):
    """Emit selected Connector/C columns in SQL order, including their NULL indicators."""
    code = [f"    public static function bulk(PendingAuthoredItems $pending, vector<int> $owners, {name}ResolvedScalars $fields, InvoiceSaveSelection $selection): mysqli_batch {{",
            "        $batch = new mysqli_batch();",
            '        if (!$batch->add_ints($owners)) { throw new Exception("Invalid item owner batch"); }']
    for key, prop in fields.items():
        code.extend([f"        $bind_{key} = {selected_field(slots, key, item=True)};",
                     f"        $column_{key} vector<string> = [];"])
        if not prop.get("required"):
            code.append(f"        $null_{key} vector<int> = [];")
    code.extend(["        $start = count($pending->records) - count($owners);",
                 "        for ($i = 0; $i < count($owners); $i += 1) {",
                 "            $source = $pending->records[$start + $i];", "    " + guard])
    for key, prop in fields.items():
        cast = "(string)" if scalar_type(prop) in ("int", "integer", "uint32", "float") else ""
        code.extend([f"            if ($bind_{key}) {{", f"                $value_{key} = $source->{key};"])
        if prop.get("required"):
            code.append(f"                $column_{key}[] = {cast}$value_{key};")
        else:
            code.extend([f"                if ($value_{key} === null) {{",
                         f"                    resolved_text_binding($fields->{key}, null);",
                         f'                    $column_{key}[] = "";',
                         f"                    $null_{key}[] = $i;", "                } else {",
                         f"                    $column_{key}[] = {cast}$value_{key};", "                }"])
        code.append("            }")
    code.extend(["        }", "        $slot = 0;"])
    for key, prop in fields.items():
        code.extend([f"        if ($bind_{key}) {{", "            $slot += 1;",
                     f'            if (!$batch->add_strings($column_{key})) {{ throw new Exception("Invalid item column {key}"); }}'])
        if not prop.get("required"):
            code.extend([f"            foreach ($null_{key} as $row) {{",
                         f'                if (!$batch->set_null($slot, $row)) {{ throw new Exception("Invalid NULL row for {key}"); }}',
                         "            }"])
        code.append("        }")
    return [*code, "        return $batch;", "    }"]


def binders(namespace, invoice, models, owner):
    names = [invoice["name"], scalar_type(invoice["properties"]["Items"]),
             scalar_type(invoice["properties"]["DeliveryNote"]), scalar_type(invoice["properties"]["Customer"])]
    code = [f"use {namespace}\\{name} as Authored{name};" for name in names]
    for index, name in enumerate(names):
        owner_key = owner if index == 1 else None
        fields = {k: p for k, p in models[name]["properties"].items()
                  if k not in ("Id", owner_key) and scalar_type(p) not in models and relation_kind(p) == "scalar"}
        code.append(f"class {name}ResolvedScalars {{")
        code.extend(f"    public WriterField ${k};" for k in fields)
        code.append("    public function __construct(WriterOccurrence $occurrence) {")
        code.extend(f"        $this->{k} = $occurrence->fields[{literal(k)}];" for k in fields)
        code.extend(["    }", "}", f"class {name}WriteFields {{"])
        for k, prop in fields.items():
            nullable = "" if prop.get("required") else "?"
            code.append(f"    public {nullable}string ${k};")
        customer = name == scalar_type(invoice["properties"]["Customer"])
        names_sql = list(map(literal, fields))
        if not customer:
            names_sql.insert(0, "$key")
        columns = ", ".join(f"mysql_identifier({k})" for k in names_sql)
        slots = {key: i for i, key in enumerate(sorted(models[name]["properties"]))}
        root = name == invoice["name"]
        selection_arg = ", InvoiceSaveSelection $selection" if root else ""
        code.extend([f"    public static function columns({'' if customer else 'string $key'}): vector<string> {{",
                     f"        return [{columns}];", "    }",
                     f"    public function bind_fields({name}ResolvedScalars $fields, InvoiceInsertBatch $batch{selection_arg}): void {{"])
        for key in fields:
            bind = f"$batch->values[] = resolved_text_binding($fields->{key}, $this->{key});"
            if root:
                bind = f"if ({selected_field(slots, key, item=False)}) {{ {bind} }}"
            code.append("        " + bind)
        code.append("    }")
        if name == scalar_type(invoice["properties"]["Customer"]):
            code.extend(["    public static function create_fields(WriterOccurrence $route, SaveFieldMask $mask): vector<string> {",
                         "        $names vector<string> = [];"])
            for key in fields:
                word, bit = divmod(slots[key], 16)
                code.extend([f"        if (($mask->word({word}) & {1 << bit}) !== 0) {{",
                             f"            $names[] = {literal(key)};", "        } else {",
                             f"            resolved_text_binding($route->fields[{literal(key)}], null);", "        }"])
            code.extend(["        return $names;", "    }"])
        if root or owner_key:
            identity = "identity" if root else "owner_column"
            code.extend(["    public static function insert_columns(WriterOccurrence $occurrence, InvoiceSaveSelection $selection): vector<string> {",
                         f"        $columns vector<string> = [mysql_identifier($occurrence->{identity})];"])
            for key in fields:
                code.extend([f"        if ({selected_field(slots, key, item=not root)}) {{",
                             f"            $columns[] = mysql_identifier({literal(key)});",
                             "        } else {",
                             f"            resolved_text_binding($occurrence->fields[{literal(key)}], null);", "        }"])
            code.extend(["        return $columns;", "    }"])
        if owner_key:
            code.extend([f"    public static function expanded_insert_selection(InvoiceSaveSelection $selection, {name}ResolvedScalars $fields): ?InvoiceSaveSelection {{",
                         "        $words vector<int> = [];", "        $changed = false;"])
            for word in range((len(slots) + 15) // 16):
                code.append(f"        $bits = $selection->word(true, {word});")
                for key in fields:
                    slot_word, bit = divmod(slots[key], 16)
                    if slot_word == word:
                        code.append(f"        if ($fields->{key}->required) {{ $bits = $bits | {1 << bit}; }}")
                code.append(f"        if ($bits !== $selection->word(true, {word})) {{ $changed = true; }}")
                code.append("        $words[] = $bits;")
            code.extend(["        if (!$changed) { return null; }", "        return new InvoiceSaveSelection(false, [], $words, [], [], true);", "    }",
                         f"    public static function check_create_inputs(Authored{name} $source, InvoiceSaveSelection $selection, InvoiceSaveSelection $expanded): void {{"])
            for word in sorted({slots[key] // 16 for key in fields}):
                code.append(f"        $supplied = $source->orm_create_requested() ? $source->orm_bits({word}) : 0;")
                code.append(f"        $missing = $expanded->word(true, {word}) & ~($selection->word(true, {word}) | $supplied);")
                for key in fields:
                    slot_word, bit = divmod(slots[key], 16)
                    if slot_word == word:
                        code.append(f"        if (($missing & {1 << bit}) !== 0) {{ throw new Exception('Missing App.Invoices.Items.{key}'); }}")
            code.append("    }")
            location = "App.Invoices.Items." + owner_key
            guard = f"        if ((int)$source->{owner_key} !== 0) {{ throw new Exception('Expected an unassigned owner at {location}'); }}"
            declared_owner = owner_key in models[name]["properties"]
            if not declared_owner:
                guard = ""
            code.extend([f"    public static function check_owner(Authored{name} $source, int $owner): void {{",
                         f"        if ((int)$source->{owner_key} !== 0 && (int)$source->{owner_key} !== $owner) {{ throw new Exception('Incorrect owner at {location}'); }}" if declared_owner else "",
                         "    }", f"    public static function bind_authored(Authored{name} $source, {name}ResolvedScalars $fields, InvoiceInsertBatch $batch, InvoiceSaveSelection $selection): void {{", guard])
            for k, prop in fields.items():
                cast = "(string)" if scalar_type(prop) in ("int", "integer", "uint32", "float") else ""
                code.append(f"        if ({selected_field(slots, k, item=True)}) {{")
                if prop.get("required"):
                    code.append(f"            $batch->values[] = {cast}$source->{k};")
                else:
                    code.extend([f"            $value_{k} = $source->{k};", f"            if ($value_{k} === null) {{",
                                 f"                $batch->values[] = resolved_text_binding($fields->{k}, null);",
                                 "            } else {", f"                $batch->values[] = {cast}$value_{k};", "            }"])
                code.append("        }")
            code.append("    }")
            code.extend(bulk_item_binder(name, fields, slots, guard))
        code.append(f"    public function copy_fields(Authored{name} $source): void {{")
        if owner_key:
            code.append(guard)
        code.extend(f"        $this->{k} = {source_value(k, p)};" for k, p in fields.items())
        mask_args = ", SaveFieldMask $mask" if customer else ", InvoiceSaveSelection $selection, bool $item"
        code.extend(["    }", f"    public static function supplied(Authored{name} $source{mask_args}): hash<ItemFieldValue,string> {{",
                     "        $fields hash<ItemFieldValue,string> = [];"])
        for word in sorted({slots[key] // 16 for key in fields}):
            mask = f"$mask->word({word})" if customer else f"$selection->word($item, {word})"
            code.append(f"        $bits{word} = $source->orm_bits({word}) & {mask};")
        for k, prop in fields.items():
            word, bit = divmod(slots[k], 16)
            code.append(f"        if (($bits{word} & {1 << bit}) !== 0) {{ $fields[{literal(k)}] = new ItemFieldValue({source_value(k, prop)}); }}")
        code.extend(["        return $fields;", "    }", "}"])
    return "\n".join(code) + "\n"


def writer_files(metadata, rows, *, fresh=False):
    models = {m["name"]: m for m in metadata.values()}
    entry, = [m for m in models.values() if m.get("orm.entry")]
    invoice = models[scalar_type(entry["properties"]["Invoices"])]
    by_table = {m["storage"]["table"]: m for m in models.values() if m.get("storage", {}).get("table")}
    code = ["function writer_namespace(): string { return " + literal(entry["namespace"]) + "; }",
            "function writer_occurrence(string $path): WriterOccurrence {"]
    delete = ["function invoice_delete_schema(): Schema {", "    $schema = new Schema();"]
    tables = {}
    edges = set()
    owners = {r[0]: r[1] for r in rows}
    dependents = set()
    for path, table, _, owner, junction, _, reference, _ in rows:
        if path == entry["name"]:
            continue
        if reference or junction:
            dependents.add(table)
        if junction or owner:
            dependents.add(owners[path.rsplit(".", 1)[0]])
    for path, table, identity, owner, junction, target, reference, columns in sorted(rows, key=lambda r: r[0].count(".")):
        m = entry
        for key in path.split(".")[1:]:
            m = models[scalar_type(m["properties"][key])]
        cols = {col[0]: col for col in columns}
        pk = cols[identity]
        if pk[1] != "INT UNSIGNED":
            raise ValueError(f"Expected an integer primary key at {path}.{identity}")
        args = ", ".join(map(literal, (path, table, identity, owner, junction, target, reference, pk[5])))
        specs = []
        for key, prop in m["properties"].items():
            kind = relation_kind(prop)
            if kind == "scalar" and scalar_type(prop) in models:
                kind = "part"
            col = cols.get(key)
            required = bool(col and (col[7] or col[3]))
            sql = col[1] if col else ""
            values = (key, scalar_type(prop), sql, kind, str(int(required)))
            if any("|" in v or ";" in v for v in values):
                raise ValueError(f"Unsupported field descriptor at {path}.{key}")
            specs.append("|".join(values))
        has_children = ", true" if (fresh and table in dependents) else ""
        code.append(f"    if ($path === {literal(path)}) {{ return new WriterOccurrence({args}, {str(pk[4]).lower()}, {literal(';'.join(specs))}{has_children}); }}")
        if path == entry["name"] or (not fresh and table not in by_table):
            continue
        physical = [(table, m["name"])]
        if junction:
            physical.append((junction, path))
        for name, model in physical:
            if name in tables:
                continue
            tables[name] = f"$table_{len(tables)}"
            delete.append(f"    {tables[name]} = new SchemaTable({literal(model)}, []);")
            delete.append(f"    $schema->tables[{literal(name)}] = {tables[name]};")
        parent, key = path.rsplit(".", 1)
        if parent == entry["name"]:
            delete.append(f"    $schema->roots[{literal(key)}] = {literal(table)};")
            continue
        parent_table = owners[parent]
        relations = [(table, owner, parent_table, False)]
        if junction:
            relations = [(junction, owner, parent_table, False), (junction, target, table, False)]
            delete.append(f"    {tables[junction]}->pair_key = [{literal(owner)}, {literal(target)}];")
        elif reference:
            relations = [(parent_table, reference, table, True)]
        for child, column, parent_name, weak in relations:
            if (child, column) in edges:
                continue
            edges.add((child, column))
            delete.append(f"    $relation = new SchemaRelation({literal(path)}, {literal(parent_name)}, 'Id');")
            if weak:
                delete.append("    $relation->reference_only = true;")
            delete.append(f"    {tables[child]}->relations[{literal(column)}] = $relation;")
    code.extend(['    throw new Exception("Unknown writer occurrence $path");', "}"])
    delete.extend(["    return $schema;", "}"])
    entry_fields = ["function entry_supplied_fields(" + entry["namespace"] + "\\" + entry["name"] +
                    " $source, SaveFieldMask $mask): hash<ItemFieldValue,string> {",
                    "    $fields hash<ItemFieldValue,string> = [];"]
    for slot, (key, prop) in enumerate(sorted(entry["properties"].items())):
        if key == "Id" or scalar_type(prop) in models or relation_kind(prop) != "scalar":
            continue
        word, bit = divmod(slot, 16)
        entry_fields.extend([f"    if (($source->orm_bits({word}) & $mask->word({word}) & {1 << bit}) !== 0) {{",
                             f"        $fields[{literal(key)}] = new ItemFieldValue({source_value(key, prop)});", "    }"])
    entry_fields.extend(["    return $fields;", "}", ""])
    code.extend(entry_fields)
    item_route = entry["name"] + ".Invoices.Items"
    item_owner, = [row[3] for row in rows if row[0] == item_route]
    return {"writer_records.phs": "\n".join(code + delete) + "\n",
            "write_fields.phs": binders(entry["namespace"], invoice, models, item_owner)}
