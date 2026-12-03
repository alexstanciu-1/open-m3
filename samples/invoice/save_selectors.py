"""Resolve compiler-parsed invoice save selectors against the authored writer model."""
import json
import re
import subprocess

from write_projection import scalar_type, relation_kind


def resolve_fields(source, fields, models, root, prefix):
    """Walk the selector AST through declared properties and retain distinct occurrence masks."""
    nodes = []
    masks, identities, occurrences = {}, set(), {prefix}
    parents = {field["parent"] for field in fields}
    for index, field in enumerate(fields):
        parent = field["parent"]
        scope, model = nodes[parent] if parent >= 0 else (prefix, root)
        name = field["name"]
        path = (*scope, name)
        props = model["properties"] if model else {}
        prop = props.get(name, {})
        target = models.get(scalar_type(prop))
        nodes.append((path, target))
        if target and index in parents:
            occurrences.add(path)
            continue
        if model and name == "Id":
            identities.add(scope)
            continue
        scalars = [k for k, p in props.items() if scalar_type(p) not in models and relation_kind(p) == "scalar"]
        if not model or (name != "*" and name not in scalars):
            raise ValueError(f"{source}: unsupported save selection {'.'.join(path)}")
        selected = masks.setdefault(scope, [0] * ((len(props) + 15) // 16))
        slots = sorted(props)
        for key in scalars if name == "*" else [name]:
            word, bit = divmod(slots.index(key), 16)
            selected[word] |= 1 << bit
    return occurrences, masks, identities


def compile_tree(tree, source, app, models):
    invoice = models[scalar_type(app["properties"]["Invoices"])]
    entry = (app["name"],)
    invoices, customers = (*entry, "Invoices"), (*entry, "Customers")
    prefix = {app["name"]: entry, invoice["name"]: invoices}.get(tree["root"])
    if prefix is None:
        raise ValueError(f"{source}: expected an {app['name']} or {invoice['name']} save selector")
    occurrences, masks, ids = resolve_fields(source, tree["nodes"], models, models[tree["root"]], prefix)
    items, note, reference, recipients = [(*invoices, key) for key in ("Items", "DeliveryNote", "Customer", "Recipients")]
    # The invoice adapter currently implements these occurrences. Never redirect an unknown path by target type.
    for path in occurrences - {entry, invoices, customers, items, note, reference, recipients}:
        raise ValueError(f"{source}: unsupported writer occurrence {'.'.join(path)}")
    if entry in masks or entry in ids:
        raise ValueError(f"{source}: select a declared collection on {app['name']}")
    item = models[scalar_type(invoice["properties"]["Items"])]
    owner = invoice["properties"]["Items"]["storage"]["oneToMany"]
    invoice_words = masks.get(invoices, [0] * ((len(invoice["properties"]) + 15) // 16))
    item_words = masks.get(items, [0] * ((len(item["properties"]) + 15) // 16))
    word, bit = divmod(sorted(item["properties"]).index(owner), 16)
    item_words[word] &= ~(1 << bit)
    note_text = False
    if note in masks:
        note_model = models[scalar_type(invoice["properties"]["DeliveryNote"])]
        for slot, key in enumerate(sorted(note_model["properties"])):
            if masks[note][slot // 16] & (1 << (slot % 16)):
                if key != "Text":
                    raise ValueError(f"{source}: unsupported save selection {'.'.join(note)}.{key}")
                note_text = True
    words = [invoice_words, item_words, masks.get(reference, []), masks.get(recipients, [])]
    flags = (items in occurrences, note_text, reference in ids, recipients in ids)
    args = [*(str(mask) for mask in words), *(str(flag).lower() for flag in flags)]
    if prefix == entry and (invoices not in occurrences or customers in occurrences):
        args.append(str(invoices in occurrences).lower())
        if customers in occurrences:
            args.append(f"new SaveFieldMask(false, {masks.get(customers, [0])})")
    return f"new InvoiceSaveSelection(false, {', '.join(args)})"


def parse_catalog(compiler, paths):
    records = []
    if paths:
        result = subprocess.run(["php8.5", compiler / "compiler/main.php", "selector-tree", *paths],
                                capture_output=True)
        if not result.stdout:
            raise ValueError(result.stderr.decode())
        response = json.loads(result.stdout)
        if response["version"] != 1:
            raise ValueError("Unsupported selector catalog version")
        records = response["files"]
        if result.returncode:
            raise ValueError("\n".join(f"{r['path']}: {d['message']}" for r in records for d in r["diagnostics"]))
    return records


def compile_selection(compiler, source, app, models):
    record, = parse_catalog(compiler, [source])
    return compile_tree(record["tree"], source, app, models)


def catalog(compiler, sources, metadata):
    models = {model["name"]: model for model in metadata.values()}
    app, = [model for model in models.values() if model.get("orm.entry")]
    code = ["class InvoiceSaveSelectors {",
            "    public readonly InvoiceSaveSelection $all;"]
    init = ["        $this->all = new InvoiceSaveSelection(true, [], [], [], [], true, true);"]
    paths = sorted(sources.glob("*.phs") if hasattr(sources, "glob") else sources)
    records = parse_catalog(compiler, paths)
    for source, record in zip(paths, records, strict=True):
        name = source.stem
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name == "all":
            raise ValueError(f"Invalid save selector name: {source}")
        code.append(f"    public readonly InvoiceSaveSelection ${name};")
        init.append(f"        $this->{name} = {compile_tree(record['tree'], source, app, models)};")
    return "\n".join([*code, "    public function __construct() {", *init, "    }", "}", ""])
