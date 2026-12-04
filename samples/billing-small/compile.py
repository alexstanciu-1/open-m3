"""Measure one clean billing model build with the OpenM3 model reader and Simple C++."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

sample = Path(__file__).resolve().parent
repo = sample.parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path, help="compiled OpenM3 model-reader")
parser.add_argument("compiler", type=Path, help="prepared Simple C++ checkout")
parser.add_argument("--jobs", type=int, default=4, help="Ninja jobs (default 4)")
parser.add_argument("--output", type=Path, help="retain the build in a new directory for profiling")
args = parser.parse_args()
compiler = args.compiler.resolve()
models = sorted((sample / "model").glob("*.model"))
with ExitStack() as cleanup:
    if args.output:
        work = args.output.resolve()
        work.mkdir(parents=True, exist_ok=False)
    else:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="billing-small-")))
    generated = work / "model"
    toolchain = work / "toolchain.json"
    toolchain.write_text(json.dumps({
        "cxx": "clang++", "jobs": args.jobs,
        "flags": ["-std=c++23", "-stdlib=libc++", "-O2", "-I", str(compiler / "runtime/generated/public")],
    }))
    start = time.monotonic()
    subprocess.run([sys.executable, "-B", repo / "reader/generate.py", args.reader.resolve(),
                    compiler, generated, *models], check=True)
    generated_at = time.monotonic()
    subprocess.run(["php8.5", compiler / "compiler/main.php", "build", generated / "openm3.module.json",
                    compiler / "build/clang/native-layout/facts.json", work / "cpp", work / "native",
                    toolchain], check=True)
    linked_at = time.monotonic()
    subprocess.run([work / "native/program"], check=True)
    print(f"{len(models)} types, Ninja -j{args.jobs}, generation {generated_at-start:.2f} s, "
          f"compile and link {linked_at-generated_at:.2f} s, total {linked_at-start:.2f} s")
