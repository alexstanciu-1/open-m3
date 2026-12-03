"""Verify the native read plan and row decoder. Optional MariaDB and microbenchmark checks."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
repo = here.parents[3]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path)
parser.add_argument("compiler", type=Path)
parser.add_argument("--db", action="store_true")
parser.add_argument("--bench", action="store_true")
parser.add_argument("--profile", action="store_true", help="time complete reads against a seeded temporary MariaDB")
parser.add_argument("--compare-provider", type=Path, help="compare compiled reads with InvoiceReader on the same fixture")
args = parser.parse_args()
if args.compare_provider:
    args.db = True
reader, compiler = args.reader.resolve(), args.compiler.resolve()
facts = compiler / "build/clang/native-layout/facts.json"
command = ["php8.5", compiler / "compiler/main.php"]

with tempfile.TemporaryDirectory(prefix="om3-read-plan-") as directory:
    work = Path(directory)
    subprocess.run([sys.executable, repo / "reader/generate.py", reader, compiler, work, "--storage",
                    *sorted((here.parents[1] / "src/model").glob("*.model"))], check=True)
    project = work / "openm3.module.json"
    manifest = json.loads(project.read_text())
    manifest["reflection"] = True
    shutil.copy(repo / "modules/query/parser.phs", work)
    manifest["sources"].append("parser.phs")
    project.write_text(json.dumps(manifest))
    with (work / "openm3_reflection.hpp").open("w") as header:
        subprocess.run([*command, "reflection", "project", project, facts, "openm3", "orm",
                        "--require-one=orm.entry"], stdout=header, check=True)
    cpp = work / "cpp"
    subprocess.run([*command, "project", project, facts, cpp], check=True, stdout=subprocess.DEVNULL)
    bundle = json.loads((cpp / "manifest.json").read_text())
    included = [path for source, path in bundle["sources"].items()
                if Path(source).name in {"parser.phs", "App.phs", "Invoice.phs", "InvoiceItem.phs"}]
    (work / "application.hpp").write_text("".join(f'#include "{name}"\n' for name in included))
    # The test supplies native main and uses the compiler's public record layouts.
    def compile_native(source, binary, libraries=()):
        subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-O2",
                        "-I", compiler / "runtime/generated/public", "-I", work, "-I", cpp,
                        "-I", here.parents[1] / "bench/native_reader", source,
                        *(cpp / unit for unit in bundle["sources"].values() if unit not in included),
                        *bundle["link_inputs"], *libraries, "-o", binary], check=True)

    if args.db or args.bench or not args.profile:
        compile_native(here / "read_plan.cpp", work / "read-plan")
        subprocess.run([work / "read-plan"], check=True)

    if args.bench:
        subprocess.run([work / "read-plan", "--bench"], check=True)
    if args.db or args.profile:
        binary = work / "read-profile"
        compile_native(here.parents[1] / "bench/read.cpp", binary, ["-lmariadb"])

    if args.db:
        sys.path.insert(0, str(here.parents[1] / "bench"))
        from temporary_db import temporary_db

        root, children, qualifying = subprocess.check_output([work / "read-plan", "--sql"], text=True).splitlines()
        with temporary_db(work) as socket:
            cli = ["mariadb", "--no-defaults", f"--socket={socket}", "-uroot", "-BN"]
            subprocess.run(cli, input="""CREATE DATABASE sample;
                USE sample;
                CREATE TABLE Invoices (Id INT UNSIGNED PRIMARY KEY, Number TEXT, IssueDate DATE);
                CREATE TABLE InvoiceItems (Id INT UNSIGNED PRIMARY KEY, InvoiceId INT UNSIGNED, Description TEXT, Quantity DECIMAL(20,4));
                INSERT INTO Invoices VALUES (1,'A',NULL),(2,'B','2026-01-03');
                INSERT INTO InvoiceItems VALUES (42,1,'Paper',1),(43,1,'Ink',2);""", text=True, check=True)

            def execute(sql, params):
                stmt = f"PREPARE q FROM '{sql}';"
                assignments = ",".join(f"@p{i}={value}" for i, value in enumerate(params))
                names = ",".join(f"@p{i}" for i in range(len(params)))
                return subprocess.check_output([*cli, "sample"], text=True,
                    input=f"{stmt} SET {assignments}; EXECUTE q USING {names};").splitlines()

            assert execute(root, [1]) == ["1\tA\tNULL", "2\tB\t2026-01-03"]
            assert execute(children, [1, 2]) == ["1\t42\tPaper", "1\t43\tInk"]
            assert execute(qualifying, [0]) == ["1"]
            subprocess.run([*cli, "sample"], input="""CREATE TABLE Customers (Id INT PRIMARY KEY, Name VARCHAR(64));
                CREATE TABLE InvoiceRecipients (InvoiceId INT, CustomerId INT, PRIMARY KEY (InvoiceId,CustomerId));
                INSERT INTO Invoices VALUES (3,'C',NULL);
                INSERT INTO Customers VALUES (7,'Shared');
                INSERT INTO InvoiceRecipients VALUES (1,7),(2,7);""", text=True, check=True)
            subprocess.run([*cli, "sample"], input="""CREATE TABLE InvoiceDeliveryNotes (Id INT PRIMARY KEY, Text TEXT);
                INSERT INTO InvoiceDeliveryNotes VALUES (1, REPEAT('N',600));""", text=True, check=True)
            executor = work / "invoice-reader"
            compile_native(here / "invoice_reader.cpp", executor, ["-lmariadb"])
            subprocess.run([executor, socket], check=True)
            if args.compare_provider:
                sys.path.insert(0, str(repo / "samples/hotel/tests/read"))
                from check import build

                compiled = build(compiler, reader, args.compare_provider.resolve(), work / "notes",
                                 here.parents[1] / "src/model", (here / "reader_parity.phs.in").read_text())
                reference = subprocess.check_output([executor, socket, "--notes"], text=True)
                actual = subprocess.check_output([compiled, socket, "--notes"], text=True)
                assert actual == reference, (actual, reference)
                mixed = subprocess.check_output([compiled, socket, "--mixed"], text=True)
                oracle = subprocess.check_output([executor, socket, "--mixed"], text=True)
                assert mixed == oracle == ("2 B filtered complete 0\n1 A filtered complete 1 42 Paper 43 Ink\n--\n"
                                           "3 C filtered complete 0\n--\n--\n--\n"), (mixed, oracle)
                subprocess.run([compiled, socket, "--boundaries"], check=True)
                subprocess.run([*cli, "sample"], input="UPDATE Invoices SET Number='can''t' WHERE Id=2;", text=True, check=True)
                pages = subprocess.check_output([compiled, socket, "--literals"], text=True)
                native_pages = subprocess.check_output([executor, socket, "--literals"], text=True)
                assert pages == native_pages == "1 A\n--\n2 can't\n", (pages, native_pages)
                print("Compiled and native flat literal pages agree on IDs and quoted invoice numbers.")
                print("Compiled and native invoice IDs, note IDs, text lengths and relation states agree.")
            subprocess.run([binary, socket, "3", "--recipients"], check=True)
            subprocess.run([*cli, "sample"], input="""TRUNCATE InvoiceRecipients;
                INSERT INTO Invoices SELECT seq,NULL,NULL FROM seq_4_to_1000;
                INSERT IGNORE INTO Customers SELECT seq, CONCAT('C',seq) FROM seq_1_to_100;
                INSERT INTO InvoiceRecipients SELECT i.Id, 1 + MOD(i.Id + s.seq,100)
                    FROM Invoices i CROSS JOIN seq_1_to_4 s WHERE MOD(i.Id,5) <> 0;""", text=True, check=True)
            subprocess.run([executor, socket, "--large"], check=True)
            subprocess.run([binary, socket, "1000", "--recipients"], check=True)
            print("MariaDB executed root, batched child and parent EXISTS statements.")

    if args.profile:
        bench = here.parents[1] / "bench"
        sys.path.insert(0, str(bench))
        from read_profile import profile

        db_work = work / "profile"
        db_work.mkdir()
        profile(db_work, binary)
