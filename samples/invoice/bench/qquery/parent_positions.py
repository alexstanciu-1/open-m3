"""Measure parent attachment on the two-step invoice page with identical SQL and item hydration."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile

import page
from deferred_index import fresh_object

MODES = ("map", "hash", "direct")


def page_loop(mode):
    # All variants use the same local owner keys, capture values and typed cursors.
    # This fixture has two SELECT statements, one owner batch and no captures.
    index = {
        "map": "",
        "hash": "$positions = index_positions($ids, index_strategy::hash);",
        "direct": "$positions = index_positions($ids, index_strategy::direct, 2097152);",
    }[mode]
    destination = "$run->consume(1, $child, $rows);"
    if mode != "map":
        destination = """$position = $positions->find($rows->get_int($child->owner)) ?? -1;
                if ($position < 0) { throw new Exception("Missing invoice owner"); }
                $run->consume($position + 1, $child, $rows);"""
    return """
            $ids vector<int> = [];
            $empty vector<int> = [];
            $root = $this->steps[0];
            $session = $active->graph_step($root->statement_key);
            $parents = $root->cursor($session, $values, $empty, 0, 0);
            $size = 0;
            while (openm3_advance($parents)) {
                $size++;
                $ids[] = $parents->get_int(0);
                $run->consume(0, $root, $parents);
            }
            if (!$parents->close()) { throw new Exception($parents->error); }
            if ($size !== 100) { throw new Exception("Expected a complete invoice page"); }
            $child = $this->steps[1];
            $session = $active->graph_step($child->statement_key);
            $args dynamic = [];
            for ($i = 0; $i < $size; $i++) {
                $key = $ids[$i];
                $args[] = $key;
            }
            $sql = $child->prefix . "(?" . str_repeat(",?", $size - 1) . ")" . $child->suffix;
            $rows = $session->typed_cursor($sql, str_repeat("i", $size), $args, $child->output);
            INDEX
            while (openm3_advance($rows)) {
                DESTINATION
            }
            if (!$rows->close()) { throw new Exception($rows->error); }
""".replace("INDEX", index).replace("DESTINATION", destination)


def profile(work, exe, mode):
    """Time post-fetch row processing and the complete position-index construction separately from total runs."""
    header = work / "parent_timer.hpp"
    header.write_text('''#pragma once
#include <chrono>
#include <cstdio>
namespace parent_timer {
inline long long hydration = 0;
inline long long now() { return std::chrono::steady_clock::now().time_since_epoch()
    / std::chrono::nanoseconds(1); }
struct Row {
    long long start = now();
    ~Row() { hydration += now() - start; }
};
inline long long boundary() {
    static bool warm = true;
    if (warm) { hydration = 0; warm = false; }
    else std::fprintf(stderr, "%lld\\n", hydration);
    return now() / 1000;
}
}
''')
    changed = {}
    clocks = rows = builds = lookups = 0
    for p in (work / "cpp/units").glob("*.cpp"):
        original = p.read_text()
        code, n = re.subn(r"(::scpp::int64 bench_clock_\([^\n]*\)\n\{).*?\n\}",
                          r"\1 return parent_timer::boundary();\n}", original, flags=re.S)
        clocks += n
        variables = "cursor" if mode == "stock" else "parents|rows"
        pattern = r"(while \(openm3_advance_\(var_(?:" + variables + r")_\d+\)\) \{)"
        code, n = re.subn(pattern,
                          r"\1 parent_timer::Row row_timer;", code)
        rows += n
        code, n = re.subn(r"^(\s*[^\n;]*index_positions\([^\n;]*;)$",
                          r"auto build_start = parent_timer::now();\n\1\nparent_timer::hydration += parent_timer::now() - build_start;",
                          code, flags=re.M)
        builds += n
        lookups += original.count(".find_position(")
        if original != code:
            changed[p] = original
            p.write_text(f'#include "{header}"\n' + code)
    assert (clocks, rows, builds) == (1, 1 if mode == "stock" else 2, int(mode in ("hash", "direct"))), (clocks, rows, builds)
    assert lookups == int(mode in ("hash", "direct")), (mode, lookups)
    try:
        subprocess.run(["ninja", "--quiet", "-C", work / "native"], check=True)
        shutil.copy2(exe, work / (mode + "-profile"))
    finally:
        for p, original in changed.items():
            p.write_text(original)


def build_variants(work, compiler, reader, provider):
    source = page.source_for(page.folder, page.target, page.root).replace(
        (page.invoice / "selector.qquery").read_text().strip(), page.selector)
    exe = page.build(compiler, reader, provider, work, page.models, source)
    app = work / "app"
    adapter = app / "Invoice.graph.phs"
    runtime = app / "modules/query/provider/graph_runtime.phs"
    original = adapter.read_text()
    runtime_source = runtime.read_text()
    start = runtime_source.index("\t\t\t$keys hash<OpenM3GraphOwners,int>")
    end = runtime_source.index("\t\t\tif ($own && !$db->commit())", start)
    env = dict(os.environ, SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(provider)}}))
    shutil.copy2(exe, work / "stock")
    profile(work, exe, "stock")
    for mode in MODES:
        runtime.write_text(runtime_source[:start] + page_loop(mode) + runtime_source[end:])
        candidate = original
        if mode != "map":
            candidate = fresh_object(candidate, "Invoice")
            candidate = page.replace_once(candidate, "$this->objects->reserve(16);", "")
            candidate = page.replace_once(candidate, "$this->objects[$row->get_int($step->owner)]",
                                          "$this->roots[$index - 1]")
        adapter.write_text(candidate)
        subprocess.run(["php8.5", compiler / "compiler/main.php", "build", app,
                        compiler / "build/clang/native-layout/facts.json", work / "cpp", work / "native",
                        work / "toolchain.json"], env=env, check=True, stdout=subprocess.DEVNULL)
        shutil.copy2(exe, work / mode)
        profile(work, exe, mode)


def measure(work, socket, stride, reads, trials):
    expected = page.seed(socket, stride)
    modes = ("stock", *MODES)
    for name in (*modes, *(m + "-profile" for m in modes)):
        assert subprocess.check_output([work / name, socket], text=True).splitlines() == expected, name
    # Every mode takes every slot and follows every other mode once per four trials.
    orders = [[modes[(i + shift) % 4] for i in (0, 1, 3, 2)] for shift in range(4)]
    for profiled in (False, True):
        times = {m: [] for m in modes}
        for trial in range(trials):
            for mode in orders[trial % len(orders)]:
                exe = work / (mode + "-profile" if profiled else mode)
                run = subprocess.run([exe, socket, str(reads)], check=True, capture_output=True, text=True)
                elapsed, count = map(int, run.stdout.split())
                assert count == reads * 100
                micros = int(run.stderr) / 1000 if profiled else elapsed
                times[mode].append(micros / reads)
        for mode, samples in times.items():
            gains = [100 * (1 - b / a) for a, b in zip(times["map"], samples)]
            print(json.dumps(dict(stride=stride, mode=mode, phase="hydration" if profiled else "total",
                                  median_us=statistics.median(samples), paired_gain=statistics.median(gains),
                                  wins=sum(g > 0 for g in gains), samples=samples)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--reads", type=int, default=45)
    parser.add_argument("--trials", type=int, default=24)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="invoice-positions-") as directory:
        work = Path(directory)
        build_variants(work, args.compiler, args.reader, args.provider)
        with page.temporary_db(work) as socket:
            measure(work, socket, 1, args.reads, args.trials)
            page.sql(socket, "DROP DATABASE invoice_read")
            measure(work, socket, 4096, args.reads, args.trials)


if __name__ == "__main__":
    main()
