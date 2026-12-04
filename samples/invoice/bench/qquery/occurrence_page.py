"""Measure the same 100-invoice compiled page on both application storage layouts."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from page import DB_PHASES, count_calls, invoice, profile_native, selector, source_for, sql, target, temporary_db

sample = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(sample / "bench"))
from generated_app import build_app, stage_app


def binaries(work, layout, args):
    app, entry = stage_app(sample.parents[1], work)
    (app / "samples/invoice/writer-storage.json").write_text('{"layout":"' + layout + '"}')
    src = source_for(invoice, target, "Invoices").replace((invoice / "selector.qquery").read_text().strip(), selector)
    entry.write_text(src.replace('"invoice_read"', '"' + layout + '"'))
    binary = build_app(work, args.compiler, args.reader, args.provider)
    control = work / "control"
    shutil.copy2(binary, control)
    profile_native(work)
    return control, binary


def measure(work, args):
    layouts = ("legacy", "occurrence")
    programs = {layout: binaries(work / layout, layout, args) for layout in layouts}
    expected = []
    for i in range(1, 101):
        expected.append(f"invoice {i} INV-{i}")
        expected.extend(f"item {i*100+n} line-{i}-{n}" for n in range(1, 25) if i != 100 and n % 4)
    manifest = work / "models.json"
    manifest.write_text(json.dumps([str(p) for p in (sample / "model").glob("*.json")]))
    with temporary_db(work) as socket:
        for layout in layouts:
            if layout == "legacy":
                ddl = subprocess.check_output([args.invoice, r"Omi\OpenM3\InvoiceProject", "--sql"], cwd=sample, text=True)
                table = "InvoiceItems"
            else:
                cmd = [args.reader, "--occurrence-ddl", "App", r"Omi\OpenM3\InvoiceProject", manifest]
                ddl = subprocess.check_output(cmd, text=True)
                cmd[1] = "--entry-init"
                ddl += subprocess.check_output(cmd, text=True)
                table = "Invoices_Items"
            sql(socket, f"CREATE DATABASE {layout}; USE {layout};\n" + ddl + f"""
                INSERT INTO Invoices (Id,Number,CustomerName) SELECT seq,CONCAT('INV-',seq),'tenant' FROM seq_1_to_120;
                INSERT INTO {table} (Id,InvoiceId,Description,UnitPrice,Quantity)
                    SELECT i.seq*100+n.seq,i.seq,CONCAT('line-',i.seq,'-',n.seq),
                    IF(i.seq=100 OR MOD(n.seq,4)=0,5,20),1 FROM seq_1_to_120 i CROSS JOIN seq_1_to_24 n;
            """)
            for program in programs[layout]:
                actual = subprocess.check_output([program, socket], text=True).splitlines()
                assert actual == expected
            calls = count_calls(socket, [programs[layout][0], socket])
            assert calls == {"SELECT": 1, "BEGIN": 1, "Execute": 2, "COMMIT": 1}, calls
            print(layout, "warm calls", calls, flush=True)
        for profile in (0, 1):
            trials = {layout: [] for layout in layouts}
            for trial in range(7):
                for layout in layouts[::1 if trial % 2 == 0 else -1]:
                    result = subprocess.run([programs[layout][profile], socket, "25"], capture_output=True,
                                            text=True, check=True)
                    total, count = map(int, result.stdout.split())
                    assert count == 2500
                    row = [total / 25]
                    if profile:
                        times = [int(x)/25000 for x in result.stderr.split()]
                        assert len(times) == len(DB_PHASES) + 1 and times[-1] > 0
                        db = sum(times[:-1])
                        assert db > 0 and row[0] > db + times[-1], (row, times)
                        row += [db, times[-1]]
                    trials[layout].append(row)
            for layout, times in trials.items():
                print(layout, "profiled" if profile else "control", "median us/page", sorted(times)[3],
                      "range", min(times)[0], max(times)[0], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider", "invoice"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    with tempfile.TemporaryDirectory(prefix="om3-layout-page-") as tmp:
        measure(Path(tmp), parser.parse_args())
