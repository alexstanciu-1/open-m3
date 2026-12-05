"""Generate the invoice application's complete source tree from the compiler input list."""
import json
from pathlib import Path
import sys

sample = Path(__file__).resolve().parent
sys.path.insert(0, str(sample.parents[1] / "reader"))
sys.path.insert(0, str(sample.parents[1] / "modules/orm/read/generator"))
from generate import generate, storage_rows
from graph_models import graph_models
from write.generator.save_selectors import catalog
from write.generator.owned_projection import owned_adapters
from write.generator.write_projection import writer_files


def configured_storage():
    layout = json.loads((sample / "writer-storage.json").read_bytes())["layout"]
    if layout not in ("legacy", "occurrence"):
        raise ValueError(f"Unknown writer storage layout: {layout}")
    return layout


def generate_invoice(reader, compiler, output, models, selectors, *, storage=None):
    sources, metadata = generate(reader, compiler, output, models, "php", include_support=False)
    layout = storage or configured_storage()
    fresh = layout == "occurrence"
    records = storage_rows(reader, metadata, mode="--application-storage", layout=layout)
    rows, occurrences, identities = [], [], {}
    for *row, (model, home, readable) in records:
        rows.append(row)
        if not readable:
            continue
        path, table, identity, owner, junction, target, reference, columns = row
        if "." in path and identities.setdefault(model, identity) != identity:
            raise ValueError(f"Inconsistent identity for {model} at {path}")
        occurrences.append(dict(path=path, model=model, home=home, table=table, identity=identity, owner=owner,
                                junction=junction, target=target, reference=reference, columns=columns))
    models_by_name = {m["name"]: m for m in metadata.values()}
    app, = [m for m in models_by_name.values() if m.get("orm.entry")]
    files = dict(graph_models(metadata, identities, by_model=True))
    files.update(writer_files(metadata, rows, fresh=fresh))
    files["writer_records.phs"] += owned_adapters(app, models_by_name, fresh)
    files["write_fields.phs"] += catalog(compiler, selectors, metadata, fresh)
    for name, code in files.items():
        path = output / name
        path.write_text(code)
        sources.append(path)
    schema = {"version": 1, "layout": layout, "models": list(metadata.values()), "occurrences": occurrences}
    (output / "metadata.json").write_text(json.dumps(schema, ensure_ascii=False) + "\n")
    return sources


if __name__ == "__main__":
    reader, compiler, inputs, staging = map(Path, sys.argv[1:])
    paths = [Path(p) for p in json.loads(inputs.read_bytes())]
    models = [p for p in paths if p.suffix == ".model"]
    selectors = [p for p in paths if p.parent == Path("samples/invoice/src/selectors")]
    generate_invoice(reader, compiler, staging, models, selectors)
