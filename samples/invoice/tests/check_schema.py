"""Check the invoice schema using a compiled sample executable."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sample = Path(__file__).resolve().parents[1]
program = Path(sys.argv[1]).resolve()


def run(directory, *options):
    return subprocess.run(
        [program, r"Omi\OpenM3\InvoiceProject", *options],
        cwd=directory, capture_output=True, text=True,
    )


good = run(sample)
assert good.returncode == 0, (good.stdout, good.stderr)
assert [line for line in good.stdout.splitlines() if line.startswith("App")] == [
    "App.Customers -> Customers",
    "App.Invoices -> Invoices",
    "App.Invoices.Items -> InvoiceItems",
    "App.Invoices.Recipients -> InvoiceRecipients",
    "App.Invoices.Customer -> Customers",
    "App.Invoices.DeliveryNote -> InvoiceDeliveryNotes",
]
assert good.stdout.count("  Id INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY (implicit)\n") == 3
assert good.stdout.count("  InvoiceId INT UNSIGNED NOT NULL\n") == 2
assert "  owner InvoiceItems.InvoiceId -> Invoices.Id\n" in good.stdout

sql = run(sample, "--sql")
assert sql.returncode == 0, (sql.stdout, sql.stderr)
assert sql.stdout.count("CREATE TABLE ") == 5
assert sql.stdout.count("`Id` INT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY") == 2
assert sql.stdout.count("`InvoiceId` INT UNSIGNED NOT NULL") == 2
assert "`Description` VARCHAR(255)," in sql.stdout
assert "FOREIGN KEY" not in sql.stdout and "REFERENCES" not in sql.stdout
assert "PRIMARY KEY (`InvoiceId`, `CustomerId`)" in sql.stdout
relation_sql = "\nCREATE TABLE `InvoiceRecipients`" + sql.stdout.split("\nCREATE TABLE `InvoiceRecipients`")[1]

def relation_snapshot():
    def column(kind, primary=False, required=False):
        return dict(type=kind, primary=primary, not_null=required or primary, auto_increment=False)
    return {
        "InvoiceRecipients": {"columns": {k: column("INT UNSIGNED", True) for k in ("InvoiceId", "CustomerId")},
                              "indexes": {"PRIMARY": ["InvoiceId", "CustomerId"], "CustomerId": ["CustomerId"]}},
        "InvoiceDeliveryNotes": {"columns": {"Id": column("INT UNSIGNED", True), "Text": column("VARCHAR(255)")}},
    }


with tempfile.TemporaryDirectory() as directory:
    models = Path(directory) / "model"
    shutil.copytree(sample / "model", models)
    invoice = models / "invoice.json"
    definition = json.loads(invoice.read_text())
    definition["properties"]["Items"]["storage"]["oneToMany"] = "InvocieId"
    invoice.write_text(json.dumps(definition))
    bad = run(directory)
    assert bad.returncode == 1, (bad.stdout, bad.stderr)
    assert bad.stdout.strip() == (
        "App.Invoices.Items: storage.oneToMany names missing property "
        "App.Invoices.Items.InvocieId on InvoiceItems"
    ), bad.stdout

    bad_sql = run(directory, "--sql")
    assert (bad_sql.returncode, bad_sql.stdout) == (1, bad.stdout)

    # Reach the child first through an additional root collection.
    shutil.copy(sample / "model" / "invoice.json", invoice)
    root = models / "app.json"
    app = json.loads(root.read_text())
    app["properties"] = {"AllItems": {"type.name": "InvoiceItem", "type.list": True},
                         **app["properties"]}
    root.write_text(json.dumps(app))
    item = models / "invoice_item.json"
    definition = json.loads(item.read_text())
    definition["storage"]["table"] = "Invoice`Lines"
    item.write_text(json.dumps(definition))
    reordered = run(directory, "--sql")
    assert reordered.returncode == 0, (reordered.stdout, reordered.stderr)
    assert reordered.stdout.count("CREATE TABLE `Invoice``Lines`") == 1
    assert reordered.stdout.index("CREATE TABLE `Invoices`") < reordered.stdout.index("CREATE TABLE `Invoice``Lines`")

    definition["properties"]["Id"] = {"type.name": "integer"}
    owner = definition["properties"]["InvoiceId"]
    owner["required"] = False
    item.write_text(json.dumps(definition))
    explicit = run(directory, "--sql")
    assert explicit.returncode == 0, explicit.stdout
    assert explicit.stdout.count("AUTO_INCREMENT") == 1
    assert "`Id` INT UNSIGNED NOT NULL PRIMARY KEY" in explicit.stdout
    assert "`InvoiceId` INT UNSIGNED NOT NULL" in explicit.stdout
    owner["storage"]["notnull"] = False
    item.write_text(json.dumps(definition))
    nullable = run(directory, "--sql")
    assert nullable.returncode == 0 and "`InvoiceId` INT UNSIGNED," in nullable.stdout
    owner["storage"]["notnull"] = "false"
    item.write_text(json.dumps(definition))
    invalid = run(directory, "--sql")
    assert invalid.returncode == 1 and "InvoiceItem.InvoiceId.storage.notnull" in invalid.stdout

with tempfile.TemporaryDirectory() as directory:
    snapshot = Path(directory) / "existing.json"
    old = json.loads((sample / "snapshots/invoice-before-identity.json").read_text())
    tables = old["tables"]
    tables["Legacy"] = {"columns": {"OldValue": {"type": "TEXT"}}}
    tables["Customers"]["columns"]["LegacyCode"] = {"type": "TEXT"}
    tables["Invoices"]["indexes"] = {"invoice_lookup": ["Number", "IssueDate"]}
    tables["Customers"]["indexes"] = {"keep_legacy_code": ["LegacyCode"]}
    snapshot.write_text(json.dumps(old))
    sync = run(sample, "--sync", str(snapshot))
    assert sync.returncode == 0, (sync.stdout, sync.stderr)
    assert sync.stdout == (
        "ALTER TABLE `Customers`\n  MODIFY COLUMN `Id` INT UNSIGNED NOT NULL AUTO_INCREMENT;\n\n"
        "CREATE SEQUENCE `Invoice_Id_seq` START WITH 8001 INCREMENT BY 1 MAXVALUE 4294967295 NOCYCLE;\n\n"
        "ALTER TABLE `Invoices`\n  MODIFY COLUMN `Id` INT UNSIGNED NOT NULL DEFAULT (NEXT VALUE FOR `Invoice_Id_seq`),\n"
        "  ADD COLUMN `CustomerId` INT UNSIGNED,\n  ADD INDEX `CustomerId` (`CustomerId`);\n\n"
        "ALTER TABLE `InvoiceItems`\n  MODIFY COLUMN `Id` INT UNSIGNED NOT NULL AUTO_INCREMENT,\n"
        "  MODIFY COLUMN `InvoiceId` INT UNSIGNED NOT NULL;\n"
    ) + relation_sql
    tables.update(relation_snapshot())
    tables["Invoices"]["columns"]["CustomerId"] = dict(type="INT UNSIGNED", primary=False, not_null=False, auto_increment=False)
    tables["Invoices"]["indexes"]["CustomerId"] = ["CustomerId"]
    for columns in (table["columns"] for table in tables.values()):
        for column in columns.values():
            if column.get("type") == "INT":
                column["type"] = "INT UNSIGNED"
                del column["min_value"]
    for name in ("Customers", "Invoices", "InvoiceItems"):
        tables[name]["columns"]["Id"]["auto_increment"] = True
    tables["Invoices"]["columns"]["Id"].update(auto_increment=False, default_sequence="Invoice_Id_seq")
    old["sequences"] = {"Invoice_Id_seq": {"increment": 1, "cycle": False, "max_value": 4294967295}}
    owner = tables["InvoiceItems"]["columns"]["InvoiceId"]
    owner["not_null"] = True
    snapshot.write_text(json.dumps(old))
    current = run(sample, "--sync", str(snapshot))
    assert (current.returncode, current.stdout) == (0, "")
    old["sequences"]["Invoice_Id_seq"]["max_value"] = 2147483647
    snapshot.write_text(json.dumps(old))
    assert run(sample, "--sync", str(snapshot)).stdout == "ALTER SEQUENCE `Invoice_Id_seq` MAXVALUE 4294967295;\n"
    old["sequences"]["Invoice_Id_seq"]["max_value"] = 4294967295
    owner.update(type="INT", min_value=-1)
    snapshot.write_text(json.dumps(old))
    assert "nonnegative min_value" in run(sample, "--sync", str(snapshot)).stdout
    owner["type"] = "INT UNSIGNED"
    del owner["min_value"]
    owner["not_null"] = False
    owner["default"] = 1
    snapshot.write_text(json.dumps(old))
    unsupported = run(sample, "--sync", str(snapshot))
    assert unsupported.returncode == 1
    assert unsupported.stdout.strip() == "Unsupported column attributes at InvoiceItems.InvoiceId"

partial = json.loads((sample / "snapshots/invoice-partial.json").read_text())
with tempfile.TemporaryDirectory() as directory:
    snapshot = Path(directory) / "partial.json"

    def preview():
        snapshot.write_text(json.dumps(partial))
        return run(sample, "--sync", str(snapshot))

    additive = preview()
    assert additive.returncode == 0, additive.stdout
    customer_sql = sql.stdout.split("\n\n", 1)[0]
    assert additive.stdout == (
        customer_sql + "\n\nALTER TABLE `Invoices`\n"
        "  ADD COLUMN `DueDate` DATE,\n  ADD COLUMN `CustomerId` INT UNSIGNED,\n  ADD INDEX `Number` (`Number`),\n  ADD INDEX `CustomerId` (`CustomerId`);\n"
    ) + relation_sql
    tables = partial["tables"]
    tables.update(relation_snapshot())
    tables["Invoices"]["columns"]["CustomerId"] = dict(type="INT UNSIGNED", primary=False, not_null=False, auto_increment=False)
    tables["Invoices"]["indexes"]["CustomerId"] = ["CustomerId"]
    full = json.loads((sample / "snapshots/invoice-before-identity.json").read_text())["tables"]
    tables["Customers"] = full["Customers"]
    tables["Customers"]["columns"]["Id"]["type"] = "INT UNSIGNED"
    tables["Customers"]["columns"]["Id"]["auto_increment"] = True
    tables["Invoices"]["columns"]["DueDate"] = full["Invoices"]["columns"]["DueDate"]
    indexes = tables["Invoices"]["indexes"]
    indexes["Number"] = ["Number"]
    replay = preview()
    assert (replay.returncode, replay.stdout) == (0, "")
    indexes["Number"] = ["ExternalCode"]
    conflict = preview()
    assert conflict.returncode == 1 and "different columns" in conflict.stdout
    del indexes["Number"]
    del tables["InvoiceItems"]["indexes"]
    missing_indexes = preview()
    assert missing_indexes.returncode == 0 and "ADD INDEX `InvoiceId` (`InvoiceId`)" in missing_indexes.stdout
    tables["Customers"]["columns"]["Id"]["primary"] = False
    primary = preview()
    assert primary.returncode == 0 and "ADD PRIMARY KEY (`Id`)" in primary.stdout
    del tables["Customers"]["columns"]["Id"]
    tables["Customers"]["columns"]["Name"]["primary"] = True
    collision = preview()
    assert collision.returncode == 1 and "Existing primary key on Customers.Name" in collision.stdout
    partial["tables"] = {}
    partial["sequences"] = {}
    empty = preview()
    assert empty.returncode == 0 and empty.stdout == sql.stdout

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "cutover.json"
    before = json.loads((sample / "snapshots/invoice-before-sequence.json").read_text())
    def cutover():
        path.write_text(json.dumps(before))
        return run(sample, "--sync", str(path))

    result = cutover()
    assert result.returncode == 0 and result.stdout == (
        "CREATE SEQUENCE `Invoice_Id_seq` START WITH 8010 INCREMENT BY 1 MAXVALUE 4294967295 NOCYCLE;\n\n"
        "ALTER TABLE `Invoices`\n  MODIFY COLUMN `Id` INT UNSIGNED NOT NULL DEFAULT (NEXT VALUE FOR `Invoice_Id_seq`),\n"
        "  ADD COLUMN `CustomerId` INT UNSIGNED,\n  ADD INDEX `CustomerId` (`CustomerId`);\n"
    ) + relation_sql
    before["tables"].update(relation_snapshot())
    table = before["tables"]["Invoices"]
    table["columns"]["CustomerId"] = dict(type="INT UNSIGNED", primary=False, not_null=False, auto_increment=False)
    table.setdefault("indexes", {})["CustomerId"] = ["CustomerId"]
    table["max_id"] = 9000
    assert "START WITH 9001" in cutover().stdout
    del table["max_id"]
    assert cutover().returncode == 1
    table["max_id"] = 0
    table["next_auto_increment"] = 1
    assert "START WITH 1 " in cutover().stdout
    before["sequences"] = old["sequences"]
    assert "SELECT SETVAL(`Invoice_Id_seq`, 1, FALSE)" in cutover().stdout
    table["columns"]["Id"].update(auto_increment=False, default_sequence="Invoice_Id_seq")
    result = cutover()
    assert (result.returncode, result.stdout) == (0, "")

# The same declaration is reached twice in one process. A use-site override
# applies only below that edge, including when it explicitly sets false.
with tempfile.TemporaryDirectory() as directory:
    models = Path(directory) / "model"
    shutil.copytree(sample / "model", models)
    app_path = models / "app.json"
    app = json.loads(app_path.read_text())
    props = app["properties"]
    props["OtherItems"] = {"type.name": "InvoiceItem", "type.list": True}
    path = "App.Invoices.Items.Quantity"
    other = "App.OtherItems.Quantity"

    def resolve():
        app_path.write_text(json.dumps(app))
        result = run(directory, "--resolve", path, other, path)
        assert result.returncode == 0, result.stdout
        return [line.rsplit("=", 1)[1] for line in result.stdout.splitlines()]

    assert resolve() == ["true", "false", "true"]
    misspelled = run(directory, "--resolve", "App.Invoices.Items.Quantitty")
    assert misspelled.returncode == 1 and "App.Invoices.Items.Quantitty" in misspelled.stdout
    assert "on InvoiceItem" in misspelled.stdout
    payload = Path(directory) / "payload.json"
    payload.write_text(json.dumps({"Invoices": [{"Id": 1, "Items": [{"Description": "Line"}]}]}))
    required = run(directory, "--plan-writes", str(payload))
    assert required.returncode == 1 and "Missing App.Invoices[0].Items[0].Quantity" in required.stdout, required.stdout
    quantity_json = models / "invoice_item.json"
    item = json.loads(quantity_json.read_text())
    item["properties"]["Quantity"]["required"] = True
    quantity_json.write_text(json.dumps(item))
    props["Invoices"]["properties"]["Items"]["properties"]["Quantity"]["required"] = False
    assert resolve() == ["false", "true", "false"]

    # Write previews use compiled model reflection even if loose model JSON differs.
    reflected = run(directory, "--plan-writes", str(payload))
    assert reflected.returncode == 1 and "Missing App.Invoices[0].Items[0].Quantity" in reflected.stdout
