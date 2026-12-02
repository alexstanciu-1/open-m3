"""Compare identity indexing strategies on the unique-root, unique-item invoice page."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile

import page

MODES = ("eager", "parent", "both", "leaf", "positions")
ITEM = r"Omi\OpenM3\InvoiceProject\InvoiceItem"


def fresh_object(source, model, after=""):
    """Replace the loader's identity probe for a model known to be unique in this fixture."""
    start = source.index("    $object = hash_get_or_null")
    end = source.index("    foreach ($layout", start)
    return source[:start] + f"    $object = new Omi\\OpenM3\\InvoiceProject\\{model}();\n" + (
        "    $object->Id = $id;\n" + after + source[end:]
    )


def configure(app, originals, mode):
    """Only specialize generated files in the temporary benchmark application."""
    invoice, item, customer, runtime = originals
    invoice = fresh_object(invoice, "Invoice").replace("$this->objects->reserve(16);", "")
    assign = "$this->objects[$ids[$i]] = $this->roots[$i];"
    reserve = "$this->objects->reserve(count($ids));"
    if mode == "positions":
        invoice = invoice.replace("  private function owner(", "  private hash<int,int> $positions;\n  private function owner(")
        invoice = invoice.replace("return $this->objects[$row->get_int($step->owner)];",
                                  "return $this->roots[$this->positions[$row->get_int($step->owner)]];")
        assign = "$this->positions[$ids[$i]] = $i;"
        reserve = "$this->positions->reserve(count($ids));"
    tail = ""
    if mode in ("both", "leaf"):
        after = ""
        if mode == "both":
            after = "    $this->ids[] = $id;\n    $this->items[] = $object;\n"
            members = f"""  private vector<int> $ids;
  private vector<{ITEM}> $items;
  public function finish_items(): void {{
    $this->objects->reserve(count($this->ids));
    for ($i = 0; $i < count($this->ids); $i++) {{
      $this->objects[$this->ids[$i]] = $this->items[$i];
    }}
    $this->ids = [];
    $this->items = [];
  }}
"""
            item = item.replace("  public function load(", members + "  public function load(")
            tail = "else { $map = $this->map_InvoiceItem; if ($map !== null) { $map->finish_items(); } }"
        item = fresh_object(item, "InvoiceItem", after).replace("$this->objects->reserve(16);", "")
    signature = "function finish(int $index, const vector<int> &$ids): void"
    finish = f"""  public override {signature} {{
    if ($index === 0) {{
      {reserve}
      for ($i = 0; $i < count($ids); $i++) {{ {assign} }}
    }} {tail}
  }}
"""
    invoice = invoice.replace("  private function owner(", finish + "  private function owner(")
    customer = customer.replace("  private function owner(", "  public override " + signature + " {}\n  private function owner(")
    runtime = runtime.replace("public abstract function consume(", "public abstract " + signature + ";\n\tpublic abstract function consume(")
    runtime = page.replace_once(runtime, "$run->consume($index, $step, $cursor);\n\t}",
                                "$run->consume($index, $step, $cursor);\n\t}\n\t$run->finish($index, $owners);")
    for path, source in zip(paths(app), (invoice, item, customer, runtime), strict=True):
        path.write_text(source)


def paths(app):
    return [app / name for name in ("Invoice.graph.phs", "InvoiceItem.graph.phs", "Customer.graph.phs",
                                    "modules/query/provider/graph_runtime.phs")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="invoice-deferred-") as directory:
        work = Path(directory)
        src = page.source_for(page.folder, page.target, page.root).replace(
            (page.invoice / "selector.qquery").read_text().strip(), page.selector)
        exe = page.build(args.compiler, args.reader, args.provider, work, page.models, src)
        app = work / "app"
        originals = [p.read_text() for p in paths(app)]
        env = dict(os.environ, SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(args.provider)}}))
        for mode in MODES:
            if mode != "eager":
                configure(app, originals, mode)
                subprocess.run(["php8.5", args.compiler / "compiler/main.php", "build", app,
                                args.compiler / "build/clang/native-layout/facts.json", work / "cpp", work / "native",
                                work / "toolchain.json"], env=env, check=True, stdout=subprocess.DEVNULL)
            shutil.copy2(exe, work / mode)
        with page.temporary_db(work) as socket:
            expected = page.seed(socket)
            times = {m: [] for m in MODES}
            peaks = {m: [] for m in MODES}
            for m in MODES:
                assert subprocess.check_output([work / m, socket], text=True).splitlines() == expected
            for trial in range(20):
                i = trial % len(MODES)
                order = MODES[i:] + MODES[:i]
                if (trial // len(MODES)) % 2:
                    order = order[::-1]
                for m in order:
                    r = subprocess.run(["/usr/bin/time", "-f", "%M", work / m, socket, "65"],
                                       capture_output=True, text=True, check=True)
                    us, count = map(int, r.stdout.split())
                    assert count == 6500
                    times[m].append(us / 65)
                    peaks[m].append(int(r.stderr.strip()))
            for m in MODES:
                gains = [100 * (1 - b / a) for a, b in zip(times["eager"], times[m], strict=True)]
                print(m, "us", statistics.median(times[m]), "paired gain %", statistics.median(gains),
                      "wins", sum(g > 0 for g in gains), "peak KiB", statistics.median(peaks[m]))


if __name__ == "__main__":
    main()
