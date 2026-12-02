"""Check the real invoice expression provider and compile and run its MariaDB callers."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sample = here.parents[2]
repo = sample.parents[1]
sys.path.insert(0, str(sample / "bench"))
from temporary_db import temporary_db


def protocol(provider, app):
    with subprocess.Popen([provider], cwd=app, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, encoding="utf-8") as process:
        sequence = 0

        def request(op, source, **fields):
            nonlocal sequence
            sequence += 1
            process.stdin.write(json.dumps(dict(version=1, id=sequence, op=op, source=source, **fields)) + "\n")
            process.stdin.flush()
            reply = json.loads(process.stdout.readline())
            assert (reply["id"], reply["version"]) == (sequence, 1), reply
            return reply

        for flavor, capture, root in [("php", "$needle", ""), ("js", "needle", "ROOT ")]:
            expr = "{ " + root + "Invoices.{Number WHERE Id=" + capture + " OR Id=" + capture + "} }"
            text = "// é\r\nreturn query " + expr + "; after();"
            raw = text.encode()
            request("source", flavor, text=text, flavor=flavor)
            reply = request("parse", flavor, opening=raw.index(b"{"))
            assert reply["end"] == raw.index(b";") and reply["captures"] == [
                raw.index(capture.encode()), raw.rindex(capture.encode())], reply
            expected = None if root else "Invoices"
            assert reply["root_type"] == r"Omi\OpenM3\InvoiceProject\App" and reply["result_property"] == expected
            params = [dict(name="leftId", capture="needle", type="int64"), dict(name="rightId", capture="needle", type="int64")]
            fields = dict(handle=reply["handle"], parameters=params, return_type=reply["root_type"],
                          body_flavor="php", result_property=expected, site="same-site")
            body = request("generate", flavor, **fields)["body"]
            assert "$leftId" in body and "$rightId" in body and "WHERE `Id` = ? OR `Id` = ?" in body
            assert "$rows->fetch_row()" in body and "db_read_one_int_string" not in body
            params[1]["type"] = "string"
            err = request("generate", flavor, **fields)["error"]
            assert err["offset"] == raw.rindex(capture.encode()) and "integer capture" in err["message"], err
        process.stdin.close()
        assert process.wait(timeout=10) == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("provider", type=Path)
    parser.add_argument("--diagnostics-only", action="store_true")
    args = parser.parse_args()
    scpp, provider = args.compiler.resolve(), args.provider.resolve()
    env = dict(os.environ, SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(provider)}}))
    with tempfile.TemporaryDirectory(prefix="om3-expression-") as directory:
        work = Path(directory)
        app = work / "app"
        manifest = json.loads((repo / "module.json").read_text())
        inputs = manifest["expression_providers"]["query"]["inputs"]
        for file in [*manifest["sources"], *inputs, *(d["path"] + "/module.json" for d in manifest["dependencies"].values())]:
            (app / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / file, app / file)
        entry = app / manifest["entry"]
        (app / "module.json").write_text(json.dumps(manifest))
        protocol(provider, app)
        facts = scpp / "build/clang/native-layout/facts.json"
        cpp = work / "cpp"

        def project():
            return subprocess.run(["php8.5", scpp / "compiler/main.php", "project", app, facts, cpp],
                                  capture_output=True, text=True, env=env)

        for declaration, field, location, message in [
            ('$id = "wrong";', "Number", "$id}", "Expected integer capture"),
            ("$id = 7;", "Missing", "Missing", "mapped scalar"),
        ]:
            line = "$rows = query { Invoices.{" + field + " WHERE Id=$id} };"
            entry.write_text(declaration + "\n" + line + "\nreturn 0;\n")
            result = project()
            assert result.returncode and f":2:{line.index(location) + 1}:" in result.stderr and message in result.stderr, result
        print("PHP/JS framing, UTF-8 capture spans, both projections and compiler source diagnostics passed.", flush=True)
        if args.diagnostics_only:
            return

        shutil.copyfile(here / "main.phs", entry)
        shutil.copyfile(here / "lookup.js", app / "lookup.js")
        manifest["sources"].append("lookup.js")
        (app / "module.json").write_text(json.dumps(manifest))

        def rebuilt():
            result = project()
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)["rebuilt"]

        assert rebuilt() and not rebuilt()
        model = app / "samples/invoice/model/invoice.json"
        schema = json.loads(model.read_text())
        schema["storage"]["table"] = "Billing_Invoices"
        model.write_text(json.dumps(schema))
        assert rebuilt() and not rebuilt()
        bundle = json.loads((cpp / "manifest.json").read_text())
        companions = [cpp / unit for name, unit in bundle["sources"].items() if "#generated.phs" in name]
        assert len(companions) == 2 and all("Billing_Invoices" in unit.read_text() for unit in companions)
        toolchain = work / "toolchain.json"
        toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
            "-std=c++23", "-stdlib=libc++", "-O1", "-I", str(scpp / "runtime/generated/public")]}))
        subprocess.run(["php8.5", scpp / "compiler/main.php", "build", app, facts, cpp, work / "native", toolchain],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        with temporary_db(work) as socket:
            subprocess.run(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}"], check=True, text=True,
                           input="CREATE DATABASE invoice_test; USE invoice_test; CREATE TABLE Billing_Invoices "
                                 "(Id INT PRIMARY KEY, Number TEXT); INSERT INTO Billing_Invoices VALUES "
                                 "(7,'Seven'),(11,'Eleven'),(12,''),(13,CONCAT(REPEAT('x',300),CHAR(0),'Z')),"
                                 "(14,NULL),(15,REPEAT('b',128));")
            actual = subprocess.check_output([work / "native/program", socket], text=True)
            assert actual == "Seven Seven Eleven\n", actual
        print("Schema invalidation and native PHP, JS and whole-root invoice reads passed.")


if __name__ == "__main__":
    main()
