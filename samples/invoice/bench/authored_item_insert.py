"""Compare two timed full-save executables against the same disposable invoice database."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from temporary_db import temporary_db


def verify(sql, published, parents, items):
    expected = parents * items
    assert len(published) == expected
    stored = sql("SELECT CONCAT(t.Description,' ',t.Id,' ',t.InvoiceId) FROM InvoiceItems t "
                 "JOIN Invoices i ON i.Id=t.InvoiceId "
                 "JOIN InvoiceDeliveryNotes d ON d.Id=i.Id AND d.Text=i.Number "
                 "JOIN InvoiceRecipients r ON r.InvoiceId=i.Id AND r.CustomerId=1 "
                 "WHERE i.CustomerName='Benchmark' "
                 f"AND i.Number=CONCAT('INV-',CAST(t.Description AS UNSIGNED) DIV {items}) "
                 f"AND t.Quantity=1+MOD(CAST(t.Description AS UNSIGNED),{items}) "
                 f"AND (t.UnitPrice <=> IF(MOD(CAST(t.Description AS UNSIGNED),{items})=1,1.25,NULL)) "
                 "ORDER BY CAST(t.Description AS UNSIGNED)").splitlines()
    assert published == stored
    assert [int(row.split()[0]) for row in published] == list(range(expected))
    counts = sql("SELECT (SELECT COUNT(*) FROM Invoices),(SELECT COUNT(*) FROM InvoiceItems),"
                 "(SELECT COUNT(*) FROM InvoiceDeliveryNotes),(SELECT COUNT(*) FROM InvoiceRecipients)")
    assert list(map(int, counts.split())) == [parents, expected, parents, parents]


def run(baseline, candidate, invoice, trials):
    sample = Path(__file__).resolve().parents[1]
    ddl = subprocess.check_output([invoice, r"Omi\OpenM3\InvoiceProject", "--sql"], cwd=sample, text=True)
    with tempfile.TemporaryDirectory() as directory, temporary_db(Path(directory)) as socket:
        command = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"]
        subprocess.run(command, input="CREATE DATABASE invoice_bench", text=True, check=True)

        def sql(statement):
            return subprocess.check_output(command, input="USE invoice_bench; " + statement, text=True).strip()

        sql(ddl + "INSERT INTO Customers (Name) VALUES ('Seed')")
        variants = [("multi", baseline), ("candidate", candidate)]
        for parents, items in [(1, 1), (1, 3), (10, 3), (167, 3), (250, 3), (2000, 3)]:
            for trial in range(trials + 1):
                for name, program in (variants if trial % 2 == 0 else variants[::-1]):
                    sql("TRUNCATE TABLE InvoiceItems; TRUNCATE TABLE InvoiceDeliveryNotes; "
                        "TRUNCATE TABLE InvoiceRecipients; TRUNCATE TABLE Invoices; "
                        "ALTER SEQUENCE Invoice_Id_seq RESTART WITH 17")
                    result = subprocess.run([program, socket, str(parents), str(items)], capture_output=True, text=True)
                    if result.returncode:
                        raise RuntimeError(result.stdout + result.stderr)
                    label, total, db, tx, begins, commits = result.stderr.split()
                    assert (label, begins, commits) == ("TIMES", "1", "1")
                    verify(sql, result.stdout.splitlines(), parents, items)
                    if trial:
                        print(json.dumps(dict(parents=parents, items=parents*items, trial=trial, variant=name,
                                              save_ms=float(total)*1000, mysqli_ms=float(db)*1000,
                                              orm_ms=(float(total)-float(db))*1000, tx_ms=float(tx)*1000)), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("baseline", "candidate", "invoice"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--trials", type=int, default=30)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("Use a positive number of trials")
    run(args.baseline.resolve(), args.candidate.resolve(), args.invoice.resolve(), args.trials)
