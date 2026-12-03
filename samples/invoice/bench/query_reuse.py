"""Measure baseline and candidate one-ID reads on the same socket-only MariaDB instance."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile

from fixture_manifest import fixture_manifest
from temporary_db import temporary_db

here = Path(__file__).resolve().parent
repo = here.parents[2]
runtime = Path("modules/query/provider/runtime.phs")


def build_pair(work, compiler, provider, baseline, typed_provider):
    app = work / "app"
    cpp = work / "cpp"
    manifest = fixture_manifest(repo)
    inputs = manifest["expression_providers"]["query"]["inputs"]
    modules = [d["path"] + "/module.json" for d in manifest["dependencies"].values()]
    for path in set(manifest["sources"] + inputs + modules):
        (app / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo / path, app / path)
    (app / "module.json").write_text(json.dumps(manifest))
    shutil.copyfile(here / "query_reuse.phs", app / manifest["entry"])
    toolchain = work / "toolchain.json"
    toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
        "-std=c++23", "-stdlib=libc++", "-O1", "-I", str(compiler / "runtime/generated/public")]}))
    companions = []
    for name, source, executable in [("baseline", baseline, provider), ("candidate", repo / runtime, typed_provider or provider)]:
        env = dict(os.environ, SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(executable)}}))
        shutil.copyfile(source, app / runtime)
        subprocess.run(["php8.5", compiler / "compiler/main.php", "build", app,
                        compiler / "build/clang/native-layout/facts.json", cpp, work / "native", toolchain],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        shutil.copy2(work / "native/program", work / name)
        sources = json.loads((cpp / "manifest.json").read_text())["sources"]
        unit, = [unit for key, unit in sources.items() if key.endswith("#generated.phs")]
        companions.append((cpp / unit).read_bytes())
    if typed_provider:
        if b"stmt_read_one_int_string(" not in companions[1] or b"fetch_row(" in companions[1]:
            raise ValueError("Candidate companion did not use the typed decoder exclusively")
        if b"fetch_row(" not in companions[0]:
            raise ValueError("Baseline companion did not use dynamic rows")
    elif companions[0] != companions[1]:
        raise ValueError("The generated invoice query changed between builds")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("provider", type=Path)
    parser.add_argument("baseline_runtime", type=Path)
    parser.add_argument("--typed-provider", type=Path, help="compare result decoders with reuse in both builds")
    parser.add_argument("--pairs", type=int, default=12)
    parser.add_argument("--reads", type=int, default=2000)
    args = parser.parse_args()
    if args.typed_provider and args.baseline_runtime.read_bytes() != (repo / runtime).read_bytes():
        parser.error("Decoder comparisons must use identical statement and bind paths")
    if min(args.pairs, args.reads) < 1:
        parser.error("Counts must be positive")
    with tempfile.TemporaryDirectory(prefix="om3-query-reuse-") as directory:
        work = Path(directory)
        build_pair(work, args.compiler.resolve(), args.provider.resolve(), args.baseline_runtime.resolve(),
                   args.typed_provider.resolve() if args.typed_provider else None)
        times = {"baseline": [], "candidate": []}
        with temporary_db(work) as socket:
            cli = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"]
            print("MariaDB", subprocess.check_output(cli + ["-e", "SELECT VERSION()"], text=True).strip())
            subprocess.run(cli, input="CREATE DATABASE invoice_test; USE invoice_test; CREATE TABLE Invoices "
                           "(Id INT PRIMARY KEY, Number TEXT); INSERT INTO Invoices VALUES (7,'Seven'),(11,'Eleven');",
                           text=True, check=True)
            for pair in range(args.pairs):
                for name in (times if pair % 2 == 0 else reversed(times)):
                    output = subprocess.check_output([work / name, socket, str(args.reads)], text=True)
                    elapsed, prepares, executes, closes = map(int, output.split())
                    expected = args.reads if name == "baseline" and not args.typed_provider else 0
                    if (prepares, executes, closes) != (expected, args.reads, expected):
                        raise ValueError(f"{name} returned unexpected counters: {output}")
                    times[name].append(elapsed / args.reads)
        for name, samples in times.items():
            print(name, "us/read", samples, "median", statistics.median(samples))
        gains = [100 * (1 - new / old) for old, new in zip(times["baseline"], times["candidate"], strict=True)]
        print("Median paired latency reduction (%)", statistics.median(gains))


if __name__ == "__main__":
    main()
