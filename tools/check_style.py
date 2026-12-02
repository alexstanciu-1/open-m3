"""Check changed handwritten PHP and Simple C++ PHP-flavor lines against the style guide."""

import argparse
import os
from pathlib import Path
import re
import subprocess


def git(*args):
    return subprocess.check_output(["git", *args])


def paths(*args):
    return {Path(os.fsdecode(path)) for path in git(*args).split(b"\0") if path}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="HEAD", help="commit to compare the worktree against")
    args = parser.parse_args()
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel").rstrip(b"\n")))
    base = git("rev-parse", "--verify", "--end-of-options", args.base + "^{commit}").decode().strip()
    untracked = paths("ls-files", "--others", "--exclude-standard", "-z")
    changed = paths("diff", "--no-renames", "--diff-filter=AMT", "--name-only", "-z", base, "--")
    failed = False
    for path in sorted(changed | untracked):
        if path.suffix not in {".phs", ".php"} or path.parts[0] == "v0.1" or "generated" in path.parts:
            continue
        if path.is_symlink() or not path.is_file():
            continue
        ranges = "all"
        if path not in untracked:
            diff = git("diff", "--no-ext-diff", "--no-color", "--no-renames", "-U0", base, "--", path)
            hunks = re.findall(rb"^@@ -[0-9,]+ \+(\d+)(?:,(\d+))? @@", diff, re.MULTILINE)
            ranges = ",".join(f"{int(start)}:{int(count or b'1')}" for start, count in hunks)
        result = subprocess.run(["php", "tools/check_php_layout.php", path, ranges])
        failed |= result.returncode != 0
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
