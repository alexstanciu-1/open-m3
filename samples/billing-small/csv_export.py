"""Generate typed scalar CSV exports from the billing sample's OpenM3 metadata."""
import json


def export_sources(metadata, output):
    """Emit one scalar row formatter and one collection exporter per stored record type."""
    sources = []
    for model in metadata.values():
        if model.get("orm.entry"):
            continue
        name = model["name"]
        columns = {"Id": {"type": "int"}}
        for key, field in model["properties"].items():
            if field["type"] in ("string", "date", "int", "uint32", "float") and not field.get("type.list"):
                columns[key] = field
        header = json.dumps(",".join(columns) + "\r\n")
        code = [f"namespace {model['namespace']} {{", f"function csv_{name}_row({name} $row): string",
                "{", "\t$cells vector<string> = [];"]
        for key, field in columns.items():
            value = f"$row->{key}"
            optional = not field.get("required")
            indent = "\t"
            if optional:
                code.extend([f"\t$value_{key} = {value};", f"\tif ($value_{key} === null) {{",
                             '\t\t$cells[] = "";', "\t}", "\telse {"])
                value = f"$value_{key}"
                indent = "\t\t"
            cell = f"(string){value}"
            if field["type"] in ("string", "date"):
                cell = f"""'"' . str_replace('"', '""', {value}) . '"'"""
            code.append(f"{indent}$cells[] = {cell};")
            if optional:
                code.append("\t}")
        code.extend(['\treturn implode(",", $cells);', "}", "",
                     f"function csv_{name}(const vector<{name}> &$rows): string", "{",
                     f"\t$out = {header};", "\tforeach ($rows as $row) {",
                     f'\t\t$out .= csv_{name}_row($row) . "\\r\\n";', "\t}", "\treturn $out;", "}", "}"])
        target = output / f"{name}.csv.phs"
        target.write_text("\n".join(code) + "\n")
        sources.append(target)
    return sources
