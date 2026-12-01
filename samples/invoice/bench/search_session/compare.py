"""Run beside the staged binaries, generated schema and PHP methods, on a private MariaDB socket."""
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
from temporary_db import temporary_db

base = Path.cwd()
ddl = (base / "schema.sql").read_text()
tables = ["Merch_bench", "Offers_bench", "Offers_Data_bench"]

def fixture(path, count):
    size = 0
    payload_bytes = 0
    chunks = 0
    with path.open("w") as stream:
        for i in range(1, count + 1):
            hotel = json.dumps(dict(Id=i, Title=f"Hotel d'été {i}", InTourOperatorId=f"TO-{i}", Stars=4))
            fields = [str(i), hotel]
            payload_bytes += len(hotel.encode())
            for j in range(1, 4):
                code = f"{i}~{j}~2026-09-13~2026-09-20"
                meal = "Chef's half board"
                price = f"{100+i%300+j}.50"
                offer = json.dumps(dict(Code=code, Price=float(price), Currency="EUR", Meal=meal,
                                        Availability="yes", Room=f"Double {j}", Arrival="2026-09-13",
                                        Departure="2026-09-20", Terms="Operator's terms \\ season " +
                                        hashlib.sha256(code.encode()).hexdigest()))
                fields.extend((price, meal, code, offer))
                payload_bytes += len(offer.encode())
                size += 40 + len(code.encode()) + len(offer.encode())
            end = size >= 1024**2 or i == count
            if end:
                size = 0
                chunks += 1
            stream.write("\t".join([str(int(end)), *fields]) + "\n")
    return payload_bytes, chunks

with tempfile.TemporaryDirectory(dir=base) as directory:
    work = Path(directory)
    def run(mode, count):
        with tempfile.TemporaryDirectory(dir=work) as server_dir, temporary_db(Path(server_dir)) as socket:
            command = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN"]
            def sql(query):
                return subprocess.check_output(command, input=query, text=True).strip()

            sql("CREATE DATABASE session_bench; USE session_bench;" + ddl)
            cmd = ["php", base / "direct.php"] if mode == "tf" else [base / "session-writer"]
            result = subprocess.check_output([*cmd, socket, work / "input.tsv"], text=True)
            a, b = map(float, result.split())
            use = "USE session_bench; "
            totals = [int(sql(use + f"SELECT COUNT(*) FROM {table}")) for table in tables]
            assert totals == [count, 3*count, 3*count]
            assert int(sql(use + "SELECT Offers_Ready_Count FROM Search_Sessions")) == 3*count
            matched = sql(use + "SELECT COUNT(*) FROM Offers_bench o JOIN Merch_bench m ON m.`$id`=o.`$Merch` "
                          "JOIN Offers_Data_bench d USING (`$Merch`,`Index`) "
                          "WHERE d.Code=CONCAT(m.`$DB_Merch`,'~',o.`Index`,'~2026-09-13~2026-09-20')")
            assert int(matched) == 3*count
            digest = hashlib.sha256()
            for table, order in zip(tables, ["`$id`", "`$Merch`,`Index`", "`$Merch`,`Index`"]):
                digest.update(subprocess.check_output(command + ["session_bench","-e",
                    f"SELECT * FROM {table} ORDER BY {order}"]))
            return b-a, digest.hexdigest()


    count = 4000
    fixture(work / "input.tsv", count)
    warmup, _ = run("tf", count)
    count = max(100, round(count / warmup / 100) * 100)
    payload, chunks = fixture(work / "input.tsv", count)
    digest = None
    for trial in range(6):
        for mode in (("tf","orm") if trial % 2 == 0 else ("orm","tf")):
            elapsed, checksum = run(mode, count)
            if digest is None:
                digest = checksum
            assert checksum == digest
            print(json.dumps(dict(mode=mode, trial=trial+1, hotels=count, offers=3*count, rows=count*7,
                                  json_bytes=payload, chunks=chunks, elapsed=elapsed,
                                  rows_s=count*7/elapsed, sha256=digest)), flush=True)
