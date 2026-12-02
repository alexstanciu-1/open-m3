"""Measure existing graph saves, with a separate slow-log replay for actual read counts."""
from collections import Counter
import json
import statistics
import subprocess

from one_second import instrument
from temporary_db import temporary_db


def seed_items(sql, count):
    sql("TRUNCATE TABLE InvoiceItems; INSERT INTO InvoiceItems (Id, InvoiceId, Description, Quantity) "
        f"SELECT seq, 1 + ((seq-1) DIV 5), 'Original', 1 FROM seq_1_to_{5*count}")


def verify(sql, count, scenario):
    quantity = "IF(slot IN (1,3,4),2,1)" if scenario == "mixed" else "IF(slot<5,2,1)"
    description = "IF(slot=2,'Edited','Original')" if scenario == "mixed" else "'Original'"
    price = "IF(slot=3,3,NULL)" if scenario == "mixed" else "NULL"
    keep = 4 if scenario == "replace" else 5
    matches = sql(f"""SELECT COUNT(*), SUM(
        (Id <= {5*count} AND InvoiceId=1+((Id-1) DIV 5) AND slot <= {keep}
          AND Quantity={quantity} AND Description={description} AND (UnitPrice <=> {price}))
        OR (Id > {5*count} AND Description='Added' AND Quantity=4 AND UnitPrice IS NULL
          AND {int(scenario == 'replace')}=1))
        FROM (SELECT i.*, 1+MOD(Id-1,5) AS slot FROM InvoiceItems i) t""")
    assert list(map(int, matches.split())) == [5*count, 5*count], matches
    assert int(sql("SELECT COUNT(*) FROM (SELECT InvoiceId FROM InvoiceItems GROUP BY InvoiceId "
                   "HAVING COUNT(*)=5) owners JOIN Invoices ON Id=InvoiceId")) == count


def read_counts(sql, connection):
    counts = Counter()
    rows = Counter()
    for line in sql("SELECT sql_text,rows_sent FROM mysql.slow_log "
                    f"WHERE thread_id={int(connection)} AND sql_text LIKE 'SELECT%FOR UPDATE'").splitlines():
        query, returned = line.rsplit("\t", 1)
        query = query.replace("`", "")
        if query.startswith("SELECT InvoiceId,Id FROM InvoiceItems"):
            name = "membership"
        elif query.startswith("SELECT Id FROM Invoices "):
            name = "parent"
        elif query.startswith("SELECT Id FROM InvoiceItems "):
            name = "item_owner"
        else:
            raise ValueError(f"Unclassified locking query: {query}")
        counts[name] += 1
        rows[name] += int(returned)
    return {name: [counts[name], rows[name]] for name in ("parent", "item_owner", "membership")}


def run(work, program, ddl, trials):
    instrument(work, detailed=False)
    scenarios = ["quantity", "mixed", "replace"]
    with temporary_db(work) as socket:
        command = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"]

        def sql(statement):
            return subprocess.check_output(command, input="USE invoice_bench; " + statement, text=True).strip()

        subprocess.run(command, input="CREATE DATABASE invoice_bench", text=True, check=True)
        sql(ddl + "INSERT INTO Customers (Name) VALUES ('Seed'); SET GLOBAL log_output='TABLE'; "
            "SET GLOBAL long_query_time=0")
        for count in (1, 10, 250, 2000):
            sql("TRUNCATE TABLE Invoices; TRUNCATE TABLE InvoiceRecipients; TRUNCATE TABLE InvoiceDeliveryNotes; "
                f"INSERT INTO Invoices (Id,Number,CustomerName) SELECT seq, seq, 'Customer' FROM seq_1_to_{count}; "
                "INSERT INTO InvoiceRecipients SELECT Id,1 FROM Invoices; "
                "INSERT INTO InvoiceDeliveryNotes SELECT Id,'Note' FROM Invoices")
            observations = {name: [] for name in scenarios}
            audits = {}
            for trial in range(trials + 1):
                order = trial % len(scenarios)
                for name in scenarios[order:] + scenarios[:order]:
                    seed_items(sql, count)
                    if trial == 0:
                        sql("SET GLOBAL slow_query_log=ON")
                    result = subprocess.run([program, name, socket, str(count)], capture_output=True, text=True)
                    if result.returncode:
                        raise RuntimeError(result.stdout + result.stderr)
                    if trial == 0:
                        sql("SET GLOBAL slow_query_log=OFF")
                        audits[name] = read_counts(sql, result.stdout.strip())
                        audit = audits[name]
                        owner_batches = (count + 499) // 500
                        assert audit["parent"] == [owner_batches, count], audit
                        if name == "replace":
                            assert audit["membership"] == [owner_batches, 5*count], audit
                            assert audit["item_owner"] == [0, 0], audit
                        else:
                            assert audit["membership"] == [0, 0], audit
                            assert audit["item_owner"] == [(4*count + 499) // 500, 4*count], audit
                    else:
                        label, total, db, tx, begins, commits = result.stderr.split()
                        assert (label, begins, commits) == ("TIMES", "1", "1")
                        total, db, tx = [1000*float(x) for x in (total, db, tx)]
                        observations[name].append((total, tx, db, total-db, 100*(total-db)/total))
                    verify(sql, count, name)
            for name in scenarios:
                medians = map(statistics.median, zip(*observations[name]))
                print(json.dumps(dict(invoices=count, scenario=name, trials=trials, reads=audits[name],
                                      **dict(zip(("save_ms", "tx_ms", "mysqli_ms", "orm_ms", "orm_pct"), medians)))),
                      flush=True)
