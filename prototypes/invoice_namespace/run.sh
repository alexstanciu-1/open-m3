#!/usr/bin/env bash
set -eu
compiler=$(realpath "${1:?pass the prepared Simple C++ checkout}")
project=$(cd "$(dirname "$0")" && pwd)
build=$(mktemp -d)
echo "Build directory: $build"
python3 - "$compiler" "$build" <<'PY'
import json
from pathlib import Path
import sys

compiler, build = map(Path, sys.argv[1:])
(build / "toolchain.json").write_text(json.dumps({
    "cxx": "clang++", "jobs": 1,
    "flags": ["-std=c++23", "-stdlib=libc++", "-O2", "-I", str(compiler / "runtime/generated/public")],
}))
PY
php8.5 "$compiler/compiler/main.php" build "$project/module.json" \
    "$compiler/build/clang/native-layout/facts.json" "$build/cpp" "$build/native" "$build/toolchain.json"
"$build/native/program"
