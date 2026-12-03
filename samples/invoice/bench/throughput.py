"""Benchmark the compiled invoice planner and ORM in a disposable MariaDB instance.

Usage: python3 throughput.py SCPP_ROOT TOOLCHAIN_JSON INVOICE_BINARY
"""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import sys
import subprocess
import tempfile
import time

from fixture_manifest import fixture_manifest
from temporary_db import temporary_db

sample = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
for name in ("compiler", "toolchain", "invoice"):
    parser.add_argument(name, type=Path)
parser.add_argument("--build-search-writer", type=Path, help="build the TravelFuse session benchmark adapter at this path")
parser.add_argument("--build-item-insert-profile", type=Path, help="build a timed authored item graph writer at this path")
parser.add_argument("--batches", type=int, default=200)
parser.add_argument("--batch", type=int, default=100)
parser.add_argument("--replay-one-second", action="store_true", help="repeat the four reference row counts to measure storage growth and ORM stages")
parser.add_argument("--one-second", action="store_true", help="measure single-transaction insert/update rates and ORM overhead")
parser.add_argument("--single-save-transports", action="store_true", help="compare INSERT transports within a single graph save")
parser.add_argument("--profile", action="store_true", help="compare and profile four INSERT transports")
parser.add_argument("--existing-saves", action="store_true", help="profile existing invoice merge and replacement")
parser.add_argument("--trials", type=int, default=3)
args = parser.parse_args()
if min(args.batches, args.batch, args.trials) < 1:
    parser.error("Counts must be positive")
namespace = r"Omi\OpenM3\InvoiceProject"


def build(work, entry=None):
    manifest_path = (sample / "module.json").resolve()
    manifest = fixture_manifest(manifest_path.parent)
    app = work / "app"
    for path in [*manifest["sources"], *manifest["expression_providers"]["query"]["inputs"],
                 *(d["path"] + "/module.json" for d in manifest["dependencies"].values())]:
        target = app / path
        target.parent.mkdir(parents=True, exist_ok=True)
        source = (entry or Path(__file__).with_suffix(".phs")) if path == manifest["entry"] else manifest_path.parent / path
        shutil.copyfile(source, target)
    (app / "module.json").write_text(json.dumps(manifest))
    compiler = args.compiler.resolve()
    subprocess.run(["php8.5", compiler / "compiler/main.php", "build", app,
                    compiler / "build/clang/native-layout/facts.json", work / "cpp", work / "native",
                    args.toolchain.resolve()], stdout=subprocess.DEVNULL, check=True)
    return work / "native/program"


def timed(*cmd):
    start = time.perf_counter()
    amount = int(subprocess.check_output(cmd))
    return time.perf_counter() - start, amount


with tempfile.TemporaryDirectory(prefix="om3-throughput-") as directory:
    work = Path(directory)
    if args.build_item_insert_profile:
        from one_second import instrument
        program = build(work, sample / "bench/authored_item_insert.phs")
        instrument(work, detailed=False)
        shutil.copy2(program, args.build_item_insert_profile)
        sys.exit(0)
    if args.build_search_writer:
        shutil.copy2(build(work, sample / "bench/search_session/write.phs"), args.build_search_writer)
        sys.exit(0)
    program = build(work, sample / "bench/existing_saves.phs" if args.existing_saves else None)
    invoice = args.invoice.resolve()
    ddl = subprocess.check_output([invoice, namespace, "--sql"], cwd=sample, text=True)
    if args.existing_saves:
        from existing_saves import run
        run(work, program, ddl, args.trials)
        sys.exit(0)
    if args.one_second or args.replay_one_second:
        from one_second import run
        run(work, program, ddl, replay=args.replay_one_second)
        sys.exit(0)
    if args.single_save_transports:
        from writer_profile import run_single_save_transports
        run_single_save_transports(work, program, ddl, args)
        sys.exit(0)
    if args.profile:
        from writer_profile import run_profile
        run_profile(work, program, invoice, ddl, args)
        sys.exit(0)
    with temporary_db(work) as socket:
        def sql(statement):
            return subprocess.check_output(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"],
                                           input=statement, text=True).strip()

        tables = ["Invoices", "InvoiceItems", "InvoiceRecipients", "InvoiceDeliveryNotes"]

        def sizes():
            sql("USE invoice_bench; ANALYZE TABLE " + ",".join(tables))
            sizes_sql = ("SELECT SUM(DATA_LENGTH),SUM(INDEX_LENGTH) FROM information_schema.TABLES "
                         "WHERE TABLE_SCHEMA='invoice_bench' AND TABLE_NAME IN (" +
                         ",".join(f"'{t}'" for t in tables) + ")")
            return list(map(int, sql(sizes_sql).split()))

        for width in (24, 220):
            batch = args.batch
            n = args.batches * batch
            payload = work / "payload.json"
            payload.write_text(json.dumps({"Invoices": [
                {"Number": f"INV-{10000000+j}", "CustomerName": "Benchmark customer",
                 "Recipients": [{"Id": 1}], "DeliveryNote": {"Text": "Benchmark delivery"},
                 "Items": [{"Description": "d" * width, "Quantity": k} for k in (1, 2, 3)]}
                for j in range(batch)]}, separators=(",", ":")))
            plan = subprocess.check_output([invoice, namespace, "--plan-writes", payload], cwd=work)
            template_bytes = sum(len(statement["sql"].encode()) for statement in json.loads(plan))
            results = []
            for trial in range(args.trials):
                # The only server reachable here was created in this temporary directory.
                sql("DROP DATABASE IF EXISTS invoice_bench; CREATE DATABASE invoice_bench; USE invoice_bench;" +
                    ddl + "INSERT INTO Customers (Name) VALUES ('Seed');")
                baseline = sizes()
                counts = [str(args.batches), str(batch), str(width)]
                plan_s, plan_bytes = timed(program, "plan", payload, *counts)
                assert plan_bytes == len(plan) * args.batches
                save_s, received = timed(program, "save", socket, *counts)
                stored = sizes()
                counts_sql = ",".join(f"(SELECT COUNT(*) FROM {table})" for table in tables)
                assert list(map(int, sql("USE invoice_bench; SELECT " + counts_sql).split())) == [n, 3*n, n, n]
                correct = sql("USE invoice_bench; SELECT COUNT(*) FROM Invoices i "
                              "JOIN InvoiceDeliveryNotes d ON d.Id=i.Id JOIN InvoiceRecipients r ON r.InvoiceId=i.Id "
                              "JOIN (SELECT InvoiceId,COUNT(*) AS line_count,SUM(Quantity) AS qty, "
                              "SUM(OCTET_LENGTH(Description)) AS description_size FROM InvoiceItems GROUP BY InvoiceId) x "
                              f"ON x.InvoiceId=i.Id WHERE r.CustomerId=1 AND x.line_count=3 AND x.qty=6 AND x.description_size={3*width}")
                assert int(correct) == n
                text_bytes = int(sql("USE invoice_bench; SELECT "
                                     "(SELECT SUM(OCTET_LENGTH(Number)+OCTET_LENGTH(CustomerName)) FROM Invoices) + "
                                     "(SELECT SUM(OCTET_LENGTH(Description)) FROM InvoiceItems) + "
                                     "(SELECT SUM(OCTET_LENGTH(Text)) FROM InvoiceDeliveryNotes)"))
                data, index = [end - start for end, start in zip(stored, baseline)]
                result = dict(plan_s=plan_s, save_s=save_s, sql_MB_s=template_bytes*args.batches/plan_s/1e6,
                              plan_MB_s=plan_bytes/plan_s/1e6, invoices_s=n/save_s, rows_s=6*n/save_s,
                              text_MB_s=text_bytes/save_s/1e6, recv_MB_s=received/save_s/1e6, recv_MB=received/1e6,
                              data_MB=data/1e6, index_MB=index/1e6, combined_MB=(data+index)/1e6,
                              data_MB_s=data/save_s/1e6, index_MB_s=index/save_s/1e6,
                              combined_MB_s=(data+index)/save_s/1e6,
                              input_MB_s=payload.stat().st_size*args.batches/save_s/1e6)
                results.append(result)
                print(width, trial + 1, json.dumps(result), flush=True)
            print("median", width, json.dumps({key: round(statistics.median(r[key] for r in results), 3)
                                                for key in results[0]}), flush=True)
