"""Install the standalone native query provider into a build directory."""
from pathlib import Path
import json
import subprocess
import sys

repo = Path(__file__).resolve().parents[3]
compiler, output = (Path(arg).resolve() for arg in sys.argv[1:])
output.mkdir(parents=True, exist_ok=True)
cpp = output / "cpp"
subprocess.run(["php8.5", compiler / "compiler/main.php", "project", repo / "query-provider.module.json",
                compiler / "build/clang/native-layout/facts.json", cpp], check=True)
bundle = json.loads((cpp / "manifest.json").read_text())
subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-O2", "-I", compiler / "runtime/generated/public",
                Path(__file__).with_name("host.cpp"), *(cpp / unit for unit in bundle["sources"].values()),
                *bundle["link_inputs"], "-o", output / "openm3-query-provider"], check=True)
