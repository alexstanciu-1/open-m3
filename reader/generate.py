"""Write Simple C++ classes, native reflection and byte maps from model-reader output."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def generate(reader, compiler, output, models, flavor):
    result = subprocess.run([reader, compiler / "compiler/boot.php", "--generate" if flavor == "php" else "--generate-js", *models],
                            stdout=subprocess.PIPE, check=True)
    output.mkdir(parents=True, exist_ok=True)
    records = [json.loads(row) for row in result.stdout.splitlines()]
    suffix = ".phs" if flavor == "php" else ".js"
    classes = [output / (data["name"] + suffix) for data in records]
    if len(set(classes)) != len(models) or len(classes) != len(models):
        raise ValueError("Generation requires a distinct output class for each input model")
    if len({model.stem for model in models}) != len(models):
        raise ValueError("Duplicate input model filename")
    generated = []
    for model, target, data in zip(models, classes, records, strict=True):
        units = [(target, data["code"], data["mappings"])]
        if data["rule_code"]:
            units.append((target.with_suffix(".rules.js"), data["rule_code"], data["rule_mappings"]))
        for unit, code, mappings in units:
            mapping = {"source": os.path.relpath(model, output), "generated": unit.name, "mappings": mappings}
            unit.write_bytes(code.encode())
            unit.with_suffix(unit.suffix + ".map.json").write_text(json.dumps(mapping, indent=2) + "\n")
            generated.append(unit)
    if flavor == "php":
        attrs = output / "openm3.attributes.phs"
        attrs.write_bytes(Path(__file__).with_name("attributes.phs").read_bytes())
        generated.append(attrs)
        root = output / "openm3.app_root.phs"
        root.write_bytes((Path(__file__).resolve().parents[1] / "modules/model/app_root.phs").read_bytes())
        generated.append(root)
    return generated, {model.stem: data["metadata"] for model, data in zip(models, records, strict=True)}


def publish_metadata(directory, models):
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        for name, metadata in models.items():
            (Path(tmp) / (name + ".json")).write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n")
        for artifact in Path(tmp).iterdir():
            artifact.replace(directory / artifact.name)


def model_diagnostic(line, sources):
    match = re.fullmatch(r"(.+):(\d+):(\d+): (.*)", line)
    if not match:
        return line
    target = Path(match[1])
    map_file = target.with_suffix(target.suffix + ".map.json")
    if target not in sources or not map_file.is_file():
        return line
    lines = target.read_bytes().split(b"\n")
    row, col = int(match[2]), int(match[3])
    offset = sum(len(part) + 1 for part in lines[:row - 1]) + col - 1
    mapping = json.loads(map_file.read_bytes())
    for section in mapping["mappings"]:
        begin, end = section["generated"]
        if begin <= offset < end:
            original = section["original"][0]
            if section["mode"] == "copy":
                original += offset - begin
            model = (target.parent / mapping["source"]).resolve()
            prefix = model.read_bytes()[:original]
            newline = b"\n"
            location = f"{prefix.count(newline) + 1}:{original - prefix.rfind(newline)}"
            return f"{model}:{location}: {match[4]} ({section['symbol']})"
    return line


def reflect(compiler, sources, output):
    # Reflection prepares a project. A dedicated empty entry also works for library-only builds.
    entry = output / "openm3.entry.phs"
    entry.write_text("return 0;\n")
    project = output / "openm3.module.json"
    project.write_text(json.dumps({"name": "openm3_models", "entry": entry.name,
                                  "sources": [entry.name, *(p.name for p in sources)]}, indent=2) + "\n")
    result = subprocess.run(["php8.5", compiler / "compiler/main.php", "reflection", "project", project,
                             compiler / "build/clang/native-layout/facts.json"], capture_output=True)
    if result.returncode:
        for line in result.stderr.decode().splitlines():
            print(model_diagnostic(line, sources), file=sys.stderr)
        return result.returncode
    (output / "reflection.hpp").write_bytes(result.stdout)
    return 0


def source_flavor(path):
    return {".phs": "php", ".js": "js"}[path.suffix]


def compile_program(compiler, entry, sources, build):
    bundle = build / "cpp"
    runtime = compiler / "build/clang"
    root = Path(os.path.commonpath([entry.parent, sources[0].parent]))
    logical_entry = entry.relative_to(root)
    args = ["php8.5", compiler / "compiler/main.php", "program", root, logical_entry,
            runtime / "native-layout/facts.json", bundle, source_flavor(entry), logical_entry]
    for source in sources:
        args.extend([source_flavor(source), source.relative_to(root)])
    result = subprocess.run(args, stderr=subprocess.PIPE, text=True)
    if result.returncode:
        for line in result.stderr.splitlines():
            print(model_diagnostic(line, sources), file=sys.stderr)
        return result.returncode
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-I", compiler / "runtime/generated/public",
                    *(bundle / unit for unit in manifest["translation_units"]),
                    runtime / "libscpp_runtime.a", "-o", build / "program"], check=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reader", type=Path)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--flavor", choices=("php", "js"), default="php", help="generated model syntax (default: php)")
    parser.add_argument("--metadata-dir", type=Path, help="directory for native runtime model JSON (default: OUTPUT/model)")
    parser.add_argument("--entry", type=Path, help="compile and link these classes with a .phs or .js entry")
    args = parser.parse_args()
    try:
        sources, metadata = generate(args.reader.resolve(), args.compiler.resolve(), args.output.resolve(), args.models, args.flavor)
        status = reflect(args.compiler.resolve(), sources, args.output.resolve())
        if status:
            sys.exit(status)
        if args.entry:
            status = compile_program(args.compiler.resolve(), args.entry.resolve(), sources, args.output.resolve())
            if status:
                sys.exit(status)
        publish_metadata(args.metadata_dir or args.output / "model", metadata)
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
