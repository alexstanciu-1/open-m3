"""Write Simple C++ JS-flavor classes and byte maps from model-reader output."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def generate(reader, compiler, output, models):
    result = subprocess.run([reader, compiler / "compiler/boot.php", "--generate", *models],
                            stdout=subprocess.PIPE, check=True)
    output.mkdir(parents=True, exist_ok=True)
    records = [json.loads(row) for row in result.stdout.splitlines()]
    generated = [output / (data["name"] + ".js") for data in records]
    if len(set(generated)) != len(models) or len(generated) != len(models):
        raise ValueError("Generation requires a distinct output class for each input model")
    if len({model.stem for model in models}) != len(models):
        raise ValueError("Duplicate input model filename")
    for model, target, data in zip(models, generated, records, strict=True):
        mapping = {"source": os.path.relpath(model, output), "generated": target.name,
                   "mappings": data["mappings"]}
        target.write_bytes(data["code"].encode())
        target.with_suffix(".js.map.json").write_text(json.dumps(mapping, indent=2) + "\n")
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
    if target not in sources:
        return line
    lines = target.read_bytes().split(b"\n")
    row, col = int(match[2]), int(match[3])
    offset = sum(len(part) + 1 for part in lines[:row - 1]) + col - 1
    mapping = json.loads(target.with_suffix(".js.map.json").read_bytes())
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


def compile_program(compiler, entry, sources, build):
    bundle = build / "cpp"
    runtime = compiler / "build/clang"
    root = Path(os.path.commonpath([entry.parent, sources[0].parent]))
    logical_entry = entry.relative_to(root)
    args = ["php8.5", compiler / "compiler/main.php", "program", root, logical_entry,
            runtime / "native-layout/facts.json", bundle, "js", logical_entry]
    for source in sources:
        args.extend(["js", source.relative_to(root)])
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
    parser.add_argument("--metadata-dir", type=Path, help="directory for native runtime model JSON (default: OUTPUT/model)")
    parser.add_argument("--entry", type=Path, help="compile and link these classes with a JS-flavor entry")
    args = parser.parse_args()
    try:
        sources, metadata = generate(args.reader.resolve(), args.compiler.resolve(), args.output.resolve(), args.models)
        if args.entry:
            status = compile_program(args.compiler.resolve(), args.entry.resolve(), sources, args.output.resolve())
            if status:
                sys.exit(status)
        publish_metadata(args.metadata_dir or args.output / "model", metadata)
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
