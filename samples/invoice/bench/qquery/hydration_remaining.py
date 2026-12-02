"""Time the gaps between the optimized invoice reader's model and map operations."""
import re
import subprocess

import page
from hydration import run_profile

PHASES = ("owner_call", "parent_map", "load", "load_return", "root_append", "owner_return",
          "dispatch", "state", "item_adapter", "item_append", "tail", "consumer_return", "empty")
ROWS = (100, 1782)


def instrument(work):
    header = work / "remaining.hpp"
    header.write_text("""
#pragma once
#include <chrono>
#include <cstdio>
namespace gaps {
enum Phase { """ + ", ".join(PHASES) + """, count };
struct Metric { long long ns{}, calls{}; };
inline Metric times[2][count];
inline unsigned visits[2]{};
inline int step;
inline bool sampled;
inline Phase current;
inline long long last;
inline long long now() {
    return std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
inline void mark(Phase next) {
    if (!sampled) return;
    auto end = now();
    auto& m = times[step][current];
    m.ns += end - last;
    ++m.calls;
    last = end;
    current = next;
}
struct Row {
    explicit Row(int index) {
        step = index;
        sampled = visits[index]++ % 31 == 0;
        if (sampled) {
            current = empty;
            last = now();
            mark(empty);
            mark(owner_call);
        }
    }
    ~Row() { mark(empty); sampled = false; }
};
struct ParentReturn { ~ParentReturn() { mark(owner_return); } };
inline void boundary() {
    static bool first = true;
    if (first) {
        for (auto& row : times) for (auto& m : row) m = {};
        visits[0] = visits[1] = 0;
        first = false;
    } else {
        for (const auto& row : times) for (auto m : row) std::fprintf(stderr, "%lld %lld ", m.ns, m.calls);
        std::fprintf(stderr, "\\n");
    }
}
}
""")
    coarse = work / "page.hpp"
    coarse.write_text(f'#include "{header}"\n' + page.replace_once(coarse.read_text(),
                      "static bool first = true;", "::gaps::boundary(); static bool first = true;"))
    loaders = owners = callers = 0
    for path in (work / "cpp/units").glob("*.cpp"):
        original = path.read_text()
        code = original
        code, count = page.sample_consumer(code, "::gaps::Row probe{static_cast<int>(INDEX)}; ")
        callers += count
        pattern = r"(^owner_\w+ method_\d+_OpenM3Read_Invoice(?:Item)?_load\([^\n]*\)\n\{\n)(.*?)(\n\})"
        def loader(match):
            nonlocal loaders
            loaders += 1
            body = page.replace_once(match[2], "\n\treturn ", "\n\t::gaps::mark(::gaps::load_return);\n\treturn ")
            return match[1] + "::gaps::mark(::gaps::load);\n" + body + match[3]
        code = re.sub(pattern, loader, code, flags=re.M | re.S)
        if "(receiver_owner->Items).append(" in code:
            owners += 1
            def before(text, phase):
                return page.replace_once(code, text, f"::gaps::mark(::gaps::{phase}); " + text)
            code = page.replace_once(code, "return (scpp_self).objects.at(",
                                     "::gaps::mark(::gaps::parent_map); ::gaps::ParentReturn end; return (scpp_self).objects.at(")
            code = before("(scpp_self.roots).append(var_owner_3);", "root_append")
            code = before("return var_owner_3;", "owner_return")
            code = before("auto receiver_owner = var_step_1;", "dispatch")
            code = before("[[maybe_unused]] scpp::string var_state_7", "state")
            code = before("[[maybe_unused]] owner_OpenM3Read_InvoiceItem var_read_InvoiceItem_8", "item_adapter")
            action = re.search(r'(\{ auto receiver_owner = var_owner_3; )\(receiver_owner->Items\).append\((.*)\); \}', code)
            assert action
            code = page.replace_once(code, action[0], action[1] + "auto item = " + action[2] +
                                     "; ::gaps::mark(::gaps::item_append); (receiver_owner->Items).append(std::move(item)); "
                                     "::gaps::mark(::gaps::tail); }")
            state = re.search(r'argument_\d+_0 = scpp::string\{"Items", 5\}[^\n]+?; \}', code)[0]
            code = page.replace_once(code, state, state + " ::gaps::mark(::gaps::tail);")
            # After the action loop, before local owners and call parameters unwind.
            code, ends = re.subn(r"(void scpp_records::OpenM3Read_Invoice::scpp_slot_consume_[^\n]+\n\{.*?)(\n\})",
                                 r"\1\n::gaps::mark(::gaps::consumer_return);\2", code, flags=re.S)
            assert ends == 1
        if original != code:
            path.write_text(f'#include "{header}"\n' + code)
    assert (loaders, owners, callers) == (2, 1, 1)
    subprocess.run(["ninja", "--quiet", "-C", work / "native"], check=True)


def measure(program, socket, reads, mode):
    result = subprocess.run([program, socket, str(reads)], check=True, text=True, capture_output=True)
    total, rows = map(int, result.stdout.split())
    assert rows == reads * ROWS[0]
    out = {"page_us": total / reads}
    if mode == "plain":
        return out
    lines = result.stderr.splitlines()
    out["hydration_us"] = int(lines[-1].split()[-1]) / (1000 * reads)
    if mode == "sampled":
        it = iter(map(int, lines[0].split()))
        for i, size in enumerate(ROWS):
            data = {phase: (next(it), next(it)) for phase in PHASES}
            samples = (size * reads + 30) // 31
            expected = (1, i, 1, 1, 1-i, 1, 1, 1-i, i, i, 1, 1, 2)
            assert [v[1] for v in data.values()] == [samples * n for n in expected], data
            ns, calls = data["empty"]
            for phase in PHASES[:-1]:
                elapsed, events = data[phase]
                out[phase] = out.get(phase, 0) + (elapsed - events*ns/calls) * size / samples / 1000
        assert list(it) == []
    return out


if __name__ == "__main__":
    run_profile(__doc__, instrument, measure)
