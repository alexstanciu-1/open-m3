"""Build and publish the standalone Simple C++ query provider."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


repo = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(repo / "tools"))
from tool_project import tool_project

compiler, output = (Path(arg).resolve() for arg in sys.argv[1:])
output.mkdir(parents=True, exist_ok=True)
typed_pair = (compiler / "runtime/generated/public/scpp/mysqli/stmt_read_one_int_string.hpp").is_file()
override = b"return serve_query_provider(true);\n" if typed_pair else None
project = tool_project(repo / "query-provider.module.json", output / "project", override)
toolchain = output / "toolchain.json"
toolchain.write_text(json.dumps({"cxx": "clang++", "flags": [
    "-std=c++23", "-stdlib=libc++", "-O2", "-I", str(compiler / "runtime/generated/public")]}))
subprocess.run(["php8.5", compiler / "compiler/main.php", "build", project,
                compiler / "build/clang/native-layout/facts.json", output / "cpp", output / "native", toolchain], check=True)
with tempfile.TemporaryDirectory(dir=output) as staging:
    binary = Path(staging) / "openm3-query-provider"
    shutil.copy2(output / "native/program", binary)
    binary.replace(output / binary.name)
