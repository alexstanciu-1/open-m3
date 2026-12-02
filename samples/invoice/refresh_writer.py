"""Generate typed invoice writers directly from authored model definitions."""
import argparse
from pathlib import Path
import sys
import tempfile

sample = Path(__file__).resolve().parent
repo = sample.parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path)
parser.add_argument("compiler", type=Path)
parser.add_argument("--models", type=Path, default=sample / "src/model")
parser.add_argument("--output", type=Path, default=sample / "generated")
parser.add_argument("--selectors", type=Path, default=sample / "src/selectors")
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
sys.path.insert(0, str(repo / "reader"))
from generate import generate, storage_rows
from graph_models import graph_models
from write_projection import writer_files
from save_selectors import catalog

with tempfile.TemporaryDirectory() as directory:
    build = Path(directory)
    generated, metadata = generate(args.reader, args.compiler, build, sorted(args.models.glob("*.model")), "php")
    rows = storage_rows(args.reader, metadata)
    identities = {r[1]: r[2] for r in rows}
    files = {p.name: p.read_bytes() for p in generated if not p.name.startswith("openm3.")}
    files.update((name, text.encode()) for name, text in graph_models(metadata, identities))
    files.update((name, text.encode()) for name, text in writer_files(metadata, rows).items())
    files["write_fields.phs"] += catalog(args.compiler, args.selectors, metadata).encode()
    for name, content in files.items():
        dest = args.output / name
        if args.check:
            if not dest.exists() or dest.read_bytes() != content:
                sys.exit(f"Regenerate {dest}")
        elif not dest.exists() or dest.read_bytes() != content:
            args.output.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
