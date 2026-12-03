"""Check nested IN and NOT IN with archived QQuery and the native invoice provider."""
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
    rows = "((7,('Acme','INV-007')), (11,('Other','INV-011')), (20,('Acme','INV-007')))"
    selectors = [f"Invoices.{{Id, Number WHERE (Id,(CustomerName,Number)) {op} {rows} ORDER BY Id}}"
                 for op in ("IN", "NOT IN")]
    with tempfile.TemporaryDirectory(prefix="invoice-nested-") as directory:
        work = Path(directory)
        template = (page.invoice / "main.phs.in").read_text()
        source = template.replace("query { INVOICE_SELECTOR }",
                                  f'$args[2] === "in" ? query {{ {selectors[0]} }} : query {{ {selectors[1]} }}')
        native = page.build(args.compiler, args.reader, args.provider, work, page.models, source)
        legacy = work / "omi"
        omi = page.stage_php(legacy, False)
        with page.temporary_db(work) as socket:
            page.sql(socket, (page.invoice / "fixture.sql").read_text() + """
                ALTER TABLE Invoices ADD CustomerName VARCHAR(30) DEFAULT 'Acme';
                UPDATE Invoices SET CustomerName='Other' WHERE Id=11;
            """)
            for mode, selector, expected in zip(("in", "out"), selectors,
                                                (["invoice 7 INV-007", "invoice 11 INV-011"], ["invoice 20 OFF-PAGE"])):
                (legacy / "selector.qquery").write_text(selector)
                reference = subprocess.check_output([*omi, socket], text=True).splitlines()
                actual = subprocess.check_output([native, socket, mode], text=True).splitlines()
                assert actual == reference == expected, (selector, actual, reference, expected)
                print(selector, actual)


if __name__ == "__main__":
    main()
