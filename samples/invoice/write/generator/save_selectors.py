"""Resolve compiler-parsed invoice save selectors against the authored writer model."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

from .write_projection import scalar_type, relation_kind, literal
from .owned_projection import owned_properties, nested_lists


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
        if target and (index in parents or model.get("orm.entry") and prop.get("type.list")):
            occurrences.add(path)
            continue
        if model and name == "Id":
            identities.add(scope)
            continue
        scalars = [k for k, p in props.items() if scalar_type(p) not in models and relation_kind(p) == "scalar"]
        if not model or (name != "*" and name not in scalars):
            raise ValueError(f"{source}: unsupported save selection {'.'.join(path)}")
        if name == "*":
            for key, candidate in props.items():
                if not candidate.get("type.list") and relation_kind(candidate) == "reference":
                    reference = (*scope, key)
                    occurrences.add(reference)
                    identities.add(reference)
            if not scalars:
                continue
        selected = masks.setdefault(scope, [0] * ((len(props) + 15) // 16))
        slots = sorted(props)
        for key in scalars if name == "*" else [name]:
            word, bit = divmod(slots.index(key), 16)
            selected[word] |= 1 << bit
    return occurrences, masks, identities


def compile_tree(tree, source, app, models, *, owned_masks=None, fresh=False):
    invoice = models[scalar_type(app["properties"]["Invoices"])]
    entry = (app["name"],)
    invoices, customers = (*entry, "Invoices"), (*entry, "Customers")
    prefix = {app["name"]: entry, invoice["name"]: invoices}.get(tree["root"])
    if prefix is None:
        raise ValueError(f"{source}: expected an {app['name']} or {invoice['name']} save selector")
    occurrences, masks, ids = resolve_fields(source, tree["nodes"], models, models[tree["root"]], prefix)
    items, note, reference, recipients = [(*invoices, key) for key in ("Items", "DeliveryNote", "Customer", "Recipients")]
    # The invoice adapter currently implements these occurrences. Never redirect an unknown path by target type.
    owned = {(*entry, collection, key) for collection, _, key, _ in owned_properties(app, models, fresh)}
    if fresh:
        for collection, _, field, record in owned_properties(app, models, fresh):
            owned.update(path for path, *_ in nested_lists(record, models, (*entry, collection, field)))
    for path in occurrences - owned - {entry, invoices, customers, items, note, reference, recipients}:
        raise ValueError(f"{source}: unsupported writer occurrence {'.'.join(path)}")
    if entry in ids:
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
    if prefix == entry and (invoices not in occurrences or customers in occurrences or entry in masks):
        args.append(str(invoices in occurrences).lower())
        if customers in occurrences:
            args.append(f"new SaveFieldMask(false, {masks.get(customers, [0])})")
        if entry in masks:
            if customers not in occurrences:
                args.append("null")
            args.append(f"new SaveFieldMask(false, {masks[entry]})")
    if owned_masks is not None:
        for path in sorted(owned & occurrences):
            owned_masks[".".join(path)] = masks.get(path, [])
    return f"new InvoiceSaveSelection(false, {', '.join(args)})"


def selector_input(source, directory, entry_name, index):
    """Expand entry-relative syntax before passing the whole catalog to the compiler."""
    expression = re.sub(r"/\*.*?\*/|//[^\n]*", " ", source.read_text(), flags=re.DOTALL)
    shorthand = re.fullmatch(
        r"\s*return\s+(?:(?P<type>[A-Za-z_]\w*)\s*::\s*)?(?P<fields>[\w\s.,{}*]+?)\s*;\s*", expression)
    if not shorthand or (shorthand["type"] and shorthand["fields"].lstrip().startswith("{")):
        return source
    fields = shorthand["fields"].strip()
    if not fields.startswith("{"):
        fields = "{" + fields + "}"
    path = directory / f"{index}-{source.name}"
    path.write_text(f"return {shorthand['type'] or entry_name}::{fields};")
    return path


def parse_catalog(compiler, paths, entry_name):
    records = []
    if paths:
        with tempfile.TemporaryDirectory() as work:
            inputs = [selector_input(p, Path(work), entry_name, i) for i, p in enumerate(paths)]
            result = subprocess.run(["php8.5", compiler / "compiler/main.php", "selector-tree", *inputs],
                                    capture_output=True)
        if not result.stdout:
            raise ValueError(result.stderr.decode())
        response = json.loads(result.stdout)
        if response["version"] != 1:
            raise ValueError("Unsupported selector catalog version")
        records = response["files"]
        if result.returncode:
            raise ValueError("\n".join(f"{path}: {d['message']}" for path, r in zip(paths, records, strict=True) for d in r["diagnostics"]))
    return records


def compile_selection(compiler, source, app, models):
    record, = parse_catalog(compiler, [source], app["name"])
    return compile_tree(record["tree"], source, app, models)


def catalog(compiler, sources, metadata, fresh=False):
    models = {model["name"]: model for model in metadata.values()}
    app, = [model for model in models.values() if model.get("orm.entry")]
    code = ["class InvoiceSaveSelectors {",
            "    public readonly InvoiceSaveSelection $all;"]
    init = ["        $this->all = new InvoiceSaveSelection(true, [], [], [], [], true, true);"]
    paths = sorted(sources.glob("*.phs") if hasattr(sources, "glob") else sources)
    records = parse_catalog(compiler, paths, app["name"])
    for source, record in zip(paths, records, strict=True):
        name = source.stem
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name == "all":
            raise ValueError(f"Invalid save selector name: {source}")
        code.append(f"    public readonly InvoiceSaveSelection ${name};")
        owned_masks = {}
        value = compile_tree(record["tree"], source, app, models, owned_masks=owned_masks, fresh=fresh)
        init.append(f"        $this->{name} = {value};")
        for path, words in owned_masks.items():
            init.append(f"        $this->{name}->set_owned_mask({literal(path)}, {words});")
    return "\n".join([*code, "    public function __construct() {", *init, "    }", "}", ""])
