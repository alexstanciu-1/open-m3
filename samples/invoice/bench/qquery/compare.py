"""Measure checked Hotel and invoice graph reads through archived PHP QQuery and compiled OpenM3."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

repo = Path(__file__).resolve().parents[4]
hotel = repo / "samples/hotel/tests/read"
invoice = repo / "samples/invoice/tests/query/omi"
sys.path.insert(0, str(hotel))
from check import build, temporary_db

cases = [
    (hotel, hotel / "model", "HotelRead\\Hotel", "Hotels",
     ["hotel 20", "link 201 1 Pool 1", "link 202 2 Spa 0", "hotel 30", "link 301 1 Pool 1", "hotel 40"]),
    (invoice, repo / "samples/invoice/src/model", "Omi\\OpenM3\\InvoiceProject\\Invoice", "Invoices",
     ["invoice 7 INV-007", "item 71 paper", "item 72 ink", "invoice 11 INV-011"]),
]


def source_for(folder, target, root):
    template = (folder / "main.phs.in").read_text()
    expression = "query { " + (folder / "selector.qquery").read_text().strip() + " }"
    token = "query { " + ("HOTEL_SELECTOR" if root == "Hotels" else "INVOICE_SELECTOR") + " }"
    wrapper = f"function read_graph(): vector<{target}>\n{{\n\treturn {expression};\n}}\n"
    bench = """
if (count($args) > 2) {
	$reads = (int)$args[2];
	for ($i = 0; $i < 10; $i++) { read_graph(); }
	$start = bench_clock($db);
	$count = 0;
	for ($i = 0; $i < $reads; $i++) { $count += count(read_graph()); }
	$end = bench_clock($db);
	echo ($end - $start), " ", $count, "\\n";
	return 0;
}
"""
    clock = """
function bench_clock(mysqli $db): int
{
	$result mysqli_result = $db->query("SELECT CAST(UNIX_TIMESTAMP(NOW(6))*1000000 AS UNSIGNED) AS bench_clock");
	$row = $result->fetch_row();
	return (int)$row[0];
}
"""
    return wrapper + clock + template.replace(token, "read_graph()").replace("OpenM3Query::use_connection($db);",
        "OpenM3Query::use_connection($db);\n" + bench)


def sql(socket, statement):
    return subprocess.check_output(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"],
                                   text=True, input=statement)


def count_calls(socket, command):
    sql(socket, "SET GLOBAL general_log=OFF; SET GLOBAL log_output='TABLE'; TRUNCATE mysql.general_log; SET GLOBAL general_log=ON;")
    try:
        subprocess.run([*command, "1"], check=True, stdout=subprocess.DEVNULL)
    finally:
        sql(socket, "SET GLOBAL general_log=OFF;")
    # Read the batch between clock markers from the runner's connection only.
    records = sql(socket, "SELECT thread_id,command_type,REPLACE(REPLACE(argument,CHAR(10),' '),CHAR(9),' ') "
                          "FROM mysql.general_log ORDER BY event_time").splitlines()
    active = None
    counts = Counter()
    clocks = 0
    for line in records:
        thread, kind, query = line.split("\t", 2)
        if query.startswith("SELECT CAST(UNIX_TIMESTAMP") and kind == "Query":
            clocks += 1
            if clocks == 2:
                break
            active = thread
        elif thread == active:
            key = query.lstrip().split()[0].upper() if kind == "Query" else kind
            counts[key] += 1
    assert clocks == 2, records
    return dict(counts)


def run_case(folder, models, target, root, expected, args, work, socket):
    work.mkdir()
    program = build(args.compiler, args.reader, args.provider, work, models, source_for(folder, target, root))
    sql(socket, (folder / "fixture.sql").read_text())
    commands = {"Omi": ["php", "-d", "error_reporting=E_ERROR|E_PARSE", folder / "omi.php", socket],
                "OpenM3": [program, socket]}
    times = {key: [] for key in commands}
    memory = {key: [] for key in commands}
    cpu = {key: [] for key in commands}
    for key, command in commands.items():
        assert subprocess.check_output(command, text=True).splitlines() == expected, key
    roots = sum(line.startswith(("hotel ", "invoice ")) for line in expected)
    for trial in range(args.trials):
        for key in list(commands)[::(-1 if trial % 2 else 1)]:
            usage = work / "usage"
            out = subprocess.check_output(["/usr/bin/time", "-f", "%M %U %S", "-o", usage,
                                           *commands[key], str(args.reads)], text=True)
            micros, count = map(int, out.split())
            assert count == args.reads * roots
            times[key].append(micros / args.reads)
            rss, user, system = usage.read_text().split()
            memory[key].append(int(rss))
            cpu[key].append((float(user) + float(system)) * 1e6 / args.reads)
    for key, command in commands.items():
        print(json.dumps(dict(graph=root, reader=key, median_us=statistics.median(times[key]),
                              trials_us=times[key], process_cpu_us_per_read=statistics.median(cpu[key]),
                              peak_rss_kib=statistics.median(memory[key]),
                              warm_server_commands=count_calls(socket, command))), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=lambda s: Path(s).resolve())
    parser.add_argument("--reads", type=int, default=200)
    parser.add_argument("--trials", type=int, default=7)
    args = parser.parse_args()
    if min(args.reads, args.trials) < 1:
        parser.error("reads and trials must be positive")
    with tempfile.TemporaryDirectory(prefix="qquery-compare-") as directory:
        work = Path(directory)
        with temporary_db(work) as socket:
            for case in cases:
                run_case(*case, args, work / case[3], socket)


if __name__ == "__main__":
    main()
