"""Validate the billing fixture and optionally exercise its read paths on disposable MariaDB."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sample = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reader", type=Path, help="compiled OpenM3 model-reader")
parser.add_argument("--db", action="store_true", help="run the disposable MariaDB workload")
parser.add_argument("--ddl", action="store_true", help="print the fresh DDL, indexes and entry initialization")
args = parser.parse_args()
files = sorted((sample / "model").glob("*.model"))
models = {m["name"]: m["properties"] for m in (json.loads(p.read_bytes()) for p in files)}
assert len(models) == len(files)
owned, routes = Counter(), Counter()
nearest = {}


def walk(name, ancestors):
    """Count named record hops with an owned prefix and at most one terminal reference."""
    owner_depth = len(ancestors) - 1
    nearest[name] = min(owner_depth, nearest.get(name, owner_depth))
    for field in models[name].values():
        target = field["type"]
        if target not in models:
            continue
        if field.get("struct.weakref"):
            home = models["App"][field["struct.target"]]
            assert home.get("type.list") and home["type"] == target
        if target in ancestors:
            assert field.get("struct.weakref"), (name, target)
            continue
        depth = len(ancestors)
        routes[depth] += 1
        if not field.get("struct.weakref"):
            owned[depth] += 1
            walk(target, ancestors | {target})


walk("App", {"App"})
assert nearest.keys() == models.keys(), models.keys() - nearest.keys()
# Count a declaration once at its shortest owned path. Count the named property
# itself as the last hop, so App.Invoices.Issued.Buyer.Name is at depth four.
property_counts = Counter()
for name, owner_depth in nearest.items():
    property_counts[owner_depth + 1] += len(models[name])
shallow_count = sum(count for depth, count in property_counts.items() if depth <= 4)
assert len(models) * 5 > 4 * 118 and shallow_count * 5 > 4 * 1948
with tempfile.TemporaryDirectory(prefix="om3-billing-") as directory:
    work = Path(directory)
    manifest = work / "manifest.json"
    manifest.write_text(json.dumps(list(map(str, files))))

    def preview(mode):
        return subprocess.check_output([args.reader.resolve(), mode, "App", r"OpenM3\Billing", manifest], text=True)

    mapping = json.loads(preview("--table-paths"))
    records = {row[0]: row for row in json.loads(preview("--occurrence-storage"))}
    assert records["App.Invoices.Customer"][1] == "Customers"
    assert records["App.Invoices.Lines.Product"][1] == "Products"
    assert records["App.Payments.Allocations.Invoice"][1] == "Invoices"
    ddl = preview("--occurrence-ddl")
    assert "FOREIGN KEY" not in ddl.upper()
    schema = ddl + (sample / "indexes.sql").read_text() + preview("--entry-init")
    if args.ddl:
        print(schema)
    else:
        print(f"{len(models)} types, {sum(map(len, models.values()))} properties, "
              f"{len(models['App'])} root collections, {len(mapping['by_table'])} tables")
        print(f"{shallow_count} unique properties through hop four: {dict(sorted(property_counts.items()))}")
        for depth in sorted(routes):
            print(f"depth {depth}: {owned[depth]} owned / {routes[depth]} total")
    if args.db:
        sys.path.insert(0, str(sample.parent / "invoice/bench"))
        from temporary_db import temporary_db

        with temporary_db(work) as socket:
            cli = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-B", "-N"]
            subprocess.run(cli, input="CREATE DATABASE billing;", text=True, check=True)
            cli.append("billing")

            def query(sql):
                return subprocess.check_output(cli, input=sql, text=True).strip()

            query(schema)
            query((sample / "workload.sql").read_text())
            counts = query("SELECT (SELECT COUNT(*) FROM Invoices),(SELECT COUNT(*) FROM Invoices_Lines)")
            assert counts == "10000\t30000", counts
            trail = query("SELECT o.Title,q.Number,c.Number,i.Number FROM Invoices i "
                          "JOIN Contracts c ON c.Id=i.ContractId JOIN Quotes q ON q.Id=c.SignedQuoteId "
                          "JOIN Opportunities o ON o.Id=q.OpportunityId JOIN Leads l ON l.Id=o.LeadId "
                          "WHERE i.Id=1 AND i.CustomerId=c.CustomerId AND i.CustomerId=q.CustomerId "
                          "AND i.CustomerId=o.CustomerId AND i.CustomerId=l.ConvertedCustomerId")
            assert trail == "Support renewal\tQ-1\tC-2025-1\tINV-1", trail
            service = query("SELECT o.Number,l.Description,r.Number,e.BillableQuantity,e.UnitCode,c.Number "
                            "FROM ServiceReports r JOIN Orders o ON o.Id=r.OrderId "
                            "JOIN Orders_Lines l ON l.SalesOrderId=o.Id AND l.Position=1 "
                            "JOIN ServiceReports_Lines e ON e.ServiceReportId=r.Id "
                            "JOIN Contracts c ON c.Id=r.ContractId AND c.Id=o.ContractId "
                            "WHERE r.CustomerId=o.CustomerId AND r.Id=1")
            assert service == "SO-1\tAnnual support\tSR-1\t3.0000\tHUR\tC-2025-1", service
            balance = query("SELECT i.GrossAmount,i.OpenAmount,SUM(a.Amount) FROM Invoices i "
                            "JOIN Payments_Allocations a ON a.InvoiceId=i.Id WHERE i.Id=1 "
                            "GROUP BY i.Id,i.GrossAmount,i.OpenAmount")
            assert balance == "360.0000\t300.0000\t60.0000", balance
            names = query("SELECT i.BuyerName,s.Name,c.DisplayName,l.ItemName,p.Name FROM Invoices i "
                          "JOIN Invoices_Issued d ON d.InvoiceId=i.Id JOIN Invoices_Issued_Buyer s ON s.IssuedDetailId=d.Id "
                          "JOIN Customers c ON c.Id=i.CustomerId JOIN Invoices_Lines l ON l.InvoiceId=i.Id "
                          "JOIN Products p ON p.Id=l.ProductId WHERE i.Id=1 AND l.Position=1")
            assert names == "Buyer 1\tBuyer 1\tRenamed buyer\tSupport\tRenamed product", names
            reads = [
                ("customer statement", "Invoices", "ix_customer_statement",
                 "SELECT Id,Number,IssueDate,OpenAmount FROM Invoices WHERE SellerId=1 AND CustomerId=1 "
                 "ORDER BY IssueDate DESC,Id DESC LIMIT 25"),
                ("due queue", "Invoices", "ix_invoice_due",
                 "SELECT Id,Number,CustomerId,OpenAmount FROM Invoices WHERE SellerId=1 AND Status='open' "
                 "AND DueDate<='2025-08-31' ORDER BY DueDate,Id LIMIT 25"),
                ("invoice detail lines", "Invoices_Lines", "uq_invoice_position",
                 "SELECT Position,ItemName,Quantity,NetAmount FROM Invoices_Lines WHERE InvoiceId=1 ORDER BY Position"),
            ]
            for name, table, index, sql in reads:
                plan = query("EXPLAIN " + sql).splitlines()
                assert len(plan) == 1, plan
                row = plan[0].split("\t")
                assert row[2] == table and row[5] == index and "filesort" not in row[-1].lower(), plan
                assert query(sql), name
                print(f"{name}: {table} via {index}, access {row[3]}, no filesort", file=sys.stderr)
