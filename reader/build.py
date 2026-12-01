"""Build the Simple C++ reader and its embedded PHP host with the Linux Clang preset."""
import argparse
import json
from pathlib import Path
import shlex
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("simplecpp", type=Path, help="prepared v0.2 compiler checkout")
parser.add_argument("output", type=Path, help="build directory")
parser.add_argument("--php-prefix", type=Path, help="extracted PHP 8.5 SDK prefix containing include/php and lib")
args = parser.parse_args()
scpp = args.simplecpp.resolve()
out = args.output.resolve()
out.mkdir(parents=True, exist_ok=True)
app = Path(__file__).resolve().parent
runtime = scpp / "build/clang"
bundle = out / "generated"
subprocess.run(["php8.5", scpp / "compiler/main.php", "project", app.parent / "reader.module.json",
                runtime / "native-layout/facts.json", bundle], check=True)
manifest = json.loads((bundle / "manifest.json").read_text())
if args.php_prefix:
    prefix = args.php_prefix.resolve()
    inc = prefix / "include/php/20250925"
    php_includes = [f"-I{inc / part}" for part in ("", "main", "Zend", "TSRM")]
    php_link = [f"-L{prefix}/lib", f"-Wl,-rpath,{prefix}/lib"]
else:
    php_includes = shlex.split(subprocess.check_output(["php-config8.5", "--includes"], text=True))
    php_link = []
# The embedded host owns main; the generated source unit supplies read_model.
units = [bundle / path for path in manifest["sources"].values()]
subprocess.run(["clang++", "-std=c++23", "-stdlib=libc++", "-O2", *php_includes,
                "-I", scpp / "runtime/generated/public",
                f'-DOPENM3_FRAGMENT_ADAPTER="{app / "fragment.php"}"', app / "host.cpp",
                *units, *manifest["link_inputs"], *php_link, "-lphp8.5", "-o", out / "model-reader"], check=True)
