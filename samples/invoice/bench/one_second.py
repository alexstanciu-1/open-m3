"""Instrument generated C++ in a temporary build, then calibrate one durable transaction."""
import json
import re
import subprocess

from temporary_db import temporary_db


STAGES = {
    "invoice_create_input_": "adapt",
    "allocate_invoice_ids_": "ids",
    "insert_invoice_graph_": "parent_items",
    "insert_invoice_relations_": "relations",
    "method_15_PendingInvoices_finish": "publish",
    "method_11_InvoiceData_claim_create_slot": "claim",
    "method_18_InvoiceWriteFields_bind_fields": "parent_bind",
    "apply_invoice_numbers_": "update_number",
    "apply_item_edits_": "update_items",
}


def instrument(work, detailed):
    files = list((work / "cpp/units").glob("*.cpp"))
    names = set()
    changed = {}
    boundary_count = 0
    seen_stages = set()
    for path in files:
        source = path.read_text()
        names.update(re.findall(r"::scpp::mysqli_api::(\w+)\(", source))
        code = source.replace("::scpp::mysqli_api::", "::bench_mysqli::")
        code, count = re.subn(r"(void measured_save_\([^\n]*\)\n\{)", r"\1\nbench_mysqli::SaveTimer timer;", code)
        boundary_count += count
        if detailed:
            for index, name in enumerate(STAGES):
                pattern = rf"(^[\w:]+ {name}\([^\n]*\)\n\{{)"
                code, count = re.subn(pattern, rf"\1\nbench_mysqli::Stage phase({index});", code, flags=re.M)
                if count:
                    seen_stages.add(name)
        if code != source:
            changed[path] = code
    assert boundary_count == 1 and {"begin_transaction", "commit", "execute_values", "prepare", "query"} <= names
    if detailed and seen_stages != STAGES.keys():
        raise ValueError(f"Missing stage hooks: {STAGES.keys() - seen_stages}")
    header = work / "one_second.hpp"
    code = ['#pragma once', '#include <chrono>', '#include <cstdio>', '#include <utility>']
    # Use declarations already included by each generated unit; include all providers for the proxies.
    for name in sorted(names):
        code.append(f'#include <scpp/mysqli/{name}.hpp>')
    code.append("""
namespace bench_mysqli {
using Clock = std::chrono::steady_clock;
inline bool active = false;
inline Clock::duration db_time{};
inline Clock::time_point begin, end;
inline int begins = 0, commits = 0;
inline Clock::duration stages[32]{};
inline int current = -1;
struct Stage {
    int index, parent;
    Clock::duration initial_db = db_time;
    Clock::time_point start = Clock::now();
    Stage(int i): index(i), parent(current) { current = i; }
    ~Stage() {
        auto orm = Clock::now() - start - (db_time - initial_db);
        stages[index] += orm;
        if (parent >= 0) stages[parent] -= orm;
        current = parent;
    }
};
struct SaveTimer {
    Clock::time_point start = Clock::now();
    SaveTimer() { active = true; }
    ~SaveTimer() {
        auto total = Clock::now() - start;
        active = false;
        using Sec = std::chrono::duration<double>;
        for (int i=0; i<32; ++i) if (stages[i].count())
            std::fprintf(stderr, "STAGE %d %.9f\\n", i, Sec(stages[i]).count());
        std::fprintf(stderr, "TIMES %.9f %.9f %.9f %d %d\\n",
                     Sec(total).count(), Sec(db_time).count(), Sec(end-begin).count(), begins, commits);
    }
};
struct CallTimer {
    Clock::time_point start = Clock::now();
    ~CallTimer() { db_time += Clock::now() - start; }
};
""")
    for name in sorted(names):
        call = f"scpp::mysqli_api::{name}(std::forward<A>(a)...)"
        code.append(f"template<class... A> inline decltype(auto) {name}(A&&... a) {{"
                    f"if (!active) return {call}; CallTimer timer;")
        if name == "begin_transaction":
            code.append("begin = timer.start; ++begins;")
        if name == "commit":
            code.append(f"auto result = {call}; end = Clock::now(); ++commits; return result;")
        else:
            code.append(f"return {call};")
        code.append("}")
    header.write_text("\n".join(code) + "\n}\n")
    for path, code in changed.items():
        path.write_text(f'#include "{header}"\n' + code)
    subprocess.run(["ninja", "--quiet", "-C", work / "native"], check=True)


def run(work, program, ddl, replay=False):
    instrument(work, replay)
    run_transactions(work, program, ddl, replay)


def run_transactions(work, program, ddl, replay):
    with temporary_db(work) as socket:
        def sql(query):
            return subprocess.check_output(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"],
                                           input=query, text=True).strip()

        def table_sizes():
            tables = ["Invoices", "InvoiceItems", "InvoiceRecipients", "InvoiceDeliveryNotes", "Customers"]
            sql("USE invoice_bench; ANALYZE TABLE " + ",".join(tables))
            rows = sql("SELECT TABLE_NAME,DATA_LENGTH,INDEX_LENGTH FROM information_schema.TABLES "
                       "WHERE TABLE_SCHEMA='invoice_bench' AND TABLE_NAME IN (" +
                       ",".join(f"'{t}'" for t in tables) + ")")
            return {name: (int(data), int(index)) for name, data, index in
                    (line.split() for line in rows.splitlines())}

        reference_counts = {"insert-parent": 67530, "update-parent": 69650, "insert-graph": 4990, "update-graph": 18080}
        for mode, initial in [("insert-parent", 65000), ("update-parent", 50000),
                              ("insert-graph", 15000), ("update-graph", 5000)]:
            n = reference_counts[mode] if replay else initial
            accepted = []
            for attempt in range(3 if replay else 35):
                sql("DROP DATABASE IF EXISTS invoice_bench; CREATE DATABASE invoice_bench; USE invoice_bench;" +
                    ddl + "INSERT INTO Customers (Name) VALUES ('Seed');")
                update = mode.startswith("update")
                graph = mode.endswith("graph")
                if update:
                    seed = f"INSERT INTO Invoices (Id,Number,CustomerName) SELECT seq,CONCAT('INV-',10000000+seq),'Benchmark customer' FROM seq_1_to_{n};"
                    if graph:
                        seed += f"INSERT INTO InvoiceItems (Id,InvoiceId,Description,Quantity) SELECT seq,1+((seq-1) DIV 3),REPEAT('d',24),1 FROM seq_1_to_{3*n};"
                    sql("USE invoice_bench;" + seed)
                before = table_sizes() if replay else {}
                result = subprocess.run([program, mode, socket, "1", str(n), "24"], capture_output=True, text=True)
                if result.returncode:
                    raise RuntimeError(result.stdout + result.stderr)
                *stage_lines, times = result.stderr.strip().splitlines()
                stages = {}
                for line in stage_lines:
                    tag, idx, sec = line.split()
                    assert tag == "STAGE"
                    stages[list(STAGES.values())[int(idx)]] = float(sec)
                label, total, db, transaction, begins, commits = times.split()
                assert (label, begins, commits) == ("TIMES", "1", "1")
                total, db, transaction = map(float, [total, db, transaction])
                match = "Number=CONCAT('REV-',10000000+Id)" if update else "CustomerName='Benchmark customer'"
                assert int(sql(f"USE invoice_bench; SELECT COUNT(*) FROM Invoices WHERE {match}")) == n
                if graph:
                    quantity = "SUM(Quantity)=7.5" if update else "SUM(Quantity)=6"
                    assert int(sql("USE invoice_bench; SELECT COUNT(*) FROM (SELECT i.Id FROM Invoices i "
                                   "JOIN InvoiceItems t ON t.InvoiceId=i.Id GROUP BY i.Id HAVING COUNT(*)=3 AND "
                                   + quantity + ") verified")) == n
                    if not update:
                        assert int(sql("USE invoice_bench; SELECT COUNT(*) FROM Invoices i "
                                       "JOIN InvoiceRecipients r ON i.Id=r.InvoiceId JOIN InvoiceDeliveryNotes d ON i.Id=d.Id "
                                       "WHERE r.CustomerId=1 AND d.Text='Benchmark delivery'")) == n
                rows = n * ((4 if update else 6) if graph else 1)
                record = dict(mode=mode, invoices=n, rows=rows, tx_s=transaction, save_s=total,
                              mysqli_s=db, orm_s=total-db, rows_s=rows/transaction, invoices_s=n/transaction)
                if replay:
                    after = table_sizes()
                    record["growth"] = {name: [a-b for a,b in zip(after[name], before[name])] for name in after}
                    record["stages"] = stages
                print(json.dumps(record), flush=True)
                if replay or 0.95 <= transaction <= 1.05:
                    accepted.append(record)
                    if len(accepted) == 3:
                        break
                else:
                    n = max(100, round(n * min(2, max(0.5, 1 / transaction)) / 10) * 10)
            if not accepted:
                raise RuntimeError(f"No in-band transaction for {mode}")
            representative = sorted(accepted, key=lambda x: x["rows_s"])[len(accepted)//2]
            print("RESULT", json.dumps(representative), "fixed_size" if replay else "in_band", len(accepted), flush=True)
