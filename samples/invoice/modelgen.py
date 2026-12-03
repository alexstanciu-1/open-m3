"""Generate the invoice application's complete source tree from the compiler input list."""
import json
from pathlib import Path
import sys

sample = Path(__file__).resolve().parent
sys.path.insert(0, str(sample.parents[1] / "reader"))
from generate import generate, storage_rows
from graph_models import graph_models
from save_selectors import catalog
from write_projection import writer_files


def generate_invoice(reader, compiler, output, models, selectors):
    sources, metadata = generate(reader, compiler, output, models, "php", include_support=False)
    rows = storage_rows(reader, metadata)
    identities = {row[1]: row[2] for row in rows}
    files = dict(graph_models(metadata, identities))
    files.update(writer_files(metadata, rows))
    files["write_fields.phs"] += catalog(compiler, selectors, metadata)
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
