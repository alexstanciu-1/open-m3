"""Profile a warm 100-invoice page on the same socket, SQL snapshot and data."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from compare import build, cases, count_calls, invoice, repo, source_for, sql, temporary_db

folder, models, target, root, _ = cases[1]
selector = (invoice / "selector.qquery").read_text().strip().replace("LIMIT 2", "LIMIT 100")
bench = Path(__file__).resolve().parent
DB_PHASES = ("state", "snapshot", "prepare", "execute", "result_setup", "fetch", "commit")


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Expected exactly one profiling boundary: {old}")
    return text.replace(old, new)


def seed(socket, stride=1):
    ddl = (invoice / "fixture.sql").read_text().split("INSERT INTO Invoices")[0]
    sql(socket, ddl + f"""
        INSERT INTO Invoices SELECT 1+(seq-1)*{stride},1,CONCAT('INV-',seq) FROM seq_1_to_120;
        INSERT INTO InvoiceItems SELECT i.seq*100+n.seq,1+(i.seq-1)*{stride},CONCAT('line-',i.seq,'-',n.seq),
            IF(i.seq=100 OR MOD(n.seq,4)=0,5,20) FROM seq_1_to_120 i CROSS JOIN seq_1_to_24 n;
    """)
    expected = []
    for i in range(1, 101):
        expected.append(f"invoice {1+(i-1)*stride} INV-{i}")
        for n in range(1, 25):
            if i != 100 and n % 4:
                expected.append(f"item {i*100+n} line-{i}-{n}")
    return expected


def stage_php(work, profile):
    work.mkdir()
    def source(path):
        return path.read_text().replace("__DIR__", repr(str(path.parent)))

    main = source(invoice / "omi.php")
    for filename, relative in [("legacy.php", "../../../bench/qquery/legacy.php"),
                               ("bench.php", "../../../bench/qquery/bench.php"),
                               ("selector.qquery", "selector.qquery")]:
        main = replace_once(main, repr(str(invoice)) + " . '/" + relative + "'", repr(str(work / filename)))
    (work / "selector.qquery").write_text(selector)
    (work / "omi.php").write_text(main)
    legacy = source(bench / "legacy.php")
    driver = source(bench / "bench.php")
    if profile:
        # Keep recursion, object creation and the archived row loop intact.
        query = (repo / "v0.1/deps/omi-frame/src/orm/query/model/QSqlParserQuery.php").read_text()
        query = replace_once(query, "$result = $conn->query($exe_q);",
                             "$st = hrtime(true); $ok = $conn->real_query($exe_q); "
                             "$GLOBALS['page_ns']['execute'] += hrtime(true)-$st; "
                             "$st = hrtime(true); $result = $ok ? $conn->store_result() : false; "
                             "$GLOBALS['page_ns']['result_setup'] += hrtime(true)-$st;")
        query = replace_once(query, "while (($row = $result->fetch_assoc()))",
                             "$startLoop = hrtime(true); $fetchNs = 0;\n"
                             "while (true)")
        query = replace_once(query, "if ($redundant_links) {\n\t\t\t\t\t\t# keep",
                             "$st = hrtime(true); $row = $result->fetch_assoc(); $fetchNs += hrtime(true)-$st;\n"
                             "                    if (!$row) break;\n                    if ($redundant_links) {\n\t\t\t\t\t\t# keep")
        query = replace_once(query, '//echo "Load time:', "$GLOBALS['page_hydrate'] += hrtime(true)-$startLoop-$fetchNs;\n"
                             "                $GLOBALS['page_ns']['fetch'] += $fetchNs;\n                " + '//echo "Load time:')
        (work / "QSqlParserQuery.php").write_text(query)
        legacy = replace_once(legacy, "require " + repr(str(bench)) + ' . "/../../../../v0.1/deps/omi-frame/src/orm/query/model/$class.php";',
                              "if ($class === 'QSqlParserQuery') require " + repr(str(work / "QSqlParserQuery.php")) +
                              "; else require " + repr(str(bench)) + ' . "/../../../../v0.1/deps/omi-frame/src/orm/query/model/$class.php";')
        driver = driver.replace("$db->query('BEGIN", "$st = hrtime(true); $db->query('BEGIN").replace(
            "ONLY; END');", "ONLY; END'); $GLOBALS['page_ns']['snapshot'] += hrtime(true)-$st;").replace(
            "$db->commit();", "$st = hrtime(true); $db->commit(); $GLOBALS['page_ns']['commit'] += hrtime(true)-$st;")
        clock = "(int)$db->connection->query($clock)->fetch_row()[0]"
        reset = "$GLOBALS['page_ns'] = array_fill_keys([" + ",".join(map(repr, DB_PHASES)) + "], 0); $GLOBALS['page_hydrate'] = 0;"
        driver = replace_once(driver, "<?php", "<?php\n" + reset)
        driver = replace_once(driver, "$start = " + clock, reset + " $start = hrtime(true)/1000")
        driver = replace_once(driver, "$end = " + clock + ";", "$end = hrtime(true)/1000;\n"
                              "fwrite(STDERR, implode(' ', $GLOBALS['page_ns']).' '.$GLOBALS['page_hydrate'].PHP_EOL);")
    (work / "legacy.php").write_text(legacy)
    (work / "bench.php").write_text(driver)
    return ["php", "-d", "error_reporting=E_ERROR|E_PARSE", work / "omi.php"]


def profile_native(work):
    # Wrap individual connector calls and only the row consumer (after fetching).
    names = ("query", "prepare", "execute_values", "execute_id_slice", "stmt_execute", "stmt_get_result", "stmt_open_cursor", "cursor_next", "stmt_open_typed_cursor", "cursor_advance", "fetch_row", "commit")
    header = work / "page.hpp"
    wrappers = ['#include <chrono>', '#include <cstdio>', '#include <utility>']
    wrappers.extend(f'#include <scpp/mysqli/{name}.hpp>' for name in names)
    wrappers.append("""
namespace page_profile {
using Clock = std::chrono::steady_clock;
struct Times { long long state{}, snapshot{}, prepare{}, execute{}, result_setup{}, fetch{}, commit{}; };
inline Times times;
inline long long hydrate{};
inline long long ns() { return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now().time_since_epoch()).count(); }
struct Timer {
    long long& counter;
    long long start = ns();
    ~Timer() { counter += ns() - start; }
};
inline long long boundary() {
    static bool first = true;
    auto now = ns();
    if (first) { times = {}; hydrate = 0; first = false; }
    else std::fprintf(stderr, "%lld %lld %lld %lld %lld %lld %lld %lld\\n", times.state, times.snapshot,
        times.prepare, times.execute, times.result_setup, times.fetch, times.commit, hydrate);
    return now / 1000;
}
""")
    phases = dict(query="snapshot", prepare="prepare", execute_values="execute", execute_id_slice="execute", stmt_execute="execute", stmt_get_result="result_setup",
                  stmt_open_cursor="result_setup", cursor_next="fetch", stmt_open_typed_cursor="result_setup", cursor_advance="fetch",
                  fetch_row="fetch", commit="commit", state_query="state", state_fetch="state")
    for wrapper, phase in phases.items():
        name = {"state_query": "query", "state_fetch": "fetch_row"}.get(wrapper, wrapper)
        wrappers.append(f"template<class... A> inline decltype(auto) {wrapper}(A&&... a) {{ "
                        f"Timer t{{times.{phase}}}; return scpp::mysqli_api::{name}(std::forward<A>(a)...); }}")
    header.write_text("\n".join(wrappers) + "\n}\n")
    clocks = consumers = 0
    for path in (work / "cpp/units").glob("*.cpp"):
        original = path.read_text()
        code, count = re.subn(r"(::scpp::int64 bench_clock_\([^\n]*\)\n\{).*?\n\}",
                              r"\1 return page_profile::boundary();\n}", original, flags=re.S)
        clocks += count
        marker = "(receiver_payload).scpp_slot_consume_"
        consumers += code.count(marker)
        code = code.replace(marker, "page_profile::Timer row_timer{page_profile::hydrate}; " + marker)
        for name in names:
            code = code.replace(f"::scpp::mysqli_api::{name}(", f"page_profile::{name}(")
        if '"SELECT @@in_transaction, @@autocommit"' in code:
            code, queries = re.subn(r'page_profile::query(?=\([^;\n]*"SELECT @@in_transaction)', 'page_profile::state_query', code)
            code, fetches = re.subn(r'page_profile::fetch_row(?=\(var_flags_)', 'page_profile::state_fetch', code)
            assert queries == fetches == 1
        if code != original:
            path.write_text(f'#include "{header}"\n' + code)
    assert (clocks, consumers) == (1, 1), (clocks, consumers)
    subprocess.run(["ninja", "--quiet", "-C", work / "native"], check=True)


def sample_consumer(code, probe):
    # The common streaming loop passes the step index to the generated consume method.
    pattern = r"(page_profile::Timer row_timer\{page_profile::hydrate\}; )(?=\(receiver_payload\)\.scpp_slot_consume_\w+\((\w+),)"
    return re.subn(pattern, lambda m: m[1] + probe.replace("INDEX", m[2]), code)


def measure(commands, socket, reads, trials, profiled):
    samples = {key: [] for key in commands}
    for trial in range(trials):
        for key in list(commands)[::1 if trial % 2 == 0 else -1]:
            result = subprocess.run([*commands[key], socket, str(reads)], check=True, text=True, capture_output=True)
            micros, count = map(float, result.stdout.split())
            assert count == reads * 100
            row = [micros / reads]
            if profiled:
                *phase_ns, hydrate_ns = map(int, result.stderr.split())
                assert len(phase_ns) == len(DB_PHASES)
                phases = {name: ns / 1000 / reads for name, ns in zip(DB_PHASES, phase_ns)}
                assert phases["prepare"] == 0 and (phases["state"] > 0) == (key == "OpenM3")
                assert all(phases[name] > 0 for name in ("snapshot", "execute", "result_setup", "fetch", "commit"))
                row.extend([sum(phases.values()), hydrate_ns / 1000 / reads])
                row.append(row[0] - sum(row[1:]))
                assert min(row) > 0, row
                row.extend(phases.values())
            samples[key].append(row)
    for key, trials in samples.items():
        # Report all phases from the same median-latency trial.
        selected = sorted(trials)[len(trials)//2]
        print(json.dumps(dict(reader=key, profiled=profiled, median_us=selected[:4],
                              db_us=dict(zip(DB_PHASES, selected[4:])),
                              trial_us=[x[0] for x in trials])), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--reads", type=int, default=25)
    parser.add_argument("--trials", type=int, default=7)
    args = parser.parse_args()
    if args.reads < 1 or args.trials < 1 or not args.trials % 2:
        parser.error("Use positive reads and an odd number of trials")
    with tempfile.TemporaryDirectory(prefix="invoice-page-") as directory:
        work = Path(directory)
        src = source_for(folder, target, root).replace((invoice / "selector.qquery").read_text().strip(), selector)
        program = build(args.compiler, args.reader, args.provider, work, models, src)
        control = work / "control"
        shutil.copy2(program, control)
        profile_native(work)
        with temporary_db(work) as socket:
            expected = seed(socket)
            for profile in (False, True):
                commands = {"Omi": stage_php(work / str(profile), profile), "OpenM3": [program if profile else control]}
                for key, cmd in commands.items():
                    output = subprocess.check_output([*cmd, socket], text=True).splitlines()
                    assert output == expected, (key, len(output), len(expected))
                    if not profile:
                        print(key, count_calls(socket, [*cmd, socket]), flush=True)
                measure(commands, socket, args.reads, args.trials, profile)


if __name__ == "__main__":
    main()
