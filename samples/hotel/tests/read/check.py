"""Compare the archived QQuery reader with a native OpenM3 Hotel query on the same socket."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
repo = here.parents[3]
sys.path.insert(0, str(repo / "samples/invoice/bench"))
from temporary_db import temporary_db


def build(compiler, reader, provider, work, models=None, main_source=None):
    app = work / "app"
    models = models or here / "model"
    subprocess.run([sys.executable, "-B", repo / "reader/generate.py", reader, compiler, app,
                    "--storage", *sorted(models.glob("*.model"))], check=True)
    (app / "main.phs").write_text(main_source or (here / "main.phs.in").read_text().replace(
        "HOTEL_SELECTOR", (here / "selector.qquery").read_text().strip()))
    sources = sorted(p.name for p in app.glob("*.phs") if p.name != "openm3.entry.phs")
    common = json.loads((repo / "module.json").read_text())
    for name in common["sources"]:
        if name.startswith("modules/") and name != "modules/model/app_root.phs":
            (app / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / name, app / name)
            sources.append(name)
    for dependency in common["dependencies"].values():
        name = Path(dependency["path"]) / "module.json"
        shutil.copyfile(repo / name, app / name)
    inputs = sorted(str(p.relative_to(app)) for p in (app / "model").glob("*.json"))
    manifest = dict(name="hotel_read", entry="main.phs", general_api=True, sources=sources,
                    dependencies=common["dependencies"], expression_providers={"query": {
                        "provider": "openm3.orm", "inputs": inputs}})
    (app / "module.json").write_text(json.dumps(manifest))
    toolchain = work / "toolchain.json"
    toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
        "-std=c++23", "-stdlib=libc++", "-O1", "-I", str(compiler / "runtime/generated/public")]}))
    env = dict(os.environ, SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(provider)}}))
    subprocess.run(["php8.5", compiler / "compiler/main.php", "build", app,
                    compiler / "build/clang/native-layout/facts.json", work / "cpp", work / "native", toolchain],
                   check=True, env=env)
    return work / "native/program"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("compiler", "reader", "provider"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    expected = ["hotel 20", "link 201 1 Pool 1", "link 202 2 Spa 0",
                "hotel 30", "link 301 1 Pool 1", "hotel 40"]
    with tempfile.TemporaryDirectory(prefix="hotel-read-") as directory:
        work = Path(directory)
        source = (here / "main.phs.in").read_text().replace("HOTEL_SELECTOR", (here / "selector.qquery").read_text().strip())
        source = source.replace("return 0;", (here / "rooms.phs.in").read_text().replace(
            "ROOM_SELECTOR", (here / "rooms.qquery").read_text().strip()) + "\nreturn 0;")
        program = build(args.compiler.resolve(), args.reader.resolve(), args.provider.resolve(), work, main_source=source)
        with temporary_db(work) as socket:
            subprocess.run(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}"],
                           input=(here / "fixture.sql").read_bytes(), check=True)
            # The archived PHP reader accesses undefined keys in its sparse metadata arrays.
            omi = subprocess.check_output(["php", "-d", "error_reporting=E_ERROR|E_PARSE",
                                          here / "omi.php", socket], text=True).splitlines()
            omi += subprocess.check_output(["php", "-d", "error_reporting=E_ERROR|E_PARSE",
                                           here / "omi.php", socket, "rooms"], text=True).splitlines()
            expected += ["property 7", "room 101", "rate 502 42 Standard", "room 102",
                         "property 8", "room 201", "rate 504 42 Standard", "property 9"]
            native = subprocess.check_output([program, socket], text=True).splitlines()
            assert omi == expected, ("Omi", omi, expected)
            assert native == omi, ("OpenM3", native, "Omi", omi)
            print("\n".join(native))
            print("Hotel read parity passed.")


if __name__ == "__main__":
    main()
