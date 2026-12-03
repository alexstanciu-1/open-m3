"""Generate typed invoice writers directly from authored model definitions."""
import argparse
from pathlib import Path
import sys
import tempfile

sample = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path)
parser.add_argument("compiler", type=Path)
parser.add_argument("--models", type=Path, default=sample / "src/model")
parser.add_argument("--output", type=Path, default=sample / "generated")
parser.add_argument("--selectors", type=Path, default=sample / "src/selectors")
parser.add_argument("--storage", choices=("legacy", "occurrence"),
                    help="Match the writer to the intended schema or fresh occurrence DDL")
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
from modelgen import generate_invoice

with tempfile.TemporaryDirectory() as directory:
    sources = generate_invoice(args.reader, args.compiler, Path(directory), sorted(args.models.glob("*.model")),
                               sorted(args.selectors.glob("*.phs")), storage=args.storage)
    for source in sources:
        name, content = source.name, source.read_bytes()
        dest = args.output / name
        if args.check:
            if not dest.exists() or dest.read_bytes() != content:
                sys.exit(f"Regenerate {dest}")
        elif not dest.exists() or dest.read_bytes() != content:
            args.output.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
