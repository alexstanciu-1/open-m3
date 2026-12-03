"""Stage an explicit-source build tool separately from application generator outputs."""
import json
from pathlib import Path


def tool_project(project, staged, entry_override=None):
    repo = project.parent
    manifest = json.loads(project.read_bytes())
    files = {Path(p) for p in manifest["sources"]}
    for dependency in manifest["dependencies"].values():
        if "path" in dependency:
            directory = Path(dependency["path"])
            definition = directory / "module.json"
            files.add(definition)
            files.update(directory / p for p in json.loads((repo / definition).read_bytes())["sources"])
    for name in sorted(files):
        target = staged / name
        data = entry_override if name == Path(manifest["entry"]) and entry_override else (repo / name).read_bytes()
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != data:
            target.write_bytes(data)
    target = staged / "module.json"
    target.write_bytes(project.read_bytes())
    return target
