"""Exercise the built reader's .model/embedded-function boundary."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

binary, boot = sys.argv[1:]
invoice = Path(__file__).resolve().parents[1] / "samples/invoice/src/model/invoice.model"
with tempfile.TemporaryDirectory() as tmp:
    other = Path(tmp) / "two-rules.model"
    first = 'fn(item) { /* } */ if (true) { return "}"; } return item; }'
    second = 'fn(value, limit) { return value !== limit; }'
    fixture = '{before: "é: fn(fake)", rules: [' + first + ', ' + second + '], after: true}'
    other.write_text(fixture, encoding="utf-8")
    run = subprocess.run([binary, boot, invoice, other], text=True, capture_output=True, check=True)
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
        ('{r: fn(v) { return v !== ; }}', ':1:26:'),
        ('{r: fn(v) { return v; } next: true}', 'expected comma'),
        ('{x: "unterminated', 'unterminated string'),
    ]:
        other.write_text(broken)
        run = subprocess.run([binary, boot, other], text=True, capture_output=True)
        assert run.returncode == 1 and not run.stdout and str(other) in run.stderr and diagnostic in run.stderr, run
print("Invoice, two rules in another file, original byte spans, and error diagnostics passed.")

with tempfile.TemporaryDirectory() as tmp:
    tool = Path(__file__).with_name("generate.py")
    tests = Path(__file__).parent / "tests"
    compiler = Path(boot).resolve().parents[1]
    related = sorted(p for p in invoice.parent.glob("*.model") if p != invoice)

    def generate(model, options):
        return subprocess.run([sys.executable, tool, binary, compiler, build, model,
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
            assert "property_Quantity" in (build / "reflection.hpp").read_text()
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
print("Both model flavors compiled; reflection, predicate behavior and mapped diagnostics passed.")
