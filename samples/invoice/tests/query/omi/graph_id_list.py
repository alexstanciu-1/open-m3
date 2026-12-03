"""Compare graph list predicates with QQuery and count actual MariaDB commands."""
import argparse
import json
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
    children = [s for s in commands if "FROM `InvoiceItems`" in s and s not in roots]
    if mode.startswith("child"):
        assert [s.split("\t", 1)[0] for s in roots] == ["Prepare", "Execute"], roots
        assert len(children) == 1 and children[0].startswith("Query\tSELECT"), children
        return rows
    assert len(roots) == 1 and roots[0].startswith("Query\tSELECT"), roots
    if mode.startswith("related"):
        assert "EXISTS (SELECT 1 FROM `InvoiceItems` x WHERE x.`InvoiceId` = r.`Id` AND " in roots[0], roots
    if mode in ("in", "related-in") and empty:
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
    labels = ["blue'ink", "folder", "blue'ink", "missing"]
    label_selectors = ["Invoices.{Id, Number, Items.{Id, Description WHERE Description " + op +
                       " (?) ORDER BY Id} ORDER BY Id}" for op in ("IN", "NOT IN")]
    related = [s.replace("WHERE Id " + op, "WHERE Items.Id " + op) for s, op in zip(selectors, ("IN", "NOT IN"))]
    second_page = related[1].removesuffix("}") + " LIMIT 1,1}"
    modes = [
        ("in", selectors[0], "$ids"), ("out", selectors[1], "$ids"),
        ("child-in", child_selectors[0], "$itemIds"), ("child-out", child_selectors[1], "$itemIds"),
        ("child-label-in", label_selectors[0], "$labels"), ("child-label-out", label_selectors[1], "$labels"),
        ("related-in", related[0], "$itemIds"), ("related-out", related[1], "$itemIds"),
        ("related-page", second_page, "$itemIds"),
    ]
    with tempfile.TemporaryDirectory(prefix="invoice-graph-ids-") as directory:
        work = Path(directory)
        template = (page.invoice / "main.phs.in").read_text()
        dispatch = [r'$invoices vector<Omi\OpenM3\InvoiceProject\Invoice> = [];', '$ids vector<int> = [];', '$itemIds vector<int> = [];',
                    'if ($args[3] === "0") { $ids = [11,7,7,999]; $itemIds = [72,201,72,999]; }']
        dispatch.extend(['$labels vector<string> = [];', f'if ($args[3] === "0") {{ $labels = {json.dumps(labels)}; }}'])
        for index, (mode, selector, capture) in enumerate(modes):
            keyword = "if" if index == 0 else "else if"
            query = selector.replace("(?)", f"({capture})")
            dispatch.append(f'{keyword} ($args[2] === "{mode}") {{ $invoices = query {{ {query} }}; }}')
        dispatch.append('else { throw new Exception("Unknown graph ID-list test mode"); }')
        source = template.replace("$invoices = query { INVOICE_SELECTOR };", "\n".join(dispatch))
        source = source.replace('echo "invoice "', '$state = str_starts_with($args[2], "child") ? "filtered" : "complete";\n'
                                '\tif ($invoice->orm_relation_state("Items") !== $state) { '
                                'throw new Exception("Incorrect Items load state"); }\n\techo "invoice "')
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
            page.sql(socket, "USE invoice_read; INSERT INTO Invoices VALUES (30,1,'EMPTY');")
            seven, eleven = included[:4], included[4:]
            for mode, selector, expected, legacy_expected in (
                    ("related-in", related[0], seven + excluded, seven + excluded),
                    ("related-out", related[1], included, seven + seven + eleven)):
                (legacy / "selector.qquery").write_text(selector)
                reference = subprocess.check_output([*omi, socket, "item-id-list"], text=True).splitlines()
                assert reference == legacy_expected, (mode, reference)
                assert native_read(socket, native, mode, False) == expected
            (legacy / "selector.qquery").write_text(second_page)
            legacy_page = subprocess.check_output([*omi, socket, "item-id-list"], text=True).splitlines()
            assert legacy_page == seven, legacy_page
            assert native_read(socket, native, "related-page", False) == eleven
            assert native_read(socket, native, "related-in", True) == []
            assert native_read(socket, native, "related-out", True) == included + excluded
            page.sql(socket, "USE invoice_read; UPDATE InvoiceItems SET Description='blue''ink' WHERE Id=72;")
            parents = [seven[0], eleven[0], excluded[0], "invoice 30 EMPTY"]
            ink = "item 72 blue'ink"
            matching = [parents[0], ink, parents[1], *excluded, parents[3]]
            remaining = [parents[0], seven[1], seven[3], *eleven, *parents[2:]]
            all_items = [parents[0], seven[1], ink, seven[3], *eleven, *excluded, parents[3]]
            for mode, selector, expected, empty in (
                    ("child-label-in", label_selectors[0], matching, parents),
                    ("child-label-out", label_selectors[1], remaining, all_items)):
                (legacy / "selector.qquery").write_text(selector)
                reference = subprocess.check_output([*omi, socket, "string-list", json.dumps(labels)], text=True).splitlines()
                assert native_read(socket, native, mode, False) == reference == expected, (mode, reference)
                assert native_read(socket, native, mode, True) == empty, mode
            print("Passed child description list parity, empty collections, filtered state and SQL transport.")
            print("Passed related IN/NOT IN, complete Items, unique parent pagination and itemless invoice exclusion.")
            print("Passed independent child membership, direct child SQL and filtered collection state.")
            print("Passed direct root IN/NOT IN, Omi invoice/item parity and empty-list child command counts.")


if __name__ == "__main__":
    main()
