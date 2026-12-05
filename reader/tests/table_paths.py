"""Verify the offline table-path mapping with a compiled model-reader."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

reader = Path(sys.argv[1]).resolve()
invoice_models = Path(__file__).resolve().parents[2] / "samples/invoice/model"


def run(files, namespace, work, *errors):
    manifest = work / "files.json"
    manifest.write_text(json.dumps([str(file) for file in files]))
    result = subprocess.run([reader, "--table-paths", "App", namespace, manifest], text=True, capture_output=True)
    if errors:
        assert result.returncode and not result.stdout, result
        assert all(error in result.stderr for error in errors), result.stderr
        return
    assert result.returncode == 0, result.stderr
    maps = json.loads(result.stdout)
    assert maps["by_table"] == {table: path for path, table in maps["by_path"].items()}
    assert len(maps["by_table"]) == len(maps["by_path"])
    return maps["by_path"]


with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    invoice = run(sorted(invoice_models.glob("*.json")), r"Omi\OpenM3\InvoiceProject", work)
    assert invoice == {"App": "$App", "App.Customers": "Customers", "App.Invoices": "Invoices",
                       "App.Customers.Address": "Customers_Address", "App.Invoices.Address": "Invoices_Address",
                       "App.Customers.Address.Notes": "Customers_Address_Notes",
                       "App.Invoices.Address.Notes": "Invoices_Address_Notes",
                       "App.Invoices.Items": "Invoices_Items", "App.Invoices.DeliveryNote": "Invoices_DeliveryNote",
                       "App.Invoices.Recipients": "Invoices_Recipients"}

    def fixture(models, *errors):
        files = []
        for name, properties in models.items():
            path = work / f"{name}.json"
            path.write_text(json.dumps({"name": name, "namespace": "Test", "properties": properties}))
            files.append(path)
        return run(files, "Test", work, *errors)

    types = {"App": {"Hotels": {"type": "Hotel"}, "Listings": {"type": "Hotel"}},
             "Hotel": {"Content": {"type": "Content"}}, "Content": {"Title": {"type": "string"}}}
    paths = fixture(types)
    assert paths["App.Listings.Content"] == "Listings_Content"
    assert paths["App.Hotels.Content"] == "Hotels_Content"
    types["App"]["Hotels_Content"] = {"type": "Content"}
    fixture(types, "App.Hotels_Content", "App.Hotels.Content", "Hotels_Content")

    for length in (64, 65):
        key = "é" * length
        models = {"App": {key: {"type": "Value"}}, "Value": {}}
        if length == 64:
            assert fixture(models)["App." + key] == key
        else:
            fixture(models, "App." + key, "65", "64")

    chain = {"App": {"N": {"type": "Level1"}}}
    for depth in range(1, 8):
        chain[f"Level{depth}"] = {"N": {"type": f"Level{depth + 1}"}}
    chain["Level8"] = {"Text": {"type": "string"}, "Parent": {"type": "App", "struct.weakref": True}}
    assert fixture(chain)["App" + ".N" * 8] == "_".join(["N"] * 8)
    chain["Level8"]["N"] = {"type": "Level8"}
    fixture(chain, "App" + ".N" * 9, "limit 8")
print("Invoice, shared types, weak edges, naming collisions, character and depth limits passed.")

# Compare fresh-schema SQL with the mapping. The seed is a separate command.
with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    sample = invoice_models.parent / "occurrence-schema"
    root = invoice_models.parents[2]

    def preview(mode, manifest, check=True):
        return subprocess.run([reader, mode, "App", r"Omi\OpenM3\InvoiceProject", manifest],
                              cwd=root, text=True, capture_output=True, check=check)

    def table(sql, name):
        return sql.split(f"CREATE TABLE `{name}` (\n", 1)[1].split("\n) ENGINE", 1)[0]

    manifest = sample / "manifest.json"
    ddl = preview("--occurrence-ddl", manifest).stdout
    assert "INSERT INTO" not in ddl and "FOREIGN KEY" not in ddl and "AUTO_INCREMENT" not in ddl
    assert "`Misc_Scalar` VARCHAR(255)" in table(ddl, "$App")
    assert "DEFAULT" not in table(ddl, "$App") and "AppId" not in ddl and "$$App" not in ddl
    assert ddl.count("CREATE SEQUENCE `Address_Id_seq`") == 1
    for home, owner in (("Customers_Address", "CustomerId"), ("Invoices_Address", "InvoiceId")):
        columns = table(ddl, home)
        assert "DEFAULT (NEXT VALUE FOR `Address_Id_seq`)" in columns
        assert f"UNIQUE INDEX `{owner}` (`{owner}`)" in columns
    assert preview("--entry-init", manifest).stdout.splitlines() == [
        "START TRANSACTION;", "INSERT INTO `$App` (`Id`) VALUES (1) ON DUPLICATE KEY UPDATE `Id` = `Id`;", "COMMIT;"]

    manifest = work / "files.json"
    manifest.write_text(json.dumps([str(p) for p in invoice_models.glob("*.json")]))
    ddl = preview("--occurrence-ddl", manifest).stdout
    assert "INDEX `InvoiceId`" in table(ddl, "Invoices_Items")
    assert "UNIQUE INDEX `InvoiceId`" in table(ddl, "Invoices_DeliveryNote")
    assert "PRIMARY KEY (`InvoiceId`, `CustomerId`)" in table(ddl, "Invoices_Recipients")
    assert "`CustomerId` INT UNSIGNED" in table(ddl, "Invoices")

    # The same element type may occur under two owners with different physical tables.
    # No type-level table or declared owner field is needed to prepare either collection.
    paths = []
    for name, properties in {
        "App": {"Hotels": {"type": "Hotel", "type.list": True},
                "Guides": {"type": "Guide", "type.list": True}},
        "Hotel": {"Items": {"type": "Item", "type.list": True}},
        "Guide": {"Items": {"type": "Item", "type.list": True}},
        "Item": {"Text": {"type": "string"}},
    }.items():
        dest = work / (name + ".json")
        dest.write_text(json.dumps({"name": name, "namespace": "Test", "properties": properties}))
        paths.append(str(dest))
    manifest.write_text(json.dumps(paths))
    records = json.loads(subprocess.check_output([reader, "--occurrence-storage", "App", "Test", manifest]))
    records = {row[0]: row for row in records}
    for path, table_name, owner in (("App.Hotels.Items", "Hotels_Items", "HotelId"),
                                    ("App.Guides.Items", "Guides_Items", "GuideId")):
        row = records[path]
        assert row[1:4] == [table_name, "Id", owner]
        columns = {column[0]: column for column in row[-1]}
        assert columns["Id"][4:6] == [False, "Item_Id_seq"] and owner in columns

    # Resolve by declared root collection even when both homes share one element type.
    app = work / "App.json"
    app_model = json.loads(app.read_text())
    app_model["properties"]["Archive"] = {"type": "Hotel", "type.list": True}
    app.write_text(json.dumps(app_model))
    guide = work / "Guide.json"
    guide_model = json.loads(guide.read_text())
    edge = {"type": "Hotel", "struct.weakref": True, "struct.target": "App::Archive"}
    guide_model["properties"]["Place"] = edge
    guide_model["properties"]["Places"] = {**edge, "type.list": True, "struct.target": "Hotels"}
    guide.write_text(json.dumps(guide_model))
    cmd = [reader, "--occurrence-storage", "App", "Test", manifest]
    records = {row[0]: row for row in json.loads(subprocess.check_output(cmd))}
    assert records["App.Guides.Place"][1] == "Archive"
    assert records["App.Guides.Places"][1:6] == ["Hotels", "Id", "GuideId", "Guides_Places", "HotelId"]
    for target in ("Missing", "App::Guides", None):
        if target is None:
            del edge["struct.target"]
        else:
            edge["struct.target"] = target
        guide.write_text(json.dumps(guide_model))
        failed = subprocess.run(cmd, capture_output=True, text=True)
        assert failed.returncode and "App.Guides.Place" in failed.stderr, failed
print("Offline App initialization, two Address homes, shared sequence and full invoice graph DDL passed.")
