"""Measure one clean billing model build with the OpenM3 model reader and Simple C++."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from csv_export import export_sources

sample = Path(__file__).resolve().parent
repo = sample.parents[1]
sys.path.insert(0, str(repo / "reader"))
from generate import generate, model_project, reflect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path, help="compiled OpenM3 model-reader")
parser.add_argument("compiler", type=Path, help="prepared Simple C++ checkout")
parser.add_argument("--jobs", type=int, default=10, help="Ninja jobs (default %(default)s)")
parser.add_argument("--output", type=Path, help="retain the build in a new directory for profiling")
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--model-only", action="store_true", help="measure just the model classes, omitting billing exports")
mode.add_argument("--workload", action="store_true", help="compile and run the offline billing workflow")
parser.add_argument("--reflection", action="store_true", help="also compile and export native reflection")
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
    entry = sample / "workload/main.phs" if args.workload else None
    sources, metadata = generate(args.reader.resolve(), compiler, generated, models, "php", reflection=args.reflection)
    if not args.model_only:
        sources.extend(export_sources(metadata, generated))
    if args.workload:
        for folder in ("billing", "tests"):
            for source in sorted((sample / folder).glob("*.phs")):
                sources.append(Path(shutil.copy(source, generated)))
    project = model_project(generated, sources, entry, reflection=args.reflection)
    if args.reflection:
        status = reflect(compiler, project, compiler / "build/clang/native-layout/facts.json", sources, generated, False)
        if status:
            sys.exit(status)
    generated_at = time.monotonic()
    subprocess.run(["php8.5", compiler / "compiler/main.php", "build", generated / "openm3.module.json",
                    compiler / "build/clang/native-layout/facts.json", work / "cpp", work / "native",
                    toolchain], check=True)
    linked_at = time.monotonic()
    subprocess.run([work / "native/program"], check=True)
    print(f"{len(models)} types, Ninja -j{args.jobs}, generation {generated_at-start:.2f} s, "
          f"compile and link {linked_at-generated_at:.2f} s, total {linked_at-start:.2f} s")
