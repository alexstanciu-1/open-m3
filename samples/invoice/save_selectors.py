"""Resolve compiler-parsed invoice save selectors against the authored writer model."""
import json
import re
import subprocess

from write_projection import scalar_type, relation_kind


def compile_selection(compiler, source, invoice, item, note, customer):
    tree = json.loads(subprocess.check_output(
        ["php8.5", compiler / "compiler/main.php", "parse", "php", source]))
    statements = tree["statements"]
    expr = statements[0].get("value", {}) if len(statements) == 1 else {}
    if expr.get("kind") != "field_selector" or expr["name"] != invoice["name"]:
        raise ValueError(f"{source}: expected return {invoice['name']}::{{...}};")
    models = {"": invoice, "Items": item}
    if note is not None:
        models["DeliveryNote"] = note
    if customer is not None:
        models["Customer"] = customer
    recipients = invoice["properties"].get("Recipients", {})
    junction = recipients.get("type.list") and recipients.get("storage", {}).get("manyToMany")
    if junction and customer is not None and scalar_type(recipients) == customer["name"]:
        models["Recipients"] = customer
    masks = {path: [0] * ((len(model["properties"]) + 15) // 16) for path, model in models.items()}
    nodes = []
    items = False
    note_text = False
    customer_id = False
    recipients_id = False
    owner = invoice["properties"]["Items"]["storage"]["oneToMany"]
    for field in expr["fields"]:
        parent = field["parent"]
        scope = nodes[parent] if parent >= 0 else ""
        name = field["name"]
        path = f"{scope}.{name}" if scope else name
        nodes.append(path)
        if customer is not None and path == "Customer.Id":
            customer_id = True
            continue
        if junction and path == "Recipients" and not field["explicit"]:
            continue
        if junction and path == "Recipients.Id":
            recipients_id = True
            continue
        if path in models and not field["explicit"]:
            items = items or path == "Items"
            continue
        model = models.get(scope)
        props = model["properties"] if model else {}
        scalars = [k for k, prop in props.items() if relation_kind(prop) == "scalar"]
        if model is None or name not in ["*", "Id", *scalars]:
            raise ValueError(f"{source}: unsupported save selection App.Invoices.{path}")
        keys = scalars if name == "*" else [name]
        slots = sorted(props)
        for key in keys:
            if key == "Id" or (scope == "Items" and key == owner):
                continue
            if scope == "DeliveryNote":
                if key != "Text":
                    raise ValueError(f"{source}: unsupported save selection App.Invoices.DeliveryNote.{key}")
                note_text = True
            else:
                word, bit = divmod(slots.index(key), 16)
                masks[scope][word] |= 1 << bit
    words = [masks[""], masks["Items"]]
    for path in ("Customer", "Recipients"):
        selected = masks.get(path, [])
        words.append(selected if any(selected) else [])
    flags = (items, note_text, customer_id, recipients_id)
    args = [*(str(mask) for mask in words), *(str(flag).lower() for flag in flags)]
    return f"new InvoiceSaveSelection(false, {', '.join(args)})"


def catalog(compiler, sources, metadata):
    models = {model["name"]: model for model in metadata.values()}
    app, = [model for model in models.values() if model.get("orm.entry")]
    invoice = models[scalar_type(app["properties"]["Invoices"])]
    item = models[scalar_type(invoice["properties"]["Items"])]
    relation = invoice["properties"].get("DeliveryNote", {})
    note = models[scalar_type(relation)] if relation_kind(relation) == "part" else None
    reference = invoice["properties"].get("Customer", {})
    customer = models[scalar_type(reference)] if relation_kind(reference) == "reference" else None
    code = ["class InvoiceSaveSelectors {",
            "    public readonly InvoiceSaveSelection $all;"]
    init = ["        $this->all = new InvoiceSaveSelection(true, [], [], [], [], true, true);"]
    for source in sorted(sources.glob("*.phs")):
        name = source.stem
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name == "all":
            raise ValueError(f"Invalid save selector name: {source}")
        code.append(f"    public readonly InvoiceSaveSelection ${name};")
        init.append(f"        $this->{name} = {compile_selection(compiler, source, invoice, item, note, customer)};")
    return "\n".join([*code, "    public function __construct() {", *init, "    }", "}", ""])
