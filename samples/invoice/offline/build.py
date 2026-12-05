"""Build the read-only schema preview from the invoice reader's reflection header."""
import argparse
import json
import shutil
from pathlib import Path
import subprocess

here = Path(__file__).resolve().parent
repo = here.parents[2]

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("compiler", type=Path)
parser.add_argument("generated", type=Path, help="directory containing PHP-flavor reflection.hpp")
parser.add_argument("output", type=Path)
args = parser.parse_args()
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
adapter = out / "reflected-models"
subprocess.run(["clang++", "-std=c++23", "-I", args.generated, here / "reflected_models.cpp",
                "-o", adapter], check=True)
factory = out / "reflected_models.phs"
factory.write_bytes(subprocess.check_output([adapter]))
sources = [here / "main.phs", *(repo / path for path in (
    "modules/model/definitions.phs", "modules/model/path_resolution.phs",
    "modules/orm/storage/schema.phs", "modules/orm/mariadb/ddl.phs"))]
for source in sources:
    shutil.copyfile(source, out / source.name)
project = out / "module.json"
project.write_text(json.dumps({"name": "schema_preview", "entry": "main.phs", "general_api": True,
                               "sources": [factory.name, *(source.name for source in sources)]}))
compiler = args.compiler.resolve()
bundle = out / "cpp"
subprocess.run(["php8.5", compiler / "compiler/main.php", "project", project,
                compiler / "build/clang/native-layout/facts.json", bundle], check=True)
manifest = json.loads((bundle / "manifest.json").read_bytes())
subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-I", compiler / "runtime/generated/public",
                *(bundle / unit for unit in manifest["translation_units"]), *manifest["link_inputs"],
                "-o", out / "schema-preview"], check=True)
