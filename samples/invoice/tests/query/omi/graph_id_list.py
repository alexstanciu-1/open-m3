"""Compare root ID-list graph reads with QQuery and count actual MariaDB commands."""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "bench/qquery"))
import page


def native_read(socket, native, mode, empty):
    page.sql(socket, "TRUNCATE mysql.general_log; SET GLOBAL log_output='TABLE'; SET GLOBAL general_log=ON;")
    try:
        rows = subprocess.check_output([native, socket, mode, str(int(empty))], text=True).splitlines()
    finally:
        page.sql(socket, "SET GLOBAL general_log=OFF;")
    commands = page.sql(socket, "SELECT command_type,argument FROM mysql.general_log ORDER BY event_time").splitlines()
    roots = [s for s in commands if "FROM `Invoices` r" in s]
    children = [s for s in commands if "FROM `InvoiceItems`" in s]
    if mode.startswith("child"):
        assert sum(s.startswith("Execute\t") for s in roots) == 1, roots
        assert len(children) == 1 and children[0].startswith("Query\tSELECT"), children
        return rows
    assert len(roots) == 1 and roots[0].startswith("Query\tSELECT"), roots
    if mode == "in" and empty:
        assert not children, children
    else:
        assert sum(s.startswith("Execute\t") for s in children) == 1, children
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    selectors = ["Invoices.{Id, Number, Items.{Id, Description ORDER BY Id} WHERE Id " + op + " (?) ORDER BY Id}"
                 for op in ("IN", "NOT IN")]
    child_selectors = ["Invoices.{Id, Number, Items.{Id, Description WHERE Id " + op +
                       " (?) ORDER BY Id} WHERE Id<=11 ORDER BY Id}" for op in ("IN", "NOT IN")]
    with tempfile.TemporaryDirectory(prefix="invoice-graph-ids-") as directory:
        work = Path(directory)
        template = (page.invoice / "main.phs.in").read_text()
        template = template.replace("$invoices =", '$ids vector<int> = [];\n'
                                    'if ($args[3] === "0") { $ids = [11,7,7,999]; }\n$invoices =')
        inside, outside = [s.replace("(?)", "($ids)") for s in selectors]
        source = template.replace("query { INVOICE_SELECTOR }",
                                  f'$args[2] === "in" ? query {{ {inside} }} : query {{ {outside} }}')
        child_in, child_out = [s.replace("(?)", "($itemIds)") for s in child_selectors]
        query = '$args[2] === "child-in" ? query { ' + child_in + ' } : query { ' + child_out + ' }'
        source = source.replace("$invoices =", '$itemIds vector<int> = [];\n'
                                'if ($args[3] === "0") { $itemIds = [72,201,72,999]; }\n'
                                f'$invoices = str_starts_with($args[2], "child") ? ({query}) :')
        source = source.replace('echo "invoice "', 'if (str_starts_with($args[2], "child") && '
                                '$invoice->orm_relation_state("Items") !== "filtered") { '
                                'throw new Exception("Incomplete Items load state"); }\n\techo "invoice "')
        native = page.build(args.compiler, args.reader, args.provider, work, page.models, source)
        legacy = work / "omi"
        omi = page.stage_php(legacy, False)
        with page.temporary_db(work) as socket:
            page.sql(socket, (page.invoice / "fixture.sql").read_text())
            included = ["invoice 7 INV-007", "item 71 paper", "item 72 ink", "item 73 clip",
                        "invoice 11 INV-011", "item 111 pin"]
            excluded = ["invoice 20 OFF-PAGE", "item 201 folder"]
            for mode, selector, expected in zip(("in", "out"), selectors, (included, excluded)):
                (legacy / "selector.qquery").write_text(selector)
                reference = subprocess.check_output([*omi, socket, "id-list"], text=True).splitlines()
                assert native_read(socket, native, mode, False) == reference == expected
            assert native_read(socket, native, "in", True) == []
            assert native_read(socket, native, "out", True) == included + excluded
            for mode, selector, expected in zip(("child-in", "child-out"), child_selectors, (
                    [included[0], included[2], included[4]],
                    [included[0], included[1], included[3], *included[4:]])):
                (legacy / "selector.qquery").write_text(selector)
                reference = subprocess.check_output([*omi, socket, "item-id-list"], text=True).splitlines()
                assert native_read(socket, native, mode, False) == reference == expected, (mode, reference, expected)
            assert native_read(socket, native, "child-in", True) == [included[0], included[4]]
            assert native_read(socket, native, "child-out", True) == included
            print("Passed independent child membership, direct child SQL and filtered collection state.")
            print("Passed direct root IN/NOT IN, Omi invoice/item parity and empty-list child command counts.")


if __name__ == "__main__":
    main()
