"""Build and publish the standalone Simple C++ query provider."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def provider_project(repo, compiler, output):
    project = repo / "query-provider.module.json"
    if not (compiler / "runtime/generated/public/scpp/mysqli/stmt_read_one_int_string.hpp").is_file():
        return project

    # Only the historical one-pair decoder benchmark uses this custom compiler publication.
    staged = output / "typed-pair-project"
    manifest = json.loads(project.read_bytes())
    sources = {Path(name) for name in manifest["sources"]}
    for dependency in manifest["dependencies"].values():
        if "path" in dependency:
            directory = Path(dependency["path"])
            definition = directory / "module.json"
            sources.add(definition)
            sources.update(directory / name for name in json.loads((repo / definition).read_bytes())["sources"])
    for name in sources:
        (staged / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / name, staged / name)
    (staged / manifest["entry"]).write_text("return serve_query_provider(true);\n")
    shutil.copy2(project, staged / "module.json")
    return staged / "module.json"


repo = Path(__file__).resolve().parents[3]
compiler, output = (Path(arg).resolve() for arg in sys.argv[1:])
output.mkdir(parents=True, exist_ok=True)
project = provider_project(repo, compiler, output)
toolchain = output / "toolchain.json"
toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
    "-std=c++23", "-stdlib=libc++", "-O2", "-I", str(compiler / "runtime/generated/public")]}))
subprocess.run(["php8.5", compiler / "compiler/main.php", "build", project,
                compiler / "build/clang/native-layout/facts.json", output / "cpp", output / "native", toolchain], check=True)
with tempfile.TemporaryDirectory(dir=output) as staging:
    binary = Path(staging) / "openm3-query-provider"
    shutil.copy2(output / "native/program", binary)
    binary.replace(output / binary.name)
