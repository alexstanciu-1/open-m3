"""Stage a retained invoice build with its real generator and provider declarations."""
import json
import os
from pathlib import Path
import shutil
import subprocess


def stage_app(repo, work):
    app = work / "app"
    manifest = json.loads((repo / "module.json").read_bytes())
    files = set(manifest["sources"])
    for dep in manifest["dependencies"].values():
        directory = Path(dep["path"])
        files.add(directory / "module.json")
        files.update(directory / p for p in json.loads((repo / directory / "module.json").read_bytes())["sources"])
    for pattern in manifest["generator"]["inputs"]:
        files.update(p.relative_to(repo) for p in repo.glob(pattern))
    for file in files:
        (app / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(repo / file, app / file)
    (app / "module.json").write_text(json.dumps(manifest))
    return app, app / manifest["entry"]


def build_app(work, compiler, reader, provider):
    app = work / "app"
    env = dict(os.environ, SCPP_SOURCE_GENERATORS=json.dumps({"openm3.models": str(reader.with_name("openm3-modelgen"))}),
               SCPP_EXPRESSION_PROVIDERS=json.dumps({"openm3.orm": {"executable": str(provider)}}))
    cmd = ["php8.5", compiler / "compiler/main.php", "build", app, compiler / "build/clang/native-layout/facts.json",
           work / "cpp", work / "native", reader.with_name("toolchain.json")]

    result = subprocess.run(cmd, env=env, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout)
    return work / "native/program"
