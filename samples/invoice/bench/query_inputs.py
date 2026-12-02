"""Measure packed, empty and one-integer input binds on a retained statement and typed cursor."""
import argparse
from pathlib import Path
import statistics
import subprocess
import tempfile

from qquery import compare


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--pairs", type=int, default=15)
    parser.add_argument("--reads", type=int, default=2000)
    args = parser.parse_args()
    if args.pairs < 1 or args.reads < 1:
        parser.error("Provide positive pairs and reads")
    bench = Path(__file__).resolve().parent
    source = (bench / "query_inputs.phs").read_text()
    with tempfile.TemporaryDirectory(prefix="invoice-inputs-") as directory:
        work = Path(directory)
        program = compare.build(args.compiler, args.reader, args.provider, work, compare.cases[1][1], source)
        with compare.temporary_db(work) as socket:
            compare.sql(socket, "CREATE DATABASE invoice_test; USE invoice_test; CREATE TABLE Invoices "
                        "(Id INT PRIMARY KEY, Number TEXT); INSERT INTO Invoices VALUES (7,'Seven'),(11,'Eleven')")
            rows = subprocess.check_output([program, socket, str(args.pairs), str(args.reads)], text=True)
    for shape, label in enumerate(("no binds", "one ID")):
        pairs = {}
        for row in rows.splitlines():
            case, pair, arm, elapsed = map(int, row.split())
            if case == shape:
                pairs.setdefault(pair, {})[arm] = elapsed / args.reads
        packed = [pair[0] for pair in pairs.values()]
        typed = [pair[1] for pair in pairs.values()]
        gain = [100 * (1 - b / a) for a, b in zip(packed, typed, strict=True)]
        print(f"{label}: packed {statistics.median(packed):.3f}, candidate {statistics.median(typed):.3f} us/read; "
              f"paired gain {statistics.median(gain):.2f}%, wins {sum(g > 0 for g in gain)}/{len(gain)}")
        print("paired gains (%)", [round(g, 2) for g in gain])


if __name__ == "__main__":
    main()
