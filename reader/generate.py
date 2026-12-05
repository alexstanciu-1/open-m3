"""Write Simple C++ classes, native reflection and byte maps from model-reader output."""
from diagnostics import run as run_with_diagnostics

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def generate(reader, compiler, output, models, flavor, include_support=True, reflection=False):
    php = shutil.which("php8.5")
    if not php:
        raise ValueError("PHP 8.5 CLI executable not found")
    result = subprocess.run([reader, Path(php).resolve(), compiler.resolve() / "compiler/host/fragment_worker.php", "--generate" if flavor == "php" else "--generate-js",
                             *(["--reflection"] if reflection else []), *models],
                            stdout=subprocess.PIPE, check=True)
    output.mkdir(parents=True, exist_ok=True)
    records = [json.loads(row) for row in result.stdout.splitlines()]
    classes = [output / (data["name"] + data["suffix"]) for data in records]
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
    if include_support and any(path.suffix == ".phs" for path in classes):
        if reflection:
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


def storage_rows(reader, metadata, *, mode="--storage", layout=None):
    entry, = (m for m in metadata.values() if m.get("orm.entry"))
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        publish_metadata(directory, metadata)
        manifest = directory / "inputs"
        manifest.write_text(json.dumps([str(directory / (name + ".json")) for name in metadata]))
        result = subprocess.check_output([reader, mode, *([layout] if layout else []), entry["name"], entry["namespace"], manifest])
    return sorted(json.loads(result), key=lambda row: row[0].count("."))


def storage_header(reader, metadata, output):
    rows = storage_rows(reader, metadata)
    lines = [Path(__file__).with_name("storage.hpp.in").read_text()]
    ids = {row[0]: i for i, row in enumerate(rows)}
    occurrences = []
    table_ids = {}
    for i, (path, table, identity, owner, junction, target, reference, columns) in enumerate(rows):
        prefix, name = path.rsplit(".", 1)
        parent = ids[prefix] if "." in prefix else -1
        model = 'entry_model' if parent == -1 else f'*edge_{parent}.target'
        lines.append(f'inline constexpr auto& edge_{i} = member({model}, {json.dumps(name, ensure_ascii=False)});')
        # A table and its native field slots are shared by every route to that model.
        if table not in table_ids:
            table_ids[table] = i
            lines.append(f'inline constexpr std::array<Column, {len(columns)}> columns_{i} = {{{{')
            for key, sql_type, implicit, not_null, auto, sequence, declared, effective in columns:
                literal = json.dumps(key, ensure_ascii=False)
                field = "nullptr" if implicit and key != identity else f'member(*edge_{i}.target, {literal}).field'
                fields = [literal, json.dumps(sql_type), json.dumps(sequence, ensure_ascii=False), field,
                          json.dumps(not_null), json.dumps(auto), json.dumps(declared)]
                lines.append('    {' + ', '.join(fields) + '},')
            lines.append('}};')
        overrides = [str(slot) for slot, column in enumerate(columns) if column[-2] != column[-1]]
        lines.append(f'inline constexpr std::array<size_t, {len(overrides)}> overrides_{i} = '
                     + '{' + ', '.join(overrides) + '};')
        names = ', '.join(json.dumps(value, ensure_ascii=False) for value in (table, identity, owner, junction, target, reference))
        occurrences.append(f'    {{&edge_{i}, {parent}, {names}, columns_{table_ids[table]}, overrides_{i}}},')
    lines.extend([f'inline constexpr std::array<Occurrence, {len(rows)}> occurrences = {{{{',
                  *occurrences, '}};', '}'])
    (output / "openm3_storage.hpp").write_text("\n".join(lines) + "\n")
    return {table: identity for _, table, identity, *_ in rows}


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


def model_project(output, sources, entry, *, reflection=False):
    staged = output / ("openm3.entry" + (entry.suffix if entry else ".phs"))
    if entry:
        if entry.resolve() != staged:
            staged.write_bytes(entry.read_bytes())
    else:
        staged.write_text("return 0;\n")
    project = output / "openm3.module.json"
    project.write_text(json.dumps({"name": "openm3_models", "entry": staged.name, "reflection": reflection,
                                  "dependencies": {"runtime": {"modules": ["numeric"]}},
                                  "sources": [staged.name, *(p.name for p in sources)]}, indent=2) + "\n")
    return project


def reflect(compiler, project, facts, sources, output, library):
    args = ["php8.5", compiler / "compiler/main.php", "reflection", "project", project, facts, "openm3", "orm"]
    if not library:
        args.append("--require-one=orm.entry")
    result = subprocess.run(args, capture_output=True)
    if result.returncode:
        for line in result.stderr.decode().splitlines():
            print(model_diagnostic(line, sources), file=sys.stderr)
        return result.returncode
    (output / "openm3_reflection.hpp").write_bytes(result.stdout)
    (output / "reflection.hpp").write_text('#pragma once\n#include "openm3_reflection.hpp"\n')
    return 0


def compile_program(compiler, project, facts, sources, build):
    bundle = build / "cpp"
    args = ["php8.5", compiler / "compiler/main.php", "project", project, facts, bundle]
    status = run_with_diagnostics(args, project)
    if status:
        return status
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-I", compiler / "runtime/generated/public",
                    *(bundle / unit for unit in manifest["translation_units"]),
                    *manifest["link_inputs"], "-o", build / "program"], check=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reader", type=Path)
    parser.add_argument("compiler", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("models", type=Path, nargs="+")
    parser.add_argument("--flavor", choices=("php", "js"), default="php", help="generated model syntax (default: php)")
    parser.add_argument("--reflection", action="store_true", help="emit model attributes and native reflection headers")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--storage", action="store_true", help="generate the application ORM mapping for native queries")
    mode.add_argument("--library", action="store_true", help="generate reflection without requiring an ORM entry model")
    parser.add_argument("--metadata-dir", type=Path, help="directory for native runtime model JSON (default: OUTPUT/model)")
    parser.add_argument("--entry", type=Path, help="compile and link these classes with a .phs or .js entry")
    args = parser.parse_args()
    try:
        reflection = args.reflection or args.storage or args.library
        sources, metadata = generate(args.reader.resolve(), args.compiler.resolve(), args.output.resolve(), args.models, args.flavor, reflection=reflection)
        project = model_project(args.output.resolve(), sources, args.entry, reflection=reflection)
        facts = args.compiler.resolve() / "build/clang/native-layout/facts.json"
        if reflection:
            status = reflect(args.compiler.resolve(), project, facts, sources, args.output.resolve(), args.library)
            if status:
                sys.exit(status)
        if args.entry:
            status = compile_program(args.compiler.resolve(), project, facts, sources, args.output.resolve())
            if status:
                sys.exit(status)
        if args.storage:
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "modules/orm/read/generator"))
            from graph_models import graph_models

            identities = storage_header(args.reader.resolve(), metadata, args.output)
            for filename, code in graph_models(metadata, identities):
                target = args.output / filename
                if not target.exists() or target.read_text() != code:
                    target.write_text(code)
        publish_metadata(args.metadata_dir or args.output / "model", metadata)
    except (ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
