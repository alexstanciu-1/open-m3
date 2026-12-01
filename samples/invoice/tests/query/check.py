"""Build and check the native query parser. Pass --bench to time both parsers."""
import argparse
import json
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time

here = Path(__file__).resolve().parent
repo = here.parents[3]
library = repo / "modules/query"


def build(compiler, work):
    # The v0.2 compiler resolves source paths within the project root and writes
    # a source inventory there. Build the fixture independently of invoice writes.
    project = work / "fixture"
    project.mkdir()
    manifest = json.loads((library / "module.json").read_text())
    for source in manifest["sources"]:
        shutil.copy(library / source, project / source)
    shutil.copy(here / "main.phs", project)
    manifest.update(entry="main.phs", name="query-check")
    manifest["sources"].append("main.phs")
    (project / "module.json").write_text(json.dumps(manifest))
    generated = work / "cpp"
    facts = compiler / "build/clang/native-layout/facts.json"
    subprocess.run(["php8.5", compiler / "compiler/main.php", "project", project / "module.json",
                    facts, generated], check=True, stdout=subprocess.DEVNULL)
    bundle = json.loads((generated / "manifest.json").read_text())
    program = work / "query-check"
    subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-O2",
                    "-I", compiler / "runtime/generated/public",
                    *(generated / path for path in bundle["translation_units"]),
                    *bundle["link_inputs"], "-o", program], check=True)
    return program


def check(program):
    def tree(source):
        return subprocess.check_output([program, source], text=True).splitlines()

    assert tree("Invoices.{Number, Items.{Description WHERE Quantity > 0}}") == [
        "binds 0", "field 0 0 8 57", "field 1 10 16 16", "field 1 18 23 56",
        "where 1 37 43-51 52-53 54-55 -1 4", "field 2 25 36 36"]
    assert tree("Invoices.{Number, Items.{Description} WHERE Items.Quantity > 0}") == [
        "binds 0", "field 0 0 8 63", "where 0 38 44-49 50-58 59-60 61-62 -1 4",
        "field 1 10 16 16", "field 1 18 23 37", "field 2 25 36 36"]
    assert tree(" Invoices.{ Items . Description, Items.{Id where Quantity>=?} WHERE Id <> ? } ") == [
        "binds 2", "field 0 1 9 77", "where 0 62 68-70 71-73 74-75 1 1", "field 1 12 17 31",
        "field 2 20 31 31", "field 1 33 38 61", "where 1 43 49-57 57-59 59-60 0 5", "field 2 40 42 42"]
    for operator, code in {"=": 0, "!=": 1, "<>": 1, "<": 2, "<=": 3, ">": 4, ">=": 5}.items():
        query = f"X.{{a_2\nWhErE\tqty{operator}-12.50}}"
        i = query.index(operator)
        number = query.index("-12")
        assert tree(query)[2] == f"where 0 7 13-16 {i}-{number} {number}-{number+6} -1 {code}"
    for source, offset in [("", 0), ("A.x", 2), ("A.{}", 3), ("A.{x,}", 5),
                           ("A.{x", 4), ("A.{x.}", 5), ("A.{x}tail", 5),
                           ("A.{x WHERE a==?}", 13), ("A.{x WHERE a=}", 13),
                           ("A.{x WHERE a!=? AND }", 20), ("A.{x WHERE a=1.}", 14),
                           ("A.{x,@}", 5), ("A.{x,é}", 5), ("A.{x WHERE a.!}", 13)]:
        result = subprocess.run([program, source], capture_output=True, text=True)
        assert result.returncode == 1 and result.stdout.startswith(f"query byte {offset}: "), (source, result)
    for invalid in ("A.{x WHERE (x=?}", "A.{x WHERE x IN ?}", "A.{x WHERE x=? OR}",
                    "A.{x LIMIT -1}", "A.{x LIMIT 1.5}", "A.{x ORDER BY}", "A.{x WHERE x='unclosed}"):
        assert subprocess.run([program, invalid], capture_output=True).returncode == 1, invalid
    assert tree("A.{x WHERE (x IS NOT NULL AND y LIKE 'it''s%') OR z NOT IN (?) ORDER BY x DESC LIMIT ?,?}")[0] == "binds 3"
    deep = "A.{" + "x." * 256 + "x}"
    assert subprocess.run([program, deep], capture_output=True).returncode == 1
    print("Passed scope, byte-span, bind, comparison, and syntax-error checks.")


def benchmark(program):
    legacy = repo / "v0.1/deps/omi-frame/src/orm/query/model/QModelQuery.php"
    php = """
        require $argv[1];
        for ($i = 0; $i < (int)$argv[3]; ++$i) { $tokens = QModelQuery::Parse($argv[2]); }
        echo count($tokens);
    """
    cases = {
        "invoice lookup": "Invoices.{Number WHERE Id=?}",
        # Actual listing query in common-app/view/frontend/Home/Home.tpl
        "room occupancies": "Room_Occupancies.{Name, Occupancy WHERE Property.Id=?}",
        "nested invoice": "Invoices.{Number, Items.{Description WHERE Quantity > 0}}",
    }
    iterations = 100_000
    for name, source in cases.items():
        commands = ([program, source, str(iterations)],
                    ["php8.5", "-r", php, str(legacy), source, str(iterations)])
        times = [[], []]
        for trial in range(5):
            for index in (range(2) if trial % 2 == 0 else reversed(range(2))):
                start = time.perf_counter_ns()
                output = subprocess.check_output(commands[index], text=True)
                elapsed = time.perf_counter_ns() - start
                assert int(output) > 0
                times[index].append(elapsed / iterations / 1000)
        native, tokenizer = map(statistics.median, times)
        print(f"{name}: native tree {native:.3f} us, legacy tokens {tokenizer:.3f} us")


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("compiler", type=Path, help="prepared Simple C++ v0.2 checkout")
    args.add_argument("--bench", action="store_true")
    options = args.parse_args()
    with tempfile.TemporaryDirectory(prefix="om3-query-") as directory:
        binary = build(options.compiler.resolve(), Path(directory))
        check(binary)
        if options.bench:
            benchmark(binary)
