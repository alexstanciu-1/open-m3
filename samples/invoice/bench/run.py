"""Usage: python3 run.py /path/to/compiled/invoice [measured rounds]."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from temporary_db import temporary_db

sample = Path(__file__).resolve().parents[1]
program = Path(sys.argv[1]).resolve()
rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 30
if rounds < 3:
    raise SystemExit("Use at least three measured rounds")


def generate(directory, *args):
    return subprocess.check_output([program, r"Omi\OpenM3\InvoiceProject", *args], cwd=directory)


with tempfile.TemporaryDirectory(prefix="om3bench-") as tmp:
    work = Path(tmp)
    payload = work / "input.json"
    payload.write_text(json.dumps({"Invoices": [
        {"Number": f"N{i % 10}", "CustomerName": f"customer-{i}",
         "Items": [{"Description": f"line-{i}-{j}", "Quantity": j} for j in range(1, 4)]}
        for i in range(100)]}))
    (work / "plan.json").write_bytes(generate(sample, "--plan-writes", payload))
    (work / "seq.sql").write_bytes(generate(sample, "--sql"))
    shutil.copytree(sample / "model", work / "model")
    model = work / "model/invoice.json"
    definition = json.loads(model.read_text())
    del definition["storage"]["idSequence"]
    model.write_text(json.dumps(definition))
    (work / "auto.sql").write_bytes(generate(work, "--sql"))

    with temporary_db(work):
        subprocess.run(["php", sample / "bench/write.php", work, str(rounds)], check=True)
