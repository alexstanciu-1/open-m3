"""Sample exclusive hydration stages on the 100-invoice page built by page.py."""
import argparse
import json
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile

import page

PHASES = ("object", "identity", "fields", "parent", "items", "empty")
ROWS = (100, 1782)

HEADER = r"""
#pragma once
#include <chrono>
#include <cstdio>
namespace invoice_profile {
enum Phase { object, identity, fields, parent, items, empty };
struct Counter { long long ns{}, calls{}; };
inline Counter counters[2][6];
inline unsigned visits[2]{};
inline int step;
inline bool sampled;
inline long long now() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
struct Timer {
    Counter& counter;
    long long start = now();
    ~Timer() { counter.ns += now() - start; ++counter.calls; }
};
inline void select(int index) {
    step = index;
    sampled = visits[index]++ % 31 == 0;
    if (sampled) { Timer t{counters[index][empty]}; asm volatile("" ::: "memory"); }
}
inline void boundary() {
    static bool first = true;
    if (first) {
        for (auto& row : counters) for (auto& c : row) c = {};
        visits[0] = visits[1] = 0;
        first = false;
    } else {
        for (const auto& row : counters) for (auto c : row)
            std::fprintf(stderr, "%lld %lld ", c.ns, c.calls);
        std::fprintf(stderr, "\n");
    }
}
}
"""


def timer(phase):
    return "::invoice_profile::Timer t{::invoice_profile::counters[::invoice_profile::step][::invoice_profile::" + phase + "]}; "


def instrument(work):
    header = work / "detail.hpp"
    header.write_text(HEADER)
    coarse = work / "page.hpp"
    coarse.write_text(f'#include "{header}"\n' + page.replace_once(coarse.read_text(),
                      "static bool first = true;", "::invoice_profile::boundary(); static bool first = true;"))
    loaders = 0
    consumers = 0
    owners = 0
    for path in (work / "cpp/units").glob("*.cpp"):
        original = path.read_text()
        code = original
        # The source has a root consumer site and a batched child consumer site.
        mark = "page_profile::Timer row_timer"
        if mark in code:
            assert code.count(mark) == 2
            for index in (0, 1):
                code = code.replace(mark, f"::invoice_profile::select({index}); page_profile::Timer measured_row", 1)
                consumers += 1
        pattern = r"(^owner_\w+ method_\d+_OpenM3Read_Invoice(?:Item)?_load\([^\n]*\)\n\{\n)(.*?)(\n\})"
        def loader(match):
            nonlocal loaders
            loaders += 1
            body = match[2]
            # Sample only the unique IDs in this fixed fixture. Keep each
            # generated expression intact and time the two map operations separately.
            split = re.fullmatch(r"(.*?get_or_null\([^\n]+;\n)\tif \(([^\n]+)\) \{\n"
                                 r"(\t+\w+ = [\w:]+::make\(\);\n)(\t+[^\n]+->Id = [^\n]+;\n)"
                                 r"(\t+scpp_self.objects.set\([^\n]+;\n)\t\}\n(.*?)(\treturn [^\n]+;)", body, re.S)
            assert split, body
            lookup, missing, create, set_id, insert, fields, ret = split.groups()
            def timed(phase, source):
                return "{ " + timer(phase) + source + " }\n"
            probed = ("long long start = ::invoice_profile::now();\n" + lookup +
                      "if (!(" + missing + ")) std::abort();\n" +
                      "auto& id = ::invoice_profile::counters[::invoice_profile::step][::invoice_profile::identity];\n"
                      "id.ns += ::invoice_profile::now()-start; ++id.calls;\n" +
                      timed("object", create) + timed("fields", set_id) + timed("identity", insert) +
                      timed("fields", fields) + ret)
            return match[1] + "if (::invoice_profile::sampled) {\n" + probed + "\n}\n" + body + match[3]
        code = re.sub(pattern, loader, code, flags=re.M | re.S)
        if "(receiver_owner->Items).append(" in code:
            owners += 1
            parent = re.search(r"^\s*return \(scpp_self\).objects.at\([^\n]+;", code, re.M)[0].strip()
            code = page.replace_once(code, parent, "if (::invoice_profile::sampled) { " + timer("parent") + parent + " }\n" + parent)
            item = re.search(r"\(receiver_owner->Items\).append\((.*)\); \}", code)
            assert item
            code = page.replace_once(code, item[0], "if (::invoice_profile::sampled) { auto item = " + item[1] +
                                     "; { " + timer("items") + "(receiver_owner->Items).append(std::move(item)); } } else { " +
                                     item[0] + " }")
        if code != original:
            path.write_text(f'#include "{header}"\n' + code)
    assert (loaders, consumers, owners) == (2, 2, 1)
    subprocess.run(["ninja", "--quiet", "-C", work / "native"], check=True)


def measure(program, socket, reads, mode):
    result = subprocess.run([program, socket, str(reads)], check=True, capture_output=True, text=True)
    total, count = map(int, result.stdout.split())
    assert count == reads * ROWS[0]
    row = {"page_us": total / reads}
    if mode == "plain":
        return row
    lines = result.stderr.splitlines()
    row["hydration_us"] = int(lines[-1].split()[-1]) / (reads * 1000)
    if mode == "sampled":
        values = iter(map(int, lines[0].split()))
        for index, n in enumerate(ROWS):
            phases = {name: (next(values), next(values)) for name in PHASES}
            samples = (reads * n + 30) // 31
            assert [v[1] for v in phases.values()] == [samples, 2*samples, 2*samples,
                    samples*index, samples*index, samples], phases
            empty = phases["empty"][0] / samples
            for name in PHASES[:-1]:
                ns, calls = phases[name]
                row[name] = row.get(name, 0) + (ns - calls*empty) * n / samples / 1000
        assert list(values) == []
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="invoice-hydrate-") as directory:
        work = Path(directory)
        src = page.source_for(page.folder, page.target, page.root).replace(
            (page.invoice / "selector.qquery").read_text().strip(), page.selector)
        executable = page.build(args.compiler, args.reader, args.provider, work, page.models, src)
        programs = {"plain": work / "plain", "coarse": work / "coarse", "sampled": executable}
        shutil.copy2(executable, programs["plain"])
        page.profile_native(work)
        shutil.copy2(executable, programs["coarse"])
        instrument(work)
        with page.temporary_db(work) as socket:
            expected = page.seed(socket)
            for program in programs.values():
                assert subprocess.check_output([program, socket], text=True).splitlines() == expected
            results = {mode: [] for mode in programs}
            for trial in range(9):
                modes = list(programs)
                for mode in modes[trial % 3:] + modes[:trial % 3]:
                    results[mode].append(measure(programs[mode], socket, 50, mode))
            for mode, rows in results.items():
                print(json.dumps(dict(mode=mode, medians={k: statistics.median(r[k] for r in rows) for k in rows[0]},
                                      trials=rows)), flush=True)


if __name__ == "__main__":
    main()
