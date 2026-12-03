"""Compare flat invoice-number membership and verify the SQL transport for empty and populated vectors."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "bench/qquery"))
import page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    numbers = ["INV-011", "INV'Q", "INV-011", "absent"]
    selectors = [f"Invoices.{{Id, Number WHERE Number {op} (?) ORDER BY Id}}" for op in ("IN", "NOT IN")]
    with tempfile.TemporaryDirectory(prefix="invoice-string-list-") as directory:
        work = Path(directory)
        legacy = work / "omi"
        omi = page.stage_php(legacy, False)
        inside, outside = [s.replace("(?)", "($numbers)") for s in selectors]
        source = (page.invoice / "main.phs.in").read_text().replace(
            "$invoices = query { INVOICE_SELECTOR };",
            '$numbers vector<string> = [];\n'
            f'if ($args[3] === "full") {{ $numbers = {json.dumps(numbers)}; }}\n'
            f'$invoices = $args[2] === "IN" ? query {{ {inside} }} : query {{ {outside} }};')
        native = page.build(args.compiler, args.reader, args.provider, work, page.models, source)
        with page.temporary_db(work) as socket:
            page.sql(socket, (page.invoice / "fixture.sql").read_text() + "INSERT INTO Invoices VALUES (30,1,'INV''Q');")
            all_rows = ["invoice 7 INV-007", "invoice 11 INV-011", "invoice 20 OFF-PAGE", "invoice 30 INV'Q"]
            for op, selector, matches in zip(("IN", "NOT IN"), selectors, (all_rows[1::2], all_rows[::2])):
                (legacy / "selector.qquery").write_text(selector)
                for values in (numbers, []):
                    reference = subprocess.run([*omi, socket, "number-list", json.dumps(values)],
                                               capture_output=True, text=True)
                    expected = matches if values else ([] if op == "IN" else all_rows)
                    if values:
                        assert reference.returncode == 0 and reference.stdout.splitlines() == expected, reference
                    else:
                        assert reference.returncode and "SQL syntax" in reference.stderr, reference
                    page.sql(socket, "TRUNCATE mysql.general_log; SET GLOBAL log_output='TABLE'; SET GLOBAL general_log=ON;")
                    try:
                        actual = subprocess.check_output([native, socket, op, "full" if values else "empty"], text=True)
                    finally:
                        page.sql(socket, "SET GLOBAL general_log=OFF;")
                    assert actual.splitlines() == expected, (op, values, actual)
                    commands = page.sql(socket, "SELECT command_type FROM mysql.general_log "
                                        "WHERE argument LIKE 'SELECT%FROM `Invoices`%' ORDER BY event_time").splitlines()
                    assert commands == ["Query"], (op, values, commands)
            print("Passed invoice string-list parity, empty-vector behavior and direct SQL checks.")


if __name__ == "__main__":
    main()
