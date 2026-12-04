"""Fresh invoice read fixture and its independent MariaDB result oracle."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sample = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(sample / "bench"))
from generated_app import build_app, stage_app
from temporary_db import temporary_db


def model_inputs(work):
    files = []
    for path in sorted((sample / "model").glob("*.json")):
        data = json.loads(path.read_bytes())
        props = data["properties"]
        if data["name"] == "App":
            props["ArchivedCustomers"] = props["Customers"]
        elif data["name"] == "Invoice":
            props["Recipients"]["struct.target"] = "ArchivedCustomers"
        elif data["name"] == "Address":
            props["Notes"] = {"type": "DeliveryNote", "type.list": True, "struct.sub": True}
        target = work / path.name
        target.write_text(json.dumps(data))
        files.append(str(target))
    manifest = work / "files.json"
    manifest.write_text(json.dumps(files))
    return manifest


def build_fixture(work):
    app, entry = stage_app(sample.parents[1], work)
    entry.write_text(Path(__file__).with_name("occurrence_common.phs").read_text() +
                     Path(__file__).with_suffix(".phs").read_text().replace(
                         "OpenM3Query::use_connection($db);", "OpenM3Query::use_connection($db);\nverify_common_page();"))
    staged = app / "samples/invoice"
    (staged / "writer-storage.json").write_text('{"layout":"occurrence"}')
    models = staged / "src/model"
    for filename, old, new in [
        ("app", "    Customers: {", '    ArchivedCustomers: { type: "Customer", "type.list": true },\n    Customers: {'),
        ("app", '    Customers: { type: "Customer", "type.list": true, "struct.sub": true },',
         '    Customers: { type: "Customer", "type.list": true, "struct.sub": true, '
         'properties: { Email: { required: true }, Address: { properties: { Street: { required: true } } } } },'),
        ("address", "properties: {", 'properties: { Notes: { type: "DeliveryNote", "type.list": true, "struct.sub": true },'),
        ("customer", 'Address: { type: "Address", "struct.sub": true }', 'Address: { type: "Address" }'),
        ("invoice", '"struct.target": "Customers"', '"struct.target": "ArchivedCustomers"'),
    ]:
        path = models / (filename + ".model")
        source = path.read_text()
        assert old in source
        path.write_text(source.replace(old, new, 1))
    return models / "invoice.model"


def run(reader, invoice, work, compiler, provider):
    manifest = model_inputs(work)

    def schema(mode):
        return subprocess.check_output([reader, mode, "App", r"Omi\OpenM3\InvoiceProject", manifest], text=True)

    mapping = {row[0]: row[1:7] for row in json.loads(schema("--occurrence-storage"))}
    assert mapping["App.Invoices.Customer"][0] == "Customers"
    assert mapping["App.Invoices.Recipients"][:5] == [
        "ArchivedCustomers", "Id", "InvoiceId", "Invoices_Recipients", "CustomerId"]
    with temporary_db(work) as socket:
        cli = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"]
        subprocess.run(cli, input="CREATE DATABASE invoice_read; CREATE DATABASE legacy_read;", text=True, check=True)

        def sql(statement):
            return subprocess.check_output([*cli, "invoice_read"], input=statement, text=True).splitlines()

        ddl = subprocess.check_output([invoice, r"Omi\OpenM3\InvoiceProject", "--sql"], cwd=sample, text=True)
        legacy = subprocess.check_output([*cli, "legacy_read"], text=True, input=ddl + """
            INSERT INTO Customers (Id,Name) VALUES (10,'current'),(20,'archive');
            INSERT INTO Invoices (Id,Number,CustomerName,CustomerId) VALUES
                (7,'A','current',10),(11,'B','empty',NULL);
            INSERT INTO InvoiceDeliveryNotes (Id,Text) VALUES (7,'delivery');
            INSERT INTO InvoiceItems (Id,InvoiceId,Description,Quantity) VALUES (301,7,'item',4);
            INSERT INTO InvoiceRecipients (InvoiceId,CustomerId) VALUES (7,20);
            SELECT i.Id,c.Id,d.Id,r.Id,t.Id FROM Invoices i
            LEFT JOIN Customers c ON c.Id=i.CustomerId
            LEFT JOIN InvoiceDeliveryNotes d ON d.Id=i.Id
            LEFT JOIN InvoiceRecipients j ON j.InvoiceId=i.Id LEFT JOIN Customers r ON r.Id=j.CustomerId
            LEFT JOIN InvoiceItems t ON t.InvoiceId=i.Id ORDER BY i.Id;
        """).splitlines()
        assert legacy == ["7\t10\t7\t20\t301", "11\tNULL\tNULL\tNULL\tNULL"], legacy

        sql(schema("--occurrence-ddl") + schema("--entry-init"))
        sql("""
            INSERT INTO Customers (Id,Name) VALUES (10,'current');
            INSERT INTO ArchivedCustomers (Id,Name) VALUES (20,'archive');
            INSERT INTO Invoices (Id,Number,CustomerName,CustomerId) VALUES
                (7,'A','current',10),(11,'B','empty',NULL);
            INSERT INTO Customers_Address (Id,CustomerId,Street) VALUES (101,10,'Customer St');
            INSERT INTO Invoices_Address (Id,InvoiceId,Street) VALUES (102,7,'Invoice St');
            INSERT INTO Customers_Address_Notes (Id,AddressId,Text) VALUES (201,101,'customer note');
            INSERT INTO Invoices_Address_Notes (Id,AddressId,Text) VALUES (202,102,'invoice note');
            INSERT INTO Invoices_DeliveryNote (Id,InvoiceId,Text) VALUES (203,7,'delivery');
            INSERT INTO Invoices_Items (Id,InvoiceId,Description,Quantity) VALUES (301,7,'item',4);
            INSERT INTO Invoices_Recipients (InvoiceId,CustomerId) VALUES (7,20);
        """)
        rows = sql("""
            SELECT i.Id,c.Id,ca.Id,ca.Street,cn.Id,ia.Id,ia.Street,n.Id,d.Id,r.Id,r.Name,t.Id
            FROM Invoices i LEFT JOIN Customers c ON c.Id=i.CustomerId
            LEFT JOIN Customers_Address ca ON ca.CustomerId=c.Id
            LEFT JOIN Customers_Address_Notes cn ON cn.AddressId=ca.Id
            LEFT JOIN Invoices_Address ia ON ia.InvoiceId=i.Id
            LEFT JOIN Invoices_Address_Notes n ON n.AddressId=ia.Id
            LEFT JOIN Invoices_DeliveryNote d ON d.InvoiceId=i.Id
            LEFT JOIN Invoices_Recipients j ON j.InvoiceId=i.Id
            LEFT JOIN ArchivedCustomers r ON r.Id=j.CustomerId
            LEFT JOIN Invoices_Items t ON t.InvoiceId=i.Id ORDER BY i.Id
        """)
        assert rows == ["7\t10\t101\tCustomer St\t201\t102\tInvoice St\t202\t203\t20\tarchive\t301",
                        "\t".join(["11", *(["NULL"] * 11)])], rows
        legacy_work = work / "legacy"
        _, legacy_entry = stage_app(sample.parents[1], legacy_work)
        legacy_entry.write_text(Path(__file__).with_name("occurrence_common.phs").read_text() + """
$args = cli_arguments();
$db = new mysqli("localhost", "root", "", "legacy_read", 0, $args[1]);
OpenM3Query::use_connection($db);
verify_common_page();
return 0;
""")
        subprocess.run([build_app(legacy_work, compiler, reader, provider), socket], check=True)
        sql("UPDATE `$App` SET Misc_Scalar='persisted' WHERE Id=1")
        invoice_model = build_fixture(work)
        split = build_app(work, compiler, reader, provider)
        subprocess.run([split, socket, "split"], check=True)
        sql("UPDATE Customers_Address SET Street=NULL WHERE Id=101")
        subprocess.run([split, socket, "refinement"], check=True)
        sql("UPDATE Customers_Address SET Street='Customer St' WHERE Id=101")
        invoice_model.write_text(invoice_model.read_text().replace('"struct.target": "ArchivedCustomers"',
                                                                  '"struct.target": "Customers"'))
        sql("UPDATE Invoices_Recipients SET CustomerId=10 WHERE InvoiceId=7;")
        shared = build_app(work, compiler, reader, provider)
        subprocess.run([shared, socket, "shared"], check=True)
        sql("DELETE FROM `$App` WHERE Id=1")
        subprocess.run([shared, socket, "shared"], check=True)
        print("Fresh invoice SQL oracle passed for both address homes, nested notes, split targets and empty invoice.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="om3-occ-read-") as directory:
        run(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(directory),
            Path(sys.argv[3]).resolve(), Path(sys.argv[4]).resolve())
