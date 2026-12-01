"""Seed the invoice read workload and report the native driver's nanosecond samples."""
from collections import defaultdict
import math
from statistics import mean, median
import subprocess

from temporary_db import temporary_db


def profile(work, binary):
    with temporary_db(work) as socket:
        cli = ["mariadb", "--no-defaults", f"--socket={socket}", "-uroot", "-BN"]
        version = subprocess.check_output(cli, input="""
            CREATE DATABASE read_profile;
            USE read_profile;
            CREATE TABLE Invoices (Id INT PRIMARY KEY, Number VARCHAR(50), IssueDate DATE);
            CREATE TABLE InvoiceItems (Id INT PRIMARY KEY, InvoiceId INT NOT NULL,
                Description VARCHAR(128), Quantity DECIMAL(20,4), INDEX (InvoiceId));
            INSERT INTO Invoices SELECT seq, CONCAT('INV-',seq),
                IF(MOD(seq,2)=0,'2026-01-03',NULL) FROM seq_1_to_1000;
            INSERT INTO InvoiceItems SELECT (i.Id-1)*5+s.seq, i.Id,
                CONCAT('Invoice item description ',i.Id,'/',s.seq), s.seq+0.25
                FROM Invoices i CROSS JOIN seq_1_to_5 s WHERE MOD(i.Id,5)<>0;
            SELECT VERSION();
        """, text=True).strip()
        for stride in (1, 2):
            if stride == 2:
                subprocess.run([*cli, "read_profile"], input="""
                    UPDATE Invoices SET Id=Id*2 ORDER BY Id DESC;
                    UPDATE InvoiceItems SET InvoiceId=InvoiceId*2;
                """, text=True, check=True)
            print("Consecutive parent IDs" if stride == 1 else "Sparse parent IDs")
            raw = subprocess.check_output([binary, socket, str(stride)], text=True)
            report(raw, version)


def report(raw, version):
    samples = defaultdict(list)
    for line in raw.splitlines():
        if line.startswith("server,"):
            _, n, protocol, root, items = line.split(",")
            print(f"Server only (us, separate pass): {n} invoices, {protocol}, root {root}, items {items} (-1 = unavailable)")
            continue
        count, mode, *ns = map(int, line.split(","))
        samples[count, mode].append([v / 1000 for v in ns])
    stages = ("ORM parse", "ORM plan", "ORM decoders", "DB/driver prepare", "client bind/render", "DB+transfer root",
              "DB+transfer items", "driver fetch", "ORM decode", "ORM attach", "mixed release")
    print(f"MariaDB {version}; microseconds per read; 51 samples after 5 warmups per mode")
    print("invoices mode " + " | ".join((*stages, "other", "instrumented mean", "control p50", "control p95")))
    for n in (1, 100, 1000):
        for mode, name in enumerate(("prepared fresh", "prepared reused", "direct fresh", "direct reused")):
            averages = [mean(values) for values in zip(*samples[n, mode], strict=True)]
            control = sorted(row[-1] for row in samples[n, mode+4])
            assert len(control) == len(samples[n, mode]) == 51
            *phases, total = averages
            other = total - sum(phases)
            print(n, name, " | ".join(f"{value:.2f}" for value in
                  (*phases, other, total, median(control), control[math.ceil(.95 * len(control))-1])))
