"""Build the Simple C++ model reader using the process-enabled Linux runtime."""
import argparse
import hashlib
import shlex
import json
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / "tools"))
from tool_project import tool_project

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("simplecpp", type=Path, help="prepared v0.2 compiler checkout")
parser.add_argument("output", type=Path, help="build directory")
args = parser.parse_args()
scpp = args.simplecpp.resolve()
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
toolchain = out / "toolchain.json"
toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
    "-std=c++23", "-stdlib=libc++", "-O2", "-I", str(scpp / "runtime/generated/public")]}))
project = tool_project(repo / "reader.module.json", out / "project")
subprocess.run(["php8.5", scpp / "compiler/main.php", "build", project,
                scpp / "build/clang/native-layout/facts.json", out / "generated", out / "native", toolchain], check=True)
with tempfile.TemporaryDirectory(dir=out) as staging:
    binary = Path(staging) / "model-reader"
    shutil.copy2(out / "native/program", binary)
    binary.replace(out / "model-reader")
    launcher = Path(staging) / "openm3-modelgen"
    command = shlex.join(["python3", "-B", "samples/invoice/modelgen.py", str(out / "model-reader"), str(scpp)])
    with (out / "model-reader").open("rb") as binary_file:
        digest = hashlib.file_digest(binary_file, "sha256").hexdigest()
    launcher.write_text(f'#!/bin/sh\n# model-reader {digest}\nexec {command} "$@"\n')
    launcher.chmod(0o755)
    launcher.replace(out / launcher.name)
