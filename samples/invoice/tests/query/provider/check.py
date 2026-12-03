"""Check the real invoice expression provider and compile and run its MariaDB callers."""
import argparse
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
sample = here.parents[2]
repo = sample.parents[1]
sys.path.insert(0, str(sample / "bench"))
from fixture_manifest import fixture_manifest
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
            assert "$session->layout('is')" in body and "openm3_advance($cursor)" in body
            assert "$cursor->get_int(0)" in body and "$cursor->get_string(1)" in body and "$row[" not in body
            params[1]["type"] = "string"
            err = request("generate", flavor, **fields)["error"]
            assert err["offset"] == raw.rindex(capture.encode()) and "integer capture" in err["message"], err
        for path, query, captures, call in [
            ("no-bind", "{ Invoices.{Number LIMIT 1} }", [], "$session->unbound_cursor("),
            ("decimal-literal", "{ Invoices.{Id WHERE TaxRate>=-1.25} }", [], "$session->unbound_cursor("),
            ("literal-and-bind", "{ Invoices.{Number WHERE Id>0 AND Number=$n} }",
             [dict(name="arg0", capture="n", type="string")], "$session->typed_cursor("),
            ("one-id", "{ Invoices.{Number WHERE Id=$id} }",
             [dict(name="arg0", capture="id", type="int64")], "$session->typed_cursor("),
        ]:
            request("source", path, text=query, flavor="php")
            parsed = request("parse", path, opening=0)
            body = request("generate", path, handle=parsed["handle"], parameters=captures, site=path,
                           return_type=parsed["root_type"], body_flavor="php", result_property="Invoices")["body"]
            assert call in body and ("$values dynamic" in body) == bool(captures), body
        nested = "{ Invoices.{Id WHERE (((Id,Number),(Id,(Number,CustomerName))) NOT IN (((7,'A'),(7,($n,'B')))))} }"
        request("source", "nested", text=nested, flavor="php")
        parsed = request("parse", "nested", opening=0)
        assert parsed["captures"] == [nested.index("$n")]
        body = request("generate", "nested", handle=parsed["handle"], parameters=[dict(name="arg0", capture="n", type="string")],
                       site="nested", return_type=parsed["root_type"], body_flavor="php", result_property="Invoices")["body"]
        assert "$session->direct_cursor(" in body and "fetch_row" not in body and "((`Id`, `Number`), (`Id`, (`Number`, `CustomerName`))) NOT IN" in body, body
        for i, (projection, token, message) in enumerate([
            ("COUNT(*) AS N, Number", "Number", "Ungrouped result column"),
            ("Number AS Label, LENGTH(Number) AS label", "label", "Duplicate projection alias"),
            ("LENGTH(Missing) AS N", "Missing", "Expected a mapped scalar"),
            ("LENGTH(Number,Number) AS N", "LENGTH", "requires one argument"),
            ("Items.{Description ORDER BY NoSuchField}", "NoSuchField", "Expected a mapped scalar"),
            ("Customer.{Name ORDER BY Id}", "Id", "requires a collection"),
            ("Items.{Description ORDER BY Id LIMIT 2}", "}", "expected PER OWNER"),
            ("Customer.{Name LIMIT 1 PER OWNER}", "1", "requires a collection"),
            ("Id LIMIT 9223372036854775808", "9223372036854775808", "signed 64-bit"),
            ("Items.Description,Items.{Quantity WHERE Id=2}", "Items.{", "Conflicting repeated relationship"),
            ("Id WHERE (Id,Missing) IN ((7,'Seven'))", "Missing", "Expected a mapped scalar"),
            ("Id WHERE (Id,Number) IN (('7','Seven'))", "'7'", "Incompatible row literal"),
            ("Id WHERE (Id,Number) IN ((7))", "))", "too few cells"),
            ("Id WHERE (Id,Number) IN ((7,'Seven',9))", ",9", "end of membership row"),
            ("Id WHERE (Id,Number) IN ((7,null))", "null", "non-null scalar"),
            ("Id WHERE (Id,Number) IN ($rows,(7,'Seven'))", ",(7", "end of membership list"),
            ("Id WHERE (Id,(Number,CustomerName)) IN ((7,'Seven','Acme'))", "'Seven'", "expected explicit row"),
            ("Id WHERE ((Id,Number),CustomerName) IN (((7),'Acme'))", "),'Acme'", "too few cells"),
            ("Id WHERE (Id,(Number,CustomerName)) IN ($keys)", "$keys", "nested rows require explicit values"),
            ("Id WHERE (Id,(Number,CustomerName)) IN ((7,('Seven',11)))", "11", "Incompatible row literal"),
            ("Number WHERE Number=7", "7", "Incompatible WHERE literal"),
            ("Id WHERE Id=2.5", "2.5", "Incompatible WHERE literal"),
            ("MAGIC(Number) AS N", "MAGIC", "Unknown SQL function"),
        ]):
            path = f"invalid-{i}"
            source = "{ Invoices.{" + projection + "} }"
            request("source", path, text=source, flavor="php")
            error = request("parse", path, opening=0)["error"]
            assert error["offset"] == source.index(token) and message in error["message"], error
        path = "merged-items"
        source = "{ Invoices.{Items.Description,Items.Quantity LIMIT 9223372036854775807} }"
        request("source", path, text=source, flavor="php")
        parsed = request("parse", path, opening=0)
        body = request("generate", path, handle=parsed["handle"], parameters=[], site=path,
                       return_type=parsed["root_type"], body_flavor="php", result_property="Invoices")["body"]
        assert body.count("FROM `InvoiceItems`") == 1 and "`Description`" in body and "`Quantity`" in body, body
        graph_literals = []
        for site, parameter, field in [("first", "price", "Number"), ("second", "minimum", "Number"),
                                       ("different", "price", "CustomerName")]:
            source = "{ Invoices.{" + field + ", Items.{Description WHERE UnitPrice > $" + parameter + "}} }"
            request("source", site, text=source, flavor="php")
            parsed = request("parse", site, opening=0)
            body = request("generate", site, handle=parsed["handle"], site=site, return_type=parsed["root_type"],
                           result_property="Invoices", body_flavor="php",
                           parameters=[dict(name="arg0", capture=parameter, type="float64")])["body"]
            literal = re.search(r"OpenM3GraphPlan::get\(('.*')\);", body)
            assert literal and "new OpenM3GraphStep" not in body and "function(" not in body, body
            steps = json.loads(literal[1][1:-1].replace("\\\\", "\\"))[1]
            assert "execute_id_slice($ids, $start, $count, 'd', (float)$values[0])" in body, body
            assert [step[8] for step in steps] == ["is", "isi"], steps
            graph_literals.append(literal[1])
        first, second, different = graph_literals
        assert first == second and first != different
        process.stdin.close()
        assert process.wait(timeout=10) == 0
        return graph_literals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("provider", type=Path)
    bench = parser.add_mutually_exclusive_group()
    bench.add_argument("--graph-bench", action="store_true", help="compare compiled and handwritten graph hydration")
    bench.add_argument("--bench", action="store_true", help="compare grouped projections with handwritten decoding")
    parser.add_argument("--diagnostics-only", action="store_true")
    args = parser.parse_args()
    scpp, provider = args.compiler.resolve(), args.provider.resolve()
    env = dict(os.environ, SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(provider)}}))
    with tempfile.TemporaryDirectory(prefix="om3-expression-") as directory:
        work = Path(directory)
        app = work / "app"
        manifest = fixture_manifest(repo)
        inputs = manifest["expression_providers"]["query"]["inputs"]
        for file in [*manifest["sources"], *inputs, *(d["path"] + "/module.json" for d in manifest["dependencies"].values())]:
            (app / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / file, app / file)
        entry = app / manifest["entry"]
        (app / "module.json").write_text(json.dumps(manifest))
        first, second, different = protocol(provider, app)
        facts = scpp / "build/clang/native-layout/facts.json"
        cpp = work / "cpp"

        def project():
            return subprocess.run(["php8.5", scpp / "compiler/main.php", "project", app, facts, cpp],
                                  capture_output=True, text=True, env=env)

        for declaration, field, location, message in [
            ('$seed = 7; $first = query { Invoices.{Number WHERE Id=$seed} }; $id = $first[0]->Number;', "Number", "$id}", "Expected integer capture"),
            ("$id = 7;", "Missing", "Missing", "mapped scalar"),
        ]:
            line = "$rows = query { Invoices.{" + field + " WHERE Id=$id} };"
            entry.write_text(declaration + "\n" + line + "\nreturn 0;\n")
            result = project()
            assert result.returncode and f":2:{line.index(location) + 1}:" in result.stderr and message in result.stderr, result
        for declaration in ("$ids = 7;", '$ids vector<string> = ["7"];'):
            line = "$rows = query { Invoices.{Id WHERE Id NOT IN ($ids)} };"
            entry.write_text(declaration + "\n" + line + "\nreturn 0;\n")
            result = project()
            assert result.returncode and f":2:{line.index('$ids') + 1}:" in result.stderr, result
            assert "Expected integer ID vector" in result.stderr, result
        line = "$rows = query { Invoices.{Id WHERE Number IN ($numbers)} };"
        for declaration in ('$numbers = "INV-007";', "$numbers vector<int> = [7];"):
            entry.write_text(declaration + "\n" + line + "\nreturn 0;\n")
            result = project()
            assert result.returncode and f":2:{line.index('$numbers') + 1}:" in result.stderr, result
            assert "Expected string vector" in result.stderr, result
        line = "$rows = query { Invoices.{Id, Items.{Id WHERE Description NOT IN ($labels)}} };"
        entry.write_text('$labels vector<int> = [72];\n' + line + "\nreturn 0;\n")
        result = project()
        assert result.returncode and f":2:{line.index('$labels') + 1}:" in result.stderr, result
        assert "Expected string vector" in result.stderr, result
        line = "$rows = query { Invoices.{Id WHERE Items.Quantity IN ($values)} };"
        entry.write_text('$values vector<int> = [2];\n' + line + "\nreturn 0;\n")
        result = project()
        assert result.returncode and f":2:{line.index('$values') + 1}:" in result.stderr, result
        assert "Expected decimal vector" in result.stderr, result
        line = "$rows = query { Invoices.{Id WHERE (Id,Number) IN ((7,$wrong))} };"
        entry.write_text("$wrong = 11;\n" + line + "\nreturn 0;\n")
        result = project()
        assert result.returncode and f":2:{line.index('$wrong') + 1}:" in result.stderr, result
        assert "Expected string capture" in result.stderr, result
        line = "$rows = query { Invoices.{Id WHERE (Id,Number) IN ($keys)} };"
        entry.write_text("$keys = 7;\n" + line + "\nreturn 0;\n")
        result = project()
        assert result.returncode and f":2:{line.index('$keys') + 1}:" in result.stderr, result
        assert "Expected a typed record vector" in result.stderr, result
        for members, diagnostic in [("public int $Id;", "Number"),
                                    ("public int $Id; public int $Number;", "string")]:
            entry.write_text("data struct BadKey {" + members + "}\n$keys vector<BadKey> = [];\n" +
                             line + "\nreturn 0;\n")
            result = project()
            assert result.returncode and diagnostic in result.stderr, result
        print("PHP/JS framing, UTF-8 capture spans, both projections and compiler source diagnostics passed.", flush=True)
        if args.diagnostics_only:
            return

        identity_check = (f"if (OpenM3GraphPlan::get({first}) !== OpenM3GraphPlan::get({second}) || "
                          f"OpenM3GraphPlan::get({first}) === OpenM3GraphPlan::get({different})) "
                          '{ throw new Exception("Graph plan identity"); }')
        entry.write_text((here / "main.phs").read_text().replace("$args = cli_arguments();", identity_check + "\n$args = cli_arguments();"))
        shutil.copyfile(here / "lookup.js", app / "lookup.js")
        manifest["sources"].append("lookup.js")
        if args.bench or args.graph_bench:
            shutil.copyfile(sample / "bench/query_projection.phs", app / "query_projection.phs")
            manifest["sources"].append("query_projection.phs")
            runner = "bench_projection"
            if args.graph_bench:
                runner = "bench_graph"
                shutil.copyfile(sample / "bench/query_graph.phs", app / "query_graph.phs")
                manifest["sources"].append("query_graph.phs")
            entry.write_text(entry.read_text().replace("return 0;", f"return {runner}($db);"))
        (app / "module.json").write_text(json.dumps(manifest))

        def rebuilt():
            result = project()
            assert result.returncode == 0, result.stderr
            return json.loads(result.stdout)["rebuilt"]

        assert rebuilt() and not rebuilt()
        model = app / "samples/invoice/model/invoice.json"
        schema = json.loads(model.read_text())
        schema["storage"]["table"] = "Billing_Invoices"
        schema["properties"]["Customer"]["storage"]["reference"] = "BuyerKey"
        schema["properties"]["Recipients"]["storage"]["manyToMany"] = "Recipient_Links"
        model.write_text(json.dumps(schema))
        assert rebuilt() and not rebuilt()
        bundle = json.loads((cpp / "manifest.json").read_text())
        companions = [cpp / unit for name, unit in bundle["sources"].items() if "#generated.phs" in name]
        assert len(companions) == (3 if args.bench or args.graph_bench else 2) and all("Billing_Invoices" in unit.read_text() for unit in companions)
        toolchain = work / "toolchain.json"
        toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
            "-std=c++23", "-stdlib=libc++", "-O1", "-I", str(scpp / "runtime/generated/public")]}))
        subprocess.run(["php8.5", scpp / "compiler/main.php", "build", app, facts, cpp, work / "native", toolchain],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        with temporary_db(work) as socket:
            subprocess.run(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}"], check=True, text=True,
                           input="CREATE DATABASE invoice_test; USE invoice_test; CREATE TABLE Billing_Invoices "
                                 "(Id INT PRIMARY KEY, Number TEXT, CustomerName TEXT DEFAULT 'Acme') CHARACTER SET utf8mb4; INSERT INTO Billing_Invoices (Id,Number) VALUES "
                                 "(7,'Seven'),(11,'Eleven'),(12,''),(13,CONCAT(REPEAT('x',300),CHAR(0),'Z')),"
                                 "(14,NULL),(15,REPEAT('b',128)); INSERT INTO Billing_Invoices VALUES (16,CONVERT(0xC3A9 USING utf8mb4),'Acme'); UPDATE Billing_Invoices SET CustomerName='Other' WHERE Id=11;")
            subprocess.run(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "invoice_test"], check=True, text=True,
                           input="""ALTER TABLE Billing_Invoices ADD BuyerKey INT, ADD TaxRate DECIMAL(20,4);
                           UPDATE Billing_Invoices SET TaxRate=3.125 WHERE Id=7;
                           CREATE TABLE Customers (Id INT PRIMARY KEY, Name TEXT, Email TEXT, TaxId TEXT);
                           INSERT INTO Customers (Id,Name,Email) VALUES (1,'Alice','a@example.test'),(2,'Bob',NULL),(3,'Cass',NULL);
                           UPDATE Billing_Invoices SET BuyerKey=1 WHERE Id=7;
                           CREATE TABLE Recipient_Links (InvoiceId INT, CustomerId INT, PRIMARY KEY (InvoiceId,CustomerId));
                           INSERT INTO Recipient_Links VALUES (7,1),(7,2),(7,3);
                           CREATE TABLE InvoiceItems (Id INT PRIMARY KEY, InvoiceId INT, Description TEXT, Quantity DECIMAL(20,4), UnitPrice DECIMAL(20,4));
                           INSERT INTO InvoiceItems VALUES (1,7,'qualifies',4,5),(2,7,'loaded',1,20),(3,11,'qualifies',4,5),(4,12,'excluded',1,20);""")
            actual = subprocess.check_output([work / "native/program", socket], text=True)
            if args.bench or args.graph_bench:
                import statistics
                lines = actual.splitlines()
                assert lines[0] == "Seven Seven Eleven" and len(lines) == 12, actual
                pairs = [tuple(map(int, line.split())) for line in lines[1:]]
                reads = 250 if args.graph_bench else 1000
                print("Graph" if args.graph_bench else "Grouped", "read median µs, handwritten / ORM:",
                      *(round(statistics.median(col) / reads, 2) for col in zip(*pairs)))
                print("Median paired overhead share (%):",
                      round(statistics.median(100 * (orm - hand) / orm for hand, orm in pairs), 2))
            else:
                assert actual == "Seven Seven Eleven\n", actual
        print("Schema invalidation and native PHP, JS and whole-root invoice reads passed.")


if __name__ == "__main__":
    main()
