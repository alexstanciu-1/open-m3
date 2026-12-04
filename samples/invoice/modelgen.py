"""Generate the invoice application's complete source tree from the compiler input list."""
import json
from pathlib import Path
import sys

sample = Path(__file__).resolve().parent
sys.path.insert(0, str(sample.parents[1] / "reader"))
from generate import generate, storage_rows
from graph_models import graph_models
from save_selectors import catalog
from owned_projection import owned_adapters
from write_projection import writer_files


def configured_storage():
    layout = json.loads((sample / "writer-storage.json").read_bytes())["layout"]
    if layout not in ("legacy", "occurrence"):
        raise ValueError(f"Unknown writer storage layout: {layout}")
    return layout


def generate_invoice(reader, compiler, output, models, selectors, *, storage=None):
    sources, metadata = generate(reader, compiler, output, models, "php", include_support=False)
    rows = storage_rows(reader, metadata, mode="--writer-storage")
    identities = {row[1]: row[2] for row in rows}
    files = dict(graph_models(metadata, identities))
    fresh = (storage or configured_storage()) == "occurrence"
    if fresh:
        rows = storage_rows(reader, metadata, mode="--occurrence-storage")
    files.update(writer_files(metadata, rows, fresh=fresh))
    models_by_name = {m["name"]: m for m in metadata.values()}
    app, = [m for m in models_by_name.values() if m.get("orm.entry")]
    files["writer_records.phs"] += owned_adapters(app, models_by_name, fresh)
    files["write_fields.phs"] += catalog(compiler, selectors, metadata, fresh)
    for name, code in files.items():
        path = output / name
        path.write_text(code)
        sources.append(path)
    (output / "metadata.json").write_text(json.dumps(list(metadata.values()), ensure_ascii=False) + "\n")
    return sources


if __name__ == "__main__":
    reader, compiler, inputs, staging = map(Path, sys.argv[1:])
    paths = [Path(p) for p in json.loads(inputs.read_bytes())]
    models = [p for p in paths if p.suffix == ".model"]
    selectors = [p for p in paths if p.parent == Path("samples/invoice/src/selectors")]
    generate_invoice(reader, compiler, staging, models, selectors)
