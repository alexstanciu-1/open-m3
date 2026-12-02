"""Compare child iteration order with archived QQuery on the same MariaDB fixture."""
import argparse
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
    selector = "Invoices.{Id, Number, Items.{Id, Description WHERE UnitPrice>10 ORDER BY UnitPrice DESC, Id DESC} ORDER BY Id}"
    with tempfile.TemporaryDirectory(prefix="invoice-child-order-") as directory:
        work = Path(directory)
        src = (page.invoice / "main.phs.in").read_text().replace("INVOICE_SELECTOR", selector)
        native = page.build(args.compiler, args.reader, args.provider, work, page.models, src)
        legacy = work / "omi"
        omi = page.stage_php(legacy, False)
        (legacy / "selector.qquery").write_text(selector)
        with page.temporary_db(work) as socket:
            page.sql(socket, (page.invoice / "fixture.sql").read_text() + """
                INSERT INTO InvoiceItems VALUES (74,7,'eraser',30),(202,20,'pad',12),(203,20,'pen',19);
            """)
            expected = ["invoice 7 INV-007", "item 74 eraser", "item 72 ink", "item 71 paper",
                        "invoice 11 INV-011", "invoice 20 OFF-PAGE", "item 203 pen", "item 201 folder", "item 202 pad"]
            for name, cmd in [("Omi", omi), ("OpenM3", [native])]:
                rows = subprocess.check_output([*cmd, socket], text=True).splitlines()
                assert rows == expected, (name, rows, expected)
                print(name, rows)


if __name__ == "__main__":
    main()
