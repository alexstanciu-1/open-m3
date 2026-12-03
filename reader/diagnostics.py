"""Run a Simple C++ project or build command and translate JSON diagnostics to authored bytes."""
import json
from pathlib import Path
import subprocess
import sys


def translate(record, project, module):
    path = record.get("path")
    start, end = record.get("start"), record.get("end")
    if not path or start is None or end is None:
        return record
    target = (project / path.removeprefix(module + "/")).resolve()
    sidecar = target.with_name(target.name + ".map.json")
    if not sidecar.is_file():
        return record
    mapping = json.loads(sidecar.read_bytes())
    sections = mapping["mappings"]
    for index, section in enumerate(sections):
        left, right = section["generated"]
        final_point = index == len(sections) - 1 and start == end == right
        if (left <= start < right and end <= right) or final_point:
            first, last = section["original"]
            if section["mode"] == "copy":
                first, last = first + start - left, first + end - left
            elif start == end:
                last = first
            source = (target.parent / mapping["source"]).resolve()
            return dict(record, path=str(source), start=first, end=last)
    return record


def run(command, project):
    result = subprocess.run([*command, "--diagnostics=json"], stderr=subprocess.PIPE)
    if result.stderr:
        try:
            report = json.loads(result.stderr)
            manifest = project / "module.json" if project.is_dir() else project
            module = json.loads(manifest.read_bytes())["name"]
            report["diagnostics"] = [translate(d, manifest.parent, module) for d in report["diagnostics"]]
            print(json.dumps(report, ensure_ascii=False), file=sys.stderr)
        except (ValueError, KeyError, OSError):
            sys.stderr.buffer.write(result.stderr)
    return result.returncode


if __name__ == "__main__":
    if len(sys.argv) < 6 or sys.argv[3] not in {"project", "build"}:
        sys.exit("usage: diagnostics.py PHP COMPILER_MAIN project|build MANIFEST FACTS ...")
    sys.exit(run(sys.argv[1:], Path(sys.argv[4]).resolve()))
