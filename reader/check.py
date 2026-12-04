"""Exercise the built reader's .model/embedded-function boundary."""
import json
from pathlib import Path
import subprocess
import shutil
import sys
import tempfile

binary, checkout = sys.argv[1:]
checkout = Path(checkout).resolve()
compiler = checkout.parents[1] if checkout.name == "boot.php" else checkout
worker = compiler / "compiler/host/fragment_worker.php"
php = Path(shutil.which("php8.5")).resolve()
invoice = Path(__file__).resolve().parents[1] / "samples/invoice/src/model/invoice.model"
with tempfile.TemporaryDirectory() as tmp:
    other = Path(tmp) / "two-rules.model"
    first = 'fn(item) { /* } */ if (true) { return "}"; } return item; }'
    second = 'fn(value, limit) { return value !== limit; }'
    fixture = '{before: "é: fn(fake)", rules: [' + first + ', ' + second + '], after: true}'
    other.write_text(fixture, encoding="utf-8")
    # Count real frontend starts across files and fragments in one invocation.
    starts = Path(tmp) / "starts"
    traced = Path(tmp) / "worker.php"
    traced.write_text("<?php file_put_contents(" + json.dumps(str(starts)) +
                      ", getmypid().PHP_EOL, FILE_APPEND); require " + json.dumps(str(worker)) + ";")
    run = subprocess.run([binary, php, traced, invoice, other], text=True, capture_output=True, check=True)
    pid, = starts.read_text().splitlines()
    assert not Path("/proc", pid).exists(), "Fragment worker survived reader exit"
    model, pair = map(json.loads, run.stdout.splitlines())
    props = model["properties"]
    assert model["name"] == "Invoice" and props["Items"]["storage"]["oneToMany"] == "InvoiceId"
    assert props["Recipients"]["struct.weakref"] and props["Number"]["required"]
    rule = props["Number"]["readonly_if"]
    start, end = rule["body"]
    assert rule["params"] == ["invoice"] and rule["resume"] == end
    assert invoice.read_bytes()[start:end].strip() == b'{\n        return invoice.IssueDate !== null;\n      }'
    assert pair["before"] == "é: fn(fake)" and pair["after"] is True
    for parsed, original, params in zip(pair["rules"], [first, second], [["item"], ["value", "limit"]], strict=True):
        start, end = parsed["body"]
        assert parsed["params"] == params and parsed["resume"] == end
        assert other.read_bytes()[start:end] == original[original.index("{"):].encode()

    for broken, diagnostic in [
        ('{r: fn(v) { return v !== ; }}', 'at byte 25:'),
        ('{note: "é水", r: fn(v) { return v !== ; }}', 'at byte ' + str(len('{note: "é水", r: fn(v) { return v !== '.encode())) + ':'),
        ('{r: fn(v) { return v; } next: true}', 'expected comma'),
        ('{x: "unterminated', 'unterminated string'),
    ]:
        other.write_text(broken)
        run = subprocess.run([binary, php, worker, other], text=True, capture_output=True)
        assert run.returncode == 1 and not run.stdout and str(other) in run.stderr and diagnostic in run.stderr, run
print("Invoice, two rules in another file, original byte spans, and error diagnostics passed.")

with tempfile.TemporaryDirectory() as tmp:
    tool = Path(__file__).with_name("generate.py")
    tests = Path(__file__).parent / "tests"
    related = sorted(p for p in invoice.parent.glob("*.model") if p != invoice)

    plain = Path(tmp) / "plain"
    subprocess.run([sys.executable, tool, binary, compiler, plain, invoice, *related], check=True)
    assert json.loads((plain / "openm3.module.json").read_bytes())["reflection"] is False
    assert not (plain / "openm3_reflection.hpp").exists()
    assert "#[openm3.field" not in (plain / "Invoice.phs").read_text()

    def generate(model, options):
        return subprocess.run([sys.executable, tool, binary, compiler, build, "--reflection", model,
                               *related, *options, "--entry", entry],
                              capture_output=True, text=True)

    for flavor, options in [("php", []), ("js", ["--flavor", "js"])]:
        build = Path(tmp) / flavor
        entry = tests / ("invoice_rule.phs" if flavor == "php" else "invoice_rule.js")
        result = generate(invoice, options)
        assert result.returncode == 0, result.stderr
        subprocess.run([build / "program"], check=True)
        for source in [invoice, *related]:
            runtime_model = invoice.parents[2] / "model" / source.with_suffix(".json").name
            assert (build / "model" / runtime_model.name).read_bytes() == runtime_model.read_bytes(), runtime_model
        if flavor == "php":
            subprocess.run(["clang++", "-std=c++23", "-I", build, tests / "reflection.cpp",
                            "-o", build / "reflection-check"], check=True)
            subprocess.run([build / "reflection-check"], check=True)
            assert "data class Invoice" in (build / "Invoice.phs").read_text()
        else:
            header = (build / "openm3_reflection.hpp").read_text()
            assert "property_Quantity" in header and "entry_model" in header
        target = build / ("Invoice.rules.js" if flavor == "php" else "Invoice.js")
        mapping = json.loads(target.with_suffix(".js.map.json").read_bytes())
        assert (build / mapping["source"]).resolve() == invoice.resolve()
        body, = [part for part in mapping["mappings"] if part["mode"] == "copy"]
        assert target.read_bytes()[slice(*body["generated"])] == invoice.read_bytes()[slice(*body["original"])]
        broken = Path(tmp) / "invoice.model"
        broken.write_bytes(invoice.read_bytes().replace(b"invoice.IssueDate", b"invoice.IssuDate"))
        result = generate(broken, options)
        text = broken.read_bytes()
        prefix = text[:text.index(b"invoice.IssuDate")]
        newline = b"\n"
        position = f"{prefix.count(newline) + 1}:{len(prefix) - prefix.rfind(newline)}"
        assert result.returncode and f"{broken}:{position}:" in result.stderr and "IssuDate" in result.stderr, result.stderr

    def root_check(directory, sources, *flags):
        return subprocess.run([sys.executable, tool, binary, compiler, Path(tmp) / directory, "--reflection",
                               *sources, *flags], capture_output=True, text=True)

    customer = invoice.parent / "customer.model"
    customer_models = [customer, invoice.parent / "address.model", invoice.parent / "address_note.model"]
    missing = root_check("missing", customer_models)
    assert missing.returncode and "orm.entry; found none" in missing.stderr, missing.stderr
    assert not (Path(tmp) / "missing/openm3_reflection.hpp").exists()
    library = root_check("library", customer_models, "--library")
    assert library.returncode == 0, library.stderr
    assert "entry_model" not in (Path(tmp) / "library/openm3_reflection.hpp").read_text()

    # Two routes to one declaration, plus renamed storage independent of native slots.
    app_source = invoice.parent / "app.model"
    alternate = Path(tmp) / "app.model"
    alternate.write_text(app_source.read_text().replace("Customers: {", 'OtherInvoices: {type:"Invoice", "type.list":true}, AllItems: {type:"InvoiceItem", "type.list":true}, Customers: {', 1))
    item_source = invoice.parent / "invoice_item.model"
    renamed = Path(tmp) / "invoice_item.model"
    renamed.write_text(item_source.read_text().replace('"InvoiceItems"', '"Line Items"').replace("InvoiceId:", "OwnerKey:"))
    relation = Path(tmp) / "invoice.model"
    relation.write_text(invoice.read_text().replace('"InvoiceId"', '"OwnerKey"'))
    replacements = {app_source: alternate, item_source: renamed, invoice: relation}
    mapped = root_check("paths", [replacements.get(p, p) for p in [invoice, *related]], "--storage")
    assert mapped.returncode == 0, mapped.stderr
    directory = Path(tmp) / "paths"
    probe = directory / "paths.cpp"
    probe.write_text('''#include "openm3_storage.hpp"
using namespace openm3::storage;
constexpr auto by_name(std::string_view name, int parent = -2) {
    for (const auto& row : occurrences) if (row.edge->field->name == name && (parent == -2 || row.parent == parent)) return &row;
    return static_cast<const Occurrence*>(nullptr);
}
constexpr const Column& quantity(const Occurrence& row) {
    for (const auto& col : row.columns) if (col.name == "Quantity") return col;
    throw "missing Quantity";
}
constexpr auto item = by_name("Items", by_name("Invoices") - occurrences.data());
constexpr auto other = by_name("Items", by_name("OtherInvoices") - occurrences.data());
static_assert(!other->required(quantity(*other)) && &quantity(*other) == &quantity(*item));
static_assert(item->table == "Line Items" && by_name("AllItems")->table == "Line Items");
static_assert(item->owner == "OwnerKey" && by_name("AllItems")->owner.empty());
static_assert(item->required(quantity(*item)) && !by_name("AllItems")->required(quantity(*by_name("AllItems"))));
static_assert(&quantity(*item) == &quantity(*by_name("AllItems")));
static_assert(by_name("Recipients")->junction == "InvoiceRecipients" && by_name("Recipients")->target_column == "CustomerId");
static_assert(by_name("Customer")->reference_column == "CustomerId");
static_assert(by_name("DeliveryNote")->owner == "Id");
''')
    subprocess.run(["clang++", "-std=c++23", "-fsyntax-only", probe], check=True)

    second_root = Path(tmp) / "customer.model"
    second_root.write_text(customer.read_text().replace('name: "Customer",', 'name: "Customer",\n  "orm.entry": true,', 1))
    inputs = [second_root if source == customer else source for source in [invoice, *related]]
    conflict = root_check("conflict", inputs)
    assert conflict.returncode and "orm.entry" in conflict.stderr, conflict.stderr
    for model in [invoice.parent / "app.model", second_root]:
        assert f"{model}:" in conflict.stderr, conflict.stderr
    assert not (Path(tmp) / "conflict/openm3_reflection.hpp").exists()
print("Both model flavors compiled; reflection, predicate behavior and mapped diagnostics passed.")
