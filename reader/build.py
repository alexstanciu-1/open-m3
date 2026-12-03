"""Build the Simple C++ model reader using the process-enabled Linux runtime."""
import argparse
import json
from pathlib import Path
import subprocess
import shutil
import tempfile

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
subprocess.run(["php8.5", scpp / "compiler/main.php", "build", Path(__file__).resolve().parents[1] / "reader.module.json",
                scpp / "build/clang/native-layout/facts.json", out / "generated", out / "native", toolchain], check=True)
with tempfile.TemporaryDirectory(dir=out) as staging:
    binary = Path(staging) / "model-reader"
    shutil.copy2(out / "native/program", binary)
    binary.replace(out / "model-reader")
