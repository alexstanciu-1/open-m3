"""Profile temporary compiled units only; leave the shipped writer and compiler untouched."""
import json
import os
from pathlib import Path
import re
import subprocess
import time

from temporary_db import temporary_db

here = Path(__file__).resolve().parent
modes = ("prepared", "cached", "plain", "bulk")


def instrument(work, args):
    probes = {"method_14_SaveStatements_execute": """
if (profile::transport() == "prepared")
    return execute_bound_write_(method_14_SaveStatements_db(scpp_self),var_sql_0,var_types_1,var_bindings_2,var_operation_3);
if (profile::transport() == "plain")
    return profile::plain_insert(method_14_SaveStatements_db(scpp_self),var_sql_0,var_types_1,var_bindings_2);
""",
              "insert_batch_sql": 'if (profile::transport() == "bulk") var_rows_2 = 1;',
              **{name: f'profile::Timer measure("{name}");' for name in
                 ("measured_save", "read_json_document", "plan_parent_insert", "collect_item", "plan_invoice_relations", "render_group")}}
    found = set()
    for path in (work / "cpp/units").glob("*.cpp"):
        source = path.read_text()
        for name, body in probes.items():
            source, count = re.subn(rf"(^[\w:]+ {name}_?\([^\n]*\)\n\{{)", rf"\1\n{body}", source, flags=re.M)
            if count:
                found.add(name)
        if "return profile::plain_insert" in source:
            source = source.replace("::scpp::mysqli_api::execute_values(", "profile::execute_values(")
            pattern = r"profile::execute_values\((\w+), var_types_1, var_bindings_2\)"
            source, count = re.subn(pattern, r'(profile::transport() == "bulk" ? profile::bulk_execute(var_sql_0,var_types_1,var_bindings_2) : \g<0>)', source)
            assert count == 1
        if source != path.read_text():
            path.write_text(f'#include "{here}/profile_transport.hpp"\n' + source)
    assert found == probes.keys(), found
    entry = work / "cpp/entry.cpp"
    source = entry.read_text().replace("return ::scpp::run_entry", "int status = ::scpp::run_entry")
    assert source.endswith("; }\n")
    entry.write_text(f'#include "{here}/profile_transport.hpp"\n' + source[:-3] + ' profile::report(); return status; }\n')
    native = work / "native"
    toolchain = json.loads(args.toolchain.read_bytes())
    subprocess.run([toolchain["cxx"], *toolchain["flags"], "-I/usr/include/mariadb", "-c",
                    here / "profile_connector.cpp", "-o", native / "probes.o"], check=True)
    symbols = ["stmt_prepare", "stmt_execute", "stmt_close", "commit", "query", "real_query"]
    flags = " ".join("-Wl,--wrap=mysql_" + name for name in symbols)
    ninja = native / "build.ninja"
    ninja.write_text(ninja.read_text().replace("build program: link ", "build program: link probes.o ")
                     .replace("$in  -o $out", "$in " + flags + " -o $out"))
    subprocess.run(["ninja", "--quiet", "-C", native], check=True)


def measure(program, mode, action, arg, batches, batch, width):
    start = time.perf_counter()
    run = subprocess.run([program, action, arg, str(batches), str(batch), str(width)], capture_output=True,
                         env={**os.environ, "OM3_BENCH_TRANSPORT": mode}, text=True)
    elapsed = time.perf_counter() - start
    if run.returncode:
        raise RuntimeError(run.stdout + run.stderr)
    events = {label: [int(count), float(seconds)] for label, count, seconds in
              (line.split() for line in run.stderr.splitlines())}
    return elapsed, int(run.stdout), events


def run_profile(work, program, invoice, ddl, args):
    if args.batch > 500:
        raise ValueError("Use at most 500 invoices per transaction")
    instrument(work, args)
    n = args.batches * args.batch
    def output(label, obj):
        print(label, json.dumps(obj), flush=True)

    for _ in range(args.trials):
        sec, size, _ = measure(program, "prepared", "templates", "-", 100000, args.batch, 0)
        output("templates", {"MB_s": size/sec/1e6, "seconds": sec})

    with temporary_db(work) as socket:
        def sql(statement):
            return subprocess.check_output(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"],
                                           input=statement, text=True).strip()

        # Keep identical strict SQL modes across all clients, with SQL-standard quote doubling.
        sql("SET GLOBAL sql_mode=CONCAT(@@sql_mode, ',NO_BACKSLASH_ESCAPES')")
        for width in (24, 220):
            payload = work / "input.json"
            payload.write_text(json.dumps({"Invoices": [{"Number": f"INV-{10000000+j}", "CustomerName": "Benchmark customer",
                "Recipients": [{"Id": 1}], "DeliveryNote": {"Text": "Benchmark delivery"},
                "Items": [{"Description": "'\\" + "d"*(width-2), "Quantity": k} for k in (1, 2, 3)]}
                for j in range(args.batch)]}, separators=(",", ":")))
            plan = subprocess.check_output([invoice, r"Omi\OpenM3\InvoiceProject", "--plan-writes", payload])
            query_bytes = sum(len(stmt["sql"]) for stmt in json.loads(plan))
            for trial in range(args.trials):
                sec, size, events = measure(program, "prepared", "plan", payload, args.batches, args.batch, width)
                assert size == len(plan) * args.batches
                output("plan", dict(width=width, seconds=sec, template_MB_s=query_bytes*args.batches/sec/1e6, events=events))
                for mode in modes[trial % len(modes):] + modes[:trial % len(modes)]:
                    sql("DROP DATABASE IF EXISTS invoice_bench; CREATE DATABASE invoice_bench; USE invoice_bench;" +
                        ddl + "INSERT INTO Customers (Name) VALUES ('Seed');")
                    sec, size, events = measure(program, mode, "save-profile", socket, args.batches, args.batch, width)
                    item_rows = 3 * args.batch
                    expected_writes = (3 + (item_rows + 499) // 500) * args.batches
                    shapes = 4 + int(item_rows > 500 and item_rows % 500 != 0)
                    assert events["commit"][0] == args.batches
                    assert events["execute_insert"][0] == expected_writes
                    prepares = {"plain": 0, "cached": shapes * args.batches, "bulk": 4 * args.batches, "prepared": expected_writes}
                    assert events.get("prepare", [0])[0] == prepares[mode]
                    verify = sql("USE invoice_bench; SELECT (SELECT COUNT(*) FROM Invoices),"
                                 "(SELECT COUNT(*) FROM InvoiceItems),(SELECT COUNT(*) FROM InvoiceRecipients),"
                                 "(SELECT COUNT(*) FROM InvoiceDeliveryNotes),COUNT(*) FROM Invoices i "
                                 "JOIN InvoiceDeliveryNotes d ON i.Id=d.Id JOIN InvoiceRecipients r ON i.Id=r.InvoiceId "
                                 "JOIN (SELECT InvoiceId, COUNT(*) AS cnt, SUM(Quantity) AS qty, "
                                 "SUM(OCTET_LENGTH(Description)) AS size_sum, COUNT(UnitPrice) AS prices, SUM(HEX(LEFT(Description,2))='275C') AS quoted_rows "
                                 "FROM InvoiceItems GROUP BY InvoiceId) x ON i.Id=x.InvoiceId WHERE x.cnt=3 AND x.qty=6 "
                                 f"AND x.size_sum={3*width} AND x.prices=0 AND x.quoted_rows=3 AND r.CustomerId=1 AND d.Text='Benchmark delivery'")
                    assert list(map(int, verify.split())) == [n, 3*n, n, n, n], verify
                    result = dict(mode=mode, width=width, seconds=sec, rows_s=6*n/sec, bytes=size)
                    if mode == "plain":
                        literal_bytes = events.pop("plain_sql_bytes")[0]
                        result["literal_render_MB_s"] = literal_bytes / events["render_literals"][1] / 1e6
                    else:
                        count, inclusive = events.pop("bind_and_execute")
                        events["bind_and_result"] = [count, inclusive - events["execute_insert"][1]]
                    output("write", {**result, "events": events})

def run_single_save_transports(work, program, ddl, args):
    instrument(work, args)
    compare_single_saves(work, program, ddl, args.trials)


def compare_single_saves(work, program, ddl, trials):
    with temporary_db(work) as socket:
        def sql(statement):
            return subprocess.check_output(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"],
                                           input=statement, text=True).strip()

        sql("SET GLOBAL sql_mode=CONCAT(@@sql_mode, ',NO_BACKSLASH_ESCAPES')")
        for action, invoices, rows in (("insert-parent", 67530, 67530), ("insert-graph", 4990, 29940)):
            for trial in range(trials):
                start = trial % len(modes)
                for mode in modes[start:] + modes[:start]:
                    sql("DROP DATABASE IF EXISTS invoice_bench; CREATE DATABASE invoice_bench; USE invoice_bench;" +
                        ddl + "INSERT INTO Customers (Name) VALUES ('Seed')")
                    _, wire, events = measure(program, mode, action, socket, 1, invoices, 24)
                    expected = {"insert-parent": (136, 2, 1), "insert-graph": (60, 8, 4)}[action]
                    prepares = dict(zip(("prepared", "cached", "bulk"), expected))
                    assert events.get("prepare", [0])[0] == prepares.get(mode, 0)
                    assert events.get("stmt_close", [0])[0] == prepares.get(mode, 0)
                    assert events["execute_insert"][0] == expected[0]
                    assert events["commit"][0] == 1
                    assert int(sql("USE invoice_bench; SELECT COUNT(*) FROM Invoices "
                                   "WHERE CustomerName='Benchmark customer'")) == invoices
                    if action == "insert-graph":
                        assert int(sql("USE invoice_bench; SELECT COUNT(*) FROM Invoices i "
                                       "JOIN InvoiceRecipients r ON i.Id=r.InvoiceId JOIN InvoiceDeliveryNotes d ON i.Id=d.Id "
                                       "JOIN (SELECT InvoiceId FROM InvoiceItems GROUP BY InvoiceId "
                                       "HAVING COUNT(*)=3 AND SUM(Quantity)=6 AND COUNT(UnitPrice)=0 AND MIN(Description)=REPEAT('d',24) AND MAX(Description)=REPEAT('d',24)) t ON t.InvoiceId=i.Id "
                                       "WHERE r.CustomerId=1 AND d.Text='Benchmark delivery'")) == invoices
                    print(json.dumps(dict(mode=mode, action=action, rows=rows, wire=wire, events=events,
                                          rows_s=rows/events["measured_save"][1])), flush=True)

        # An invoice graph has already written parent and item batches before this link fails.
        for mode in ("cached", "bulk"):
            sql("DROP DATABASE invoice_bench; CREATE DATABASE invoice_bench; USE invoice_bench;" +
                ddl + "INSERT INTO Customers (Name) VALUES ('Seed'); "
                "ALTER TABLE InvoiceRecipients ADD CHECK (InvoiceId <> 501)")
            failed = subprocess.run([program, "insert-graph", socket, "1", "501", "24"],
                                    capture_output=True, env={**os.environ, "OM3_BENCH_TRANSPORT": mode})
            assert failed.returncode and b"InvoiceRecipients" in failed.stderr, failed.stderr
            counts = sql("USE invoice_bench; SELECT (SELECT COUNT(*) FROM Invoices), "
                         "(SELECT COUNT(*) FROM InvoiceItems), (SELECT COUNT(*) FROM InvoiceDeliveryNotes), "
                         "(SELECT COUNT(*) FROM InvoiceRecipients), (SELECT COUNT(*) FROM Customers)")
            assert list(map(int, counts.split())) == [0, 0, 0, 0, 1]
