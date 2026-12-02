"""Regenerate the invoice writer inputs from the authored models and compiler reflection."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sample = Path(__file__).resolve().parent
repo = sample.parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path)
parser.add_argument("compiler", type=Path)
parser.add_argument("--models", type=Path, default=sample / "src/model")
parser.add_argument("--output", type=Path, default=sample / "generated")
parser.add_argument("--check", action="store_true")
args = parser.parse_args()
with tempfile.TemporaryDirectory() as directory:
    build = Path(directory)
    subprocess.run([sys.executable, repo / "reader/generate.py", args.reader, args.compiler,
                    build, "--storage", *sorted(args.models.glob("*.model"))], check=True)
    adapter = build / "export-models"
    subprocess.run(["clang++", "-std=c++23", "-I", build, sample / "offline/reflected_models.cpp",
                    "-o", adapter], check=True)
    files = {p: (build / p).read_bytes() for p in json.loads(
        (build / "openm3.module.json").read_bytes())["sources"] if p not in {"openm3.entry.phs", "openm3.app_root.phs", "openm3.attributes.phs"}}
    files.update((p.name, p.read_bytes()) for p in build.glob("*.graph.phs"))
    files["reflected_models.phs"] = subprocess.check_output([adapter])
    files["write_fields.phs"] = subprocess.check_output([adapter, "--write-fields"])
    for name, content in files.items():
        dest = args.output / name
        if args.check:
            if not dest.exists() or dest.read_bytes() != content:
                sys.exit(f"Regenerate {dest}")
        elif not dest.exists() or dest.read_bytes() != content:
            args.output.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(content)
