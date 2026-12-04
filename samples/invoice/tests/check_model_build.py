"""Exercise authored invoice models through the compiler's retained pre-discovery build."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[3]
compiler, modelgen, provider = (Path(arg).resolve() for arg in sys.argv[1:])
manifest = json.loads((repo / "module.json").read_bytes())
facts = compiler / "build/clang/native-layout/facts.json"
with tempfile.TemporaryDirectory() as temp:
    app = Path(temp) / "app"
    bundle = Path(temp) / "cpp"
    files = set(manifest["sources"])
    for dep in manifest["dependencies"].values():
        directory = Path(dep["path"])
        files.add(directory / "module.json")
        files.update(directory / p for p in json.loads((repo / directory / "module.json").read_bytes())["sources"])
    for pattern in manifest["generator"]["inputs"]:
        files.update(p.relative_to(repo) for p in repo.glob(pattern))
    for file in files:
        (app / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo / file, app / file)
    path = app / "module.json"
    (app / "unrelated.json").write_text('{"flags":[]}')
    manifest["expression_providers"]["query"]["inputs"].append("unrelated.json")
    path.write_text(json.dumps(manifest))
    (app / manifest["entry"]).write_text(
        '$id = 7; $rows = query { Invoices.{Number WHERE Id=$id} }; $items = query { Invoices.{Items.{Id}} }; return 0;\n')
    env = dict(os.environ, SCPP_SOURCE_GENERATORS=json.dumps({"openm3.models": str(modelgen)}),
               SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(provider)}}))
    cmd = [sys.executable, "-B", repo / "reader/diagnostics.py", "php8.5", compiler / "compiler/main.php",
           "project", path, facts, bundle]

    def build(success=True):
        result = subprocess.run(cmd, env=env, capture_output=True)
        assert (result.returncode == 0) == success, result.stderr.decode()
        return json.loads(result.stdout if success else result.stderr)

    generated = app / manifest["generator"]["output_dir"]
    assert build()["rebuilt"]
    for snapshot in (repo / "samples/invoice/generated").iterdir():
        assert snapshot.read_bytes() == (generated / snapshot.name).read_bytes(), snapshot
    for source in generated.glob("*.phs"):
        assert b"#[" not in source.read_bytes(), source
    original = generated.resolve()
    assert not build()["rebuilt"] and original == generated.resolve()
    layout = app / "samples/invoice/writer-storage.json"
    original_layout = layout.read_bytes()
    layout.write_text(json.dumps({"layout": "occurrence"}))
    assert build()["rebuilt"]
    assert "'App.Invoices.Items', 'Invoices_Items'" in (generated / "writer_records.phs").read_text()
    assert any(b"FROM `Invoices_Items`" in unit.read_bytes() for unit in bundle.rglob("*.cpp"))
    assert not build()["rebuilt"]
    caller = app / manifest["entry"]
    valid_source = caller.read_bytes()
    caller.write_text('$rows = query { Misc_Scalar.{Id} }; return 0;')
    diagnostics = build(False)["diagnostics"]
    assert any("Misc_Scalar" in d["message"] for d in diagnostics), diagnostics
    caller.write_bytes(valid_source)
    layout.write_bytes(original_layout)
    assert build()["rebuilt"]
    assert "'App.Invoices.Items', 'InvoiceItems'" in (generated / "writer_records.phs").read_text()
    assert any(b"FROM `InvoiceItems`" in unit.read_bytes() for unit in bundle.rglob("*.cpp"))
    models = app / "samples/invoice/src/model"
    credit = models / "credit.model"
    credit.write_text((models / "customer.model").read_text().replace("Customer", "CreditNote"))
    assert build()["rebuilt"]
    assert "invoice/invoice-generated/CreditNote.phs" in json.loads((bundle / "manifest.json").read_bytes())["sources"]
    prior = generated.resolve()
    credit.write_text("{")
    assert build(False)["diagnostics"] and prior == generated.resolve()
    credit.unlink()
    assert build()["rebuilt"] and not (generated / "CreditNote.phs").exists()
    invoice = models / "invoice.model"
    authored = invoice.read_bytes().replace(b"return invoice.IssueDate", "/* é水 */ return invoice.IssuDate".encode())
    authored = authored.replace(b"\n", b"\r\n")
    invoice.write_bytes(authored)
    d, = build(False)["diagnostics"]
    assert Path(d["path"]) == invoice and d["severity"] == "error", d
    assert invoice.read_bytes()[d["start"]:d["end"]] == b"IssuDate", d
    invoice.write_bytes(authored.replace(b"IssuDate", b"IssueDate"))
    assert build()["rebuilt"]
    invoice.write_bytes(invoice.read_bytes().replace(b'table: "Invoices"', b'table: "InvoiceLedger"'))
    assert build()["rebuilt"]
    assert any(b"FROM `InvoiceLedger`" in unit.read_bytes() for unit in bundle.rglob("*.cpp"))
    previous = generated.resolve()
    selectors = app / "samples/invoice/src/selectors"
    for name in ("broken_a", "broken_b"):
        (selectors / f"{name}.phs").write_text("return Invoice::{Items.};")
    errors = str(build(False)["diagnostics"])
    assert "broken_a.phs" in errors and "broken_b.phs" in errors and previous == generated.resolve(), errors
    print("Invoice generation, snapshot equivalence, no-op, class addition/removal, failure retention,"
          " mapped UTF-8/CRLF diagnostic and schema invalidation passed.")
