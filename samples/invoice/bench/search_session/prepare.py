"""Materialize the two unmodified PHP methods and the session DDL from a TF checkout."""
import re
import sys
from pathlib import Path

root, out = map(Path, sys.argv[1:])
search = root / "travelfuse-api/search"
writer = (search / "TravelFuse_Search_v2.php").read_text()
session = (root / "travelfuse/model/travel/Search_Session.php").read_text()
schema = (search / "TravelFuse_Session.php").read_text()

def method(source, name):
    return re.search(r"^\tpublic static function " + name + r"\(.*?^\t\}", source, re.M | re.S)[0]

(out / "tf_methods.php").write_text("<?php\nnamespace Omi\\TF;\nclass TravelFuse_Search_v2 {\n" +
    method(writer, "merge_response_batches") + "\n}\nclass Search_Session {\n" +
    method(session, "update_ready_offers_count_and_time") + "\n}\n")
tables = re.findall(r'"(CREATE TABLE IF NOT EXISTS .*?;)"', schema, re.S)
assert len(tables) == 3
(out / "schema.sql").write_text("\n".join(tables).replace("{$db_search}", "session_bench")
    .replace("{$session_key}", "bench").replace(r"\$", "$").replace(r"\\", "\\") +
    "\nCREATE TABLE Search_Sessions (`$id` INT PRIMARY KEY, Offers_Ready_Count INT, Offers_Ready_MTime DATETIME) ENGINE=InnoDB;\n"
    "INSERT INTO Search_Sessions VALUES (1,0,NULL);\n")
