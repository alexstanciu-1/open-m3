"""Compare the standalone reflected preview with the existing offline invoice planner."""
from pathlib import Path
import subprocess
import sys
import tempfile

preview, reference = (Path(arg).resolve() for arg in sys.argv[1:])
sample = Path(__file__).resolve().parents[1]
namespace = r"Omi\OpenM3\InvoiceProject"


def run(binary, cwd, *args):
    result = subprocess.run([binary, namespace, *args], cwd=cwd, text=True, capture_output=True)
    return result.returncode, result.stdout


with tempfile.TemporaryDirectory() as empty:
    for args in [(), ("--sql",), ("--resolve", "App.Invoices.Items.Quantity"),
                 ("--resolve", "App.Invoices.Items.Quantitty")]:
        expected = run(reference, sample, *args)
        actual = run(preview, empty, *args)
        assert actual == expected, (args, actual, expected)
    status, ddl = run(preview, empty, "--sql")
    assert status == 0 and ddl.count("CREATE TABLE") == 5 and "FOREIGN KEY" not in ddl
    assert "CREATE SEQUENCE `Invoice_Id_seq`" in ddl and "`InvoiceId` INT NOT NULL" in ddl
    assert "AUTO_INCREMENT PRIMARY KEY" in ddl
    status, resolved = run(preview, empty, "--resolve", "App.Invoices.Items.Quantity")
    assert status == 0 and resolved.endswith("InvoiceItem.Quantity float required=true\n")
    status, error = run(preview, empty, "--resolve", "App.Invoices.Items.Quantitty")
    assert status == 1 and "App.Invoices.Items.Quantitty" in error and "on InvoiceItem" in error
print("Reflected schema, DDL, path refinement and diagnostic match the offline planner.")
