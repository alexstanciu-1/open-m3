"""Resolve compiler-parsed invoice save selectors against the authored writer model."""
import json
import re
import subprocess

from write_projection import scalar_type, relation_kind


def compile_selection(compiler, source, invoice, item):
    tree = json.loads(subprocess.check_output(
        ["php8.5", compiler / "compiler/main.php", "parse", "php", source]))
    statements = tree["statements"]
    expr = statements[0].get("value", {}) if len(statements) == 1 else {}
    if expr.get("kind") != "field_selector" or expr["name"] != invoice["name"]:
        raise ValueError(f"{source}: expected return {invoice['name']}::{{...}};")
    masks = []
    for model in (invoice, item):
        masks.append([0] * ((len(model["properties"]) + 15) // 16))
    nodes = []
    items = False
    for field in expr["fields"]:
        parent = field["parent"]
        path = (nodes[parent] + "." if parent >= 0 else "") + field["name"]
        nodes.append(path)
        nested = parent >= 0 and nodes[parent] == "Items"
        name = field["name"]
        if path == "Items" and not field["explicit"]:
            items = True
            continue
        model = item if nested else invoice
        props = model["properties"]
        owner = invoice["properties"]["Items"]["storage"]["oneToMany"]
        scalars = [k for k, prop in props.items() if relation_kind(prop) == "scalar"]
        if (parent >= 0 and not nested) or name not in ["*", "Id", *scalars]:
            raise ValueError(f"{source}: unsupported save selection App.Invoices.{path}")
        keys = scalars if name == "*" else [name]
        slots = sorted(props)
        for key in keys:
            if key == "Id" or (nested and key == owner):
                continue
            word, bit = divmod(slots.index(key), 16)
            masks[int(nested)][word] |= 1 << bit
    return f"new InvoiceSaveSelection(false, {masks[0]}, {masks[1]}, {str(items).lower()})"


def catalog(compiler, sources, metadata):
    models = {model["name"]: model for model in metadata.values()}
    app, = [model for model in models.values() if model.get("orm.entry")]
    invoice = models[scalar_type(app["properties"]["Invoices"])]
    item = models[scalar_type(invoice["properties"]["Items"])]
    code = ["class InvoiceSaveSelectors {",
            "    public readonly InvoiceSaveSelection $all;"]
    init = ["        $this->all = new InvoiceSaveSelection(true, [], [], true);"]
    for source in sorted(sources.glob("*.phs")):
        name = source.stem
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name == "all":
            raise ValueError(f"Invalid save selector name: {source}")
        code.append(f"    public readonly InvoiceSaveSelection ${name};")
        init.append(f"        $this->{name} = {compile_selection(compiler, source, invoice, item)};")
    return "\n".join([*code, "    public function __construct() {", *init, "    }", "}", ""])
