"""Run offline writer checks. Optionally save both example payloads and plans."""
import json
import random
from pathlib import Path
import subprocess
import sys
import tempfile

sample = Path(__file__).resolve().parents[1]
program = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]) if len(sys.argv) > 2 else None


def preview(invoices, name=None, error=None, sequence=False, allocations=None):
    with tempfile.TemporaryDirectory() as directory:
        payload = Path(directory) / "payload.json"
        payload.write_text(json.dumps({"Invoices": invoices}, indent=2) + "\n")
        mode = "--plan-sequence-writes" if sequence else "--plan-writes"
        args = [program, r"Omi\OpenM3\InvoiceProject", mode, payload]
        if allocations is not None:
            allocation_file = Path(directory) / "allocations.json"
            allocation_file.write_text(json.dumps(allocations, indent=2) + "\n")
            args.append(allocation_file)
        result = subprocess.run(
            args,
            cwd=directory, text=True, capture_output=True,
        )
        if error:
            assert result.returncode == 1 and error in result.stdout, result
            return
        assert result.returncode == 0, result
        plan = json.loads(result.stdout)
        if name and output:
            output.mkdir(parents=True, exist_ok=True)
            if allocations is not None:
                (output / f"{name}-allocations.json").write_text(allocation_file.read_text())
            (output / f"{name}-payload.json").write_text(payload.read_text())
            (output / f"{name}-plan.json").write_text(result.stdout)
            (output / f"{name}.sql").write_text("\n\n".join(s["sql"] for s in plan) + "\n")
        return plan


for invalid in (0, -1, 4294967296):
    preview([{"Id": invalid, "Items": [{"Description": "line", "Quantity": 1}]}],
            error="Invalid App.Invoices[0].Id")

parents = []
expected = []
for i in range(100):
    owner = 1001 + 7 * i
    items = []
    for j in range(1, 4):
        label = f"Invoice {owner}, line {j}"
        items.append({"Quantity": j, "Description": label})
        expected.append([owner, label, j])
    parents.append({"Id": owner, "Items": items})

owner_lock, insert = preview(parents, "insert-300")
assert owner_lock["expected_rows"] == 100 and "LOCK IN SHARE MODE" in owner_lock["sql"]
assert insert["binding_rows"] == expected
assert insert["sql"] == (
    "INSERT INTO `InvoiceItems` (`InvoiceId`, `Description`, `Quantity`) VALUES "
    + ", ".join(["(?, ?, ?)"] * 300) + ";"
)

patches = [
    {"Id": 1001, "Items": [{"Id": 11, "Quantity": 2}, {"Id": 12, "UnitPrice": 9.75},
                           {"Id": 13, "Quantity": 3, "UnitPrice": 1.25}]},
    {"Id": 1008, "Items": [{"Id": 21, "Quantity": 0}, {"Id": 22, "UnitPrice": 5},
                           {"UnitPrice": None, "Id": 23, "Quantity": 4}]},
]
lock, *groups = preview(patches, "mixed-patches")
assert lock["expected_rows"] == 2
assert len(groups) == 3
for group, fields, rows in zip(groups, [["Quantity"], ["UnitPrice"], ["Quantity", "UnitPrice"]], [
    [[11, 1001, 2], [21, 1008, 0]],
    [[12, 1001, 9.75], [22, 1008, 5]],
    [[13, 1001, 3, 1.25], [23, 1008, 4, None]],
]):
    sql = group["sql"]
    assert sql.startswith("UPDATE `InvoiceItems` AS t JOIN (")
    assert "ON t.`Id` = incoming.`Id` AND t.`InvoiceId` = incoming.`InvoiceId`" in sql
    assert sql.split(" SET ")[1] == ", ".join(f"t.`{k}` = incoming.`{k}`" for k in fields) + ";"
    assert group["binding_rows"] == rows
    assert sql.count("?") == sum(map(len, rows))

chunks = preview([{"Id": 70, "Items": [{"Description": "bulk", "Quantity": 1}] * 501}])
assert [len(s["binding_rows"]) for s in chunks[1:]] == [500, 1]
assert preview([{"Id": 1}, {"Id": 2, "Items": []}]) == []
for items, error in [
    ([{"InvoiceId": 2, "Description": "bad owner"}], "Owner comes from the parent"),
    ([{"Quantity": 3}], "Missing App.Invoices[0].Items[0].Description"),
    ([{"Id": 11, "Quantity": 1}, {"Id": 11, "Quantity": 2}], "Repeated item Id"),
]:
    preview([{"Id": 1, "Items": items}], error=error)

# Duplicate numbers deliberately rule out matching generated IDs by invoice number.
new_parents = [
    {"Number": f"INV-{i % 10:02}", "CustomerName": f"Customer {i}",
     "Items": [{"Description": f"Line {j} of invoice {i}", "Quantity": j}
               for j in range(1, 4)]}
    for i in range(100)
]
default_plan = preview(new_parents)
assert len(default_plan) == 3 and default_plan[0]["sql"].startswith("SELECT seq AS input_slot")
assert [row[0] for row in default_plan[1]["binding_rows"]] == [{"input_slot": i} for i in range(1, 101)]
preview([{"Number": "new"}], error="Missing App.Invoices[0].CustomerName")

# Simulate a MariaDB allocation result where neither ID nor result position
# encodes the parent ordinal. Validate both native statements against the input.
id_for_slot = {slot: 5001 + 19 * ((slot * 37) % 100) for slot in range(1, 101)}
allocation_rows = [{"input_slot": slot, "allocated_id": key} for slot, key in id_for_slot.items()]
random.Random(42).shuffle(allocation_rows)
query, parent_batch, item_batch = preview(new_parents, "sequence-100", sequence=True, allocations=allocation_rows)
assert query["sql"] == "SELECT seq AS input_slot, NEXT VALUE FOR `Invoice_Id_seq` AS allocated_id FROM seq_1_to_100;"
assert parent_batch["sql"] == (
    "INSERT INTO `Invoices` (`Id`, `Number`, `CustomerName`) VALUES "
    + ", ".join(["(?, ?, ?)"] * 100) + ";"
)
assert parent_batch["binding_rows"] == [
    [id_for_slot[slot], parent["Number"], parent["CustomerName"]]
    for slot, parent in enumerate(new_parents, 1)
]
assert item_batch["sql"] == insert["sql"]
assert item_batch["binding_rows"] == [
    [id_for_slot[slot], item["Description"], item["Quantity"]]
    for slot, parent in enumerate(new_parents, 1) for item in parent["Items"]
]
symbolic = preview([new_parents[0], parents[0], new_parents[1]], sequence=True)
assert [r[0] for r in symbolic[2]["binding_rows"]] == [{"input_slot": 1}, {"input_slot": 2}]
assert [r[0] for r in symbolic[3]["binding_rows"]] == [{"input_slot": 1}] * 3 + [1001] * 3 + [{"input_slot": 2}] * 3
preview(new_parents, sequence=True, allocations=allocation_rows[:-1], error="Expected exactly 100")
for field in ("input_slot", "allocated_id"):
    broken = [dict(r) for r in allocation_rows]
    broken[1][field] = broken[0][field]
    preview(new_parents, sequence=True, allocations=broken, error="duplicate allocation")

relations = preview([{"Id": 41, "Recipients": [{"Id": 7}, {"Id": 8}],
                      "DeliveryNote": {"Text": "Reception"}},
                     {"Id": 42, "Recipients": [{"Id": 7}]}])
assert [r["expected_rows"] for r in relations[:2]] == [2, 2]
assert relations[2]["binding_rows"] == [[41, 7], [41, 8], [42, 7]]
assert relations[3]["binding_rows"] == [[41, "Reception"]]
preview([{"Id": 1, "Recipients": [{"Id": 7}, {"Id": 7}]}], error="Repeated Customer")
