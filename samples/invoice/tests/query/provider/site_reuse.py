"""Count requests to the native invoice provider across retained compiler builds."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


REPO = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(REPO / "samples/invoice/bench"))
from fixture_manifest import fixture_manifest

TRACE = '''#!/usr/bin/env python3
import json
import os
import subprocess
import sys

with open(os.environ["OM3_TRACE"], "a") as log, subprocess.Popen(
    [os.environ["OM3_PROVIDER"]], stdin=subprocess.PIPE
) as child:
    for line in sys.stdin.buffer:
        request = json.loads(line)
        print(json.dumps([request["source"], request["op"], request.get("opening"),
                          [p["type"] for p in request.get("parameters", [])]]), file=log, flush=True)
        child.stdin.write(line)
        child.stdin.flush()
    child.stdin.close()
    sys.exit(child.wait())
'''


def verify(work, compiler, provider, resident):
    app = work / "invoice"
    out = work / "out"
    manifest = fixture_manifest(REPO)
    inputs = manifest["expression_providers"]["query"]["inputs"]
    for path in [*manifest["sources"], *inputs,
                 *(d["path"] + "/module.json" for d in manifest["dependencies"].values())]:
        (app / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / path, app / path)
    main = app / manifest["entry"]
    seed = 'function invoice_seed(): int { return 7; }\nreturn 0;\n'
    main.write_text(seed)
    paths = [f"lookup{i}.phs" for i in range(20)]
    for i, path in enumerate(paths):
        (app / path).write_text("\n".join(
            f'function lookup{i}_{j}(): string {{ $id = {"invoice_seed()" if (i, j) == (0, 0) else "7"}; '
            ' $rows = query { Invoices.{Number WHERE Id=$id} }; return $rows[0]->Number; }'
            for j in range(50)))
    manifest["sources"].extend(paths)
    (app / "module.json").write_text(json.dumps(manifest))
    tracer = work / "provider"
    tracer.write_text(TRACE + "# " + hashlib.sha256(provider.read_bytes()).hexdigest() + "\n")
    tracer.chmod(0o755)
    log = work / "requests"
    env = dict(os.environ, XDEBUG_MODE="off", OM3_TRACE=str(log), OM3_PROVIDER=str(provider),
               SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(tracer)}}))
    service = subprocess.Popen(
        ["php8.5", compiler / "compiler/tests/incremental_executable.php", app, out],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env) if resident else None

    def build(label, expected, bad_capture=False):
        log.write_text("")
        if service:
            service.stdin.write('"run"\n')
            service.stdin.flush()
            error = json.loads(service.stdout.readline()).get("error", "")
        else:
            result = subprocess.run(["php8.5", compiler / "compiler/main.php", "project", app,
                                     compiler / "build/clang/native-layout/facts.json", out],
                                    env=env, text=True, capture_output=True, timeout=180)
            error = result.stderr if result.returncode else ""
            assert not result.returncode or error, result
        entries = [json.loads(line) for line in log.read_text().splitlines()]
        actual = Counter((source, op) for source, op, _, _ in entries)
        want = Counter({("invoice/" + path, op): n for path, count in expected.items()
                        for op, n in [("source", 1), ("parse", count), ("generate", count)]})
        assert actual == want, (label, actual - want, want - actual, error[:500])
        if bad_capture:
            assert "Expected integer capture for id, got bool_t" in error, error
            opening = (app / paths[0]).read_bytes().index(b"query {") + len(b"query ")
            assert [at for _, op, at, _ in entries if op == "parse"] == [opening]
            assert [types for _, op, _, types in entries if op == "generate"] == [["bool_t"]]
        else:
            assert not error, error
        print(label, dict(Counter(op for _, op, _, _ in entries)), flush=True)

    try:
        all_sites = dict.fromkeys(paths, 50)
        build("cold", all_sites)
        with (app / paths[-1]).open("a") as f:
            f.write("\n// Comment edit\n")
        build("comment", {paths[-1]: 50})
        build("no-op", {})
        with (app / "samples/invoice/model/invoice.json").open("a") as f:
            f.write("\n")
        build("schema input", all_sites)
        with tracer.open("a") as f:
            f.write("# changed provider executable\n")
        build("provider executable", all_sites)
        build("final no-op", {})
        publication = (out / "manifest.json").read_bytes()
        main.write_text(seed.replace("int { return 7", "bool { return true"))
        build("cross-file boolean ID", {paths[0]: 1}, bad_capture=True)
        assert (out / "manifest.json").read_bytes() == publication
    finally:
        if service:
            service.stdin.close()
            service.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("provider", type=Path)
    parser.add_argument("--resident", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="om3-invoice-reuse-") as directory:
        verify(Path(directory), args.compiler.resolve(), args.provider.resolve(), args.resident)
