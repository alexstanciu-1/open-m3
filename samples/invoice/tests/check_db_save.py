"""Usage: python3 tests/check_db_save.py SCPP_ROOT TOOLCHAIN_JSON INVOICE_BINARY [MODEL_READER]"""
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

sample = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(sample / "bench"))
from fixture_manifest import fixture_manifest
from temporary_db import temporary_db

compiler, toolchain, invoice = (Path(arg).resolve() for arg in sys.argv[1:4])
with tempfile.TemporaryDirectory(prefix="om3-save-") as directory:
    work = Path(directory)
    app = work / "app"
    app.mkdir()
    entry = (sample / "module.json").resolve()
    manifest = fixture_manifest(entry.parent)
    for source in [*manifest["sources"], *manifest["expression_providers"]["query"]["inputs"]]:
        origin = Path(__file__).with_name("db_save.phs") if source == manifest["entry"] else entry.parent / source
        (app / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(origin, app / source)
    for dependency in manifest["dependencies"].values():
        module = Path(dependency["path"]) / "module.json"
        shutil.copy(entry.parent / module, app / module)
    def compile_writer():
        extra = sorted(str(p.relative_to(app)) for p in (app / "samples/invoice/generated").glob("*.graph.phs")
                       if str(p.relative_to(app)) not in manifest["sources"])
        (app / "module.json").write_text(json.dumps(dict(manifest, sources=manifest["sources"] + extra)))
        build = subprocess.run(["php", compiler / "compiler/main.php", "build", app,
                                compiler / "build/clang/native-layout/facts.json", work / "generated",
                                work / "native", toolchain], capture_output=True, text=True)
        if build.returncode:
            raise RuntimeError(build.stderr or build.stdout)

    if len(sys.argv) > 4:
        invalid = work / "invalid-selectors"
        invalid.mkdir()
        (invalid / "typo.phs").write_text("return Invoice::{Items.{Quanity}};")
        invalid_output = work / "invalid-output"
        rejected = subprocess.run([sys.executable, sample / "refresh_writer.py", Path(sys.argv[4]).resolve(), compiler,
                                   "--selectors", invalid, "--output", invalid_output], capture_output=True, text=True)
        assert rejected.returncode and "App.Invoices.Items.Quanity" in rejected.stderr and not invalid_output.exists()
        # Both selectors must use the same prepared invoice occurrence, including the nested item mask.
        sys.path.insert(0, str(sample))
        from write.generator.save_selectors import compile_selection
        definitions = [json.loads(path.read_text()) for path in (sample / "model").glob("*.json")]
        types = {model["name"]: model for model in definitions}
        probe = work / "app-selector.phs"
        def prepared(expression):
            probe.write_text(f"return {expression};")
            return compile_selection(compiler, probe, types["App"], types)

        for relative in ("Customers.Name", "Invoices.Items.Quantity", "Customers.{Name,Email},Invoices.Number"):
            assert prepared(relative) == prepared(f"App::{relative}"), relative
        invoice_mask = prepared("Invoice::{Id,Number,Items.{*}}")
        assert prepared("App::{Invoices.{Id,Number,Items.{*}}}") == invoice_mask
        assert prepared("Invoices.{Id,Number,Items.{*}}") == invoice_mask
        assert prepared("Customers.{Email}") == prepared("App::{Customers.{Email}}")
        assert prepared("Customers") == prepared("App::Customers") == prepared("App::{Customers}")
        assert prepared("Invoices./* fields */{Number}") == prepared("Invoice::{Number}")
        invoice_star = prepared("Invoice::*")
        assert invoice_star == prepared("Invoices.{*}") == prepared(
            "Invoice::{Number,CustomerName,IssueDate,DueDate,TaxRate,Customer.{Id}}")
        assert prepared("*") == prepared("App::*") == prepared("App::{*}")
        assert prepared("App::{*,Customers.{Email}}") == prepared("*,Customers.{Email}")
        probe.write_text("return Customers.{Eamil};")
        try:
            compile_selection(compiler, probe, types["App"], types)
        except ValueError as error:
            assert "App.Customers.Eamil" in str(error), error
        else:
            raise AssertionError("Accepted a misspelled field on the root customer occurrence")
        route_models = work / "route-models"
        shutil.copytree(sample / "src/model", route_models)
        root = route_models / "app.model"
        root.write_text(root.read_text().replace("    Invoices: {", """    OtherInvoices: {
      type: "Invoice", "type.list": true, "struct.sub": true,
      properties: { Items: { properties: { Quantity: { required: false } } } }
    },
    Invoices: {"""))
        subprocess.run([sys.executable, sample / "refresh_writer.py", Path(sys.argv[4]).resolve(), compiler,
                        "--models", route_models, "--output", app / "samples/invoice/generated"], check=True)
    compile_writer()
    ddl = subprocess.check_output([invoice, r"Omi\OpenM3\InvoiceProject", "--sql"], cwd=sample, text=True)
    with temporary_db(work) as socket:
        subprocess.run(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}"],
                       input="CREATE DATABASE invoice_test; USE invoice_test;\n" + ddl +
                       "ALTER TABLE InvoiceItems ADD CONSTRAINT reject_description "
                       "CHECK (Description <> 'reject-test-row'); INSERT INTO Customers (Name) VALUES ('A'), ('B');", text=True, check=True)
        grants = ["CREATE USER 'child_delete'@'localhost'", "GRANT SELECT, UPDATE ON invoice_test.* TO 'child_delete'@'localhost'"]
        for table in ("Invoice_Id_seq", "Invoices", "InvoiceItems"):
            grants.append(f"GRANT INSERT ON invoice_test.{table} TO 'child_delete'@'localhost'")
        for table in ("InvoiceItems", "InvoiceDeliveryNotes", "InvoiceRecipients"):
            grants.append(f"GRANT DELETE ON invoice_test.{table} TO 'child_delete'@'localhost'")
        subprocess.run(["mariadb", "--no-defaults", "-uroot", f"--socket={socket}"],
                       input=";".join(grants), text=True, check=True)
        subprocess.run([work / "native/program", socket], cwd=work, check=True)

        cli = ["mariadb", "--no-defaults", "-uroot", f"--socket={socket}", "-BN", "invoice_test"]
        def query(sql):
            return subprocess.check_output(cli, input=sql, text=True).splitlines()

        assert query("SELECT COUNT(*) FROM information_schema.REFERENTIAL_CONSTRAINTS "
                     "WHERE CONSTRAINT_SCHEMA='invoice_test'") == ["0"]
        assert query("SELECT COUNT(*) FROM Invoices") == ["100"]
        assert query("SELECT i.CustomerName, r.CustomerId FROM InvoiceRecipients r JOIN Invoices i "
                     "ON r.InvoiceId=i.Id ORDER BY i.CustomerName,r.CustomerId") == [
                         "Customer 0\t1", "Customer 0\t2", "Customer 1\t2"]
        assert query("SELECT i.CustomerName,n.Text FROM InvoiceDeliveryNotes n "
                     "LEFT JOIN Invoices i ON i.Id=n.Id") == ["Customer 0\tReception"]
        assert query("SELECT COUNT(*) FROM InvoiceItems") == ["300"]
        assert query("SELECT COUNT(*) FROM InvoiceRecipients") == ["3"]
        assert query("SELECT GROUP_CONCAT(Name ORDER BY Id) FROM Customers") == ["A,B"]
        for table in ("InvoiceRecipients", "InvoiceDeliveryNotes"):
            duplicate = subprocess.run(cli, input=f"INSERT INTO {table} SELECT * FROM {table} LIMIT 1",
                                       capture_output=True, text=True)
            assert duplicate.returncode and "1062" in duplicate.stderr, duplicate.stderr
        print("Verified shared recipients, optional delivery notes, uniqueness, missing-customer rollback and zero foreign keys.")

        if len(sys.argv) > 4:
            subprocess.run([work / "native/program", socket, "--two-routes"], cwd=work, check=True)

        if len(sys.argv) > 4:
            files = work / "occurrence-models.json"
            files.write_text(json.dumps([str(path) for path in (sample / "model").glob("*.json")]))
            def schema_preview(mode):
                return subprocess.check_output([sys.argv[4], mode, "App", r"Omi\OpenM3\InvoiceProject", files], text=True)
            query("CREATE DATABASE occurrence_test")
            def occurrence_sql(sql):
                return subprocess.check_output([*cli[:-1], "occurrence_test"], input=sql, text=True).splitlines()
            occurrence_sql(schema_preview("--occurrence-ddl") + schema_preview("--entry-init"))
            occurrence_sql("UPDATE `$App` SET Misc_Scalar='original';"
                           "ALTER TABLE Invoices ADD CONSTRAINT late_entry_failure CHECK (Number <> 'reject-entry-test');"
                           "INSERT INTO Invoices (Id,Number,CustomerName) SELECT seq,'original','keep' FROM seq_1_to_501")
            def entry_save(mode):
                return subprocess.run([work / "native/program", socket, "--entry-save", mode], capture_output=True, text=True)
            def entry_state():
                return occurrence_sql("SELECT Id,Misc_Scalar FROM `$App`; SELECT Number,COUNT(*) FROM Invoices GROUP BY Number")
            failure = entry_save("fail")
            assert failure.returncode and "late_entry_failure" in failure.stdout, failure
            assert entry_state() == ["1\toriginal", "original\t501"]
            for mode in ("selected", "default"):
                occurrence_sql("UPDATE `$App` SET Misc_Scalar='original'; UPDATE Invoices SET Number='original'")
                done = entry_save(mode)
                assert done.returncode == 0, done
                assert entry_state() == ["1\tedited entry", "edited invoice\t501"]
            occurrence_sql("UPDATE Invoices SET Number='keep'")
            assert entry_save("null").returncode == 0
            assert entry_state() == ["1\tNULL", "keep\t501"]
            assert entry_save("excluded").returncode == 0
            assert entry_state() == ["1\tNULL", "edited invoice\t501"]
            occurrence_sql("INSERT INTO Customers (Id,Name) VALUES (71,'address owner');"
                           "ALTER TABLE Invoices_Address ADD CONSTRAINT reject_second_address CHECK (Street <> 'reject address')")
            run = subprocess.run([work / "native/program", socket, "--owned-addresses"], capture_output=True, text=True)
            assert run.returncode == 0, run
            first, second = map(int, run.stdout.split())
            assert first != second and min(first, second) > 0
            assert occurrence_sql("SELECT Id,CustomerId,Street FROM Customers_Address") == [f"{first}\t71\tcustomer edited"]
            assert occurrence_sql("SELECT Id,InvoiceId,Street FROM Invoices_Address") == [f"{second}\t1\tinvoice edited"]
            print("Verified owned Address at two paths, shared sequence, wrong-home rollback and same-object retry.")
            occurrence_sql("DELETE FROM `$App` WHERE Id=1")
            failure = entry_save("selected")
            assert failure.returncode and "Unknown Id at App" in failure.stdout, failure
            print("Verified default and selected entry/invoice saves, late batch rollback, explicit NULL and missing entry.")

        def invoice_rows():
            return {table: query(f"SELECT * FROM {table} ORDER BY Id")
                    for table in ("Invoices", "InvoiceItems", "InvoiceDeliveryNotes")}

        before = invoice_rows()
        links_sql = "SELECT InvoiceId, CustomerId FROM InvoiceRecipients ORDER BY InvoiceId, CustomerId"
        query("INSERT INTO Customers (Id,Name) VALUES (3,'C')")
        customers_sql = "SELECT * FROM Customers ORDER BY Id"
        customers = query(customers_sql)
        original_links = query(links_sql)
        owner, = query("SELECT InvoiceId FROM InvoiceRecipients WHERE CustomerId=1")

        def edit(remove, add):
            return subprocess.run([work / "native/program", socket, "--edit-recipients", owner, str(remove), str(add)],
                                  cwd=work, capture_output=True, text=True)

        failed = edit(2, 999)
        assert failed.returncode and "Unknown Customer" in failed.stdout, failed
        assert query(links_sql) == original_links
        expected = set(original_links) - {f"{owner}\t2"} | {f"{owner}\t3"}
        for _ in range(2):
            swap = edit(2, 3)
            assert swap.returncode == 0, swap
            assert set(query(links_sql)) == expected
            assert query(customers_sql) == customers
            assert invoice_rows() == before
        print("Verified recipient swap, unchanged other links and customers, replay and rollback.")
        restore = edit(3, 2)
        assert restore.returncode == 0 and query(links_sql) == original_links, restore
        links = [row.split("\t") for row in query(links_sql)]
        assert len({owner for owner, customer in links if customer == "2"}) == 2
        query(f"UPDATE Invoices SET CustomerId=2 WHERE Id={owner}")
        held = subprocess.run([work / "native/program", socket, "--delete-shared-customer"], cwd=work, capture_output=True, text=True)
        assert held.returncode and "Target is referenced" in held.stdout, held
        assert query(f"SELECT CustomerId FROM Invoices WHERE Id={owner}") == ["2"]
        assert query(links_sql) == original_links and query(customers_sql) == customers
        query(f"UPDATE Invoices SET CustomerId=NULL WHERE Id={owner}")
        subprocess.run([work / "native/program", socket, "--delete-shared-customer"], cwd=work, check=True)
        assert query("SELECT Id, Name FROM Customers ORDER BY Id") == ["1\tA", "3\tC"]
        assert query(links_sql) == [f"{owner}\t{customer}" for owner, customer in links if customer != "2"]
        assert invoice_rows() == before
        print("Verified deleting shared customer 2 removed both of its links and preserved all invoice data.")

        remove_id, update_id, keep_id = query(f"SELECT Id FROM InvoiceItems WHERE InvoiceId={owner} ORDER BY Id")
        foreign_id, = query(f"SELECT Id FROM InvoiceItems WHERE InvoiceId<>{owner} ORDER BY Id LIMIT 1")
        query(f"UPDATE InvoiceItems SET UnitPrice=3.7500 WHERE Id={update_id}")
        before = invoice_rows()
        customers = query(customers_sql)
        links_before = query(links_sql)

        def item_edit(remove, update, description):
            return subprocess.run([work / "native/program", socket, "--edit-items", owner, remove, update, description],
                                  cwd=work, capture_output=True, text=True)

        for remove, update, description, error in [
            (foreign_id, update_id, "New line", "incorrect owner"),
            (remove_id, foreign_id, "New line", "incorrect owner"),
            (remove_id, update_id, "reject-test-row", "reject_description"),
        ]:
            result = item_edit(remove, update, description)
            assert result.returncode and error in result.stdout, result
            assert invoice_rows() == before

        result = item_edit(remove_id, update_id, "New line")
        assert result.returncode == 0, result
        after = invoice_rows()
        original = {row.split("\t")[0]: row for row in before["InvoiceItems"]}
        changes = {row.split("\t")[0]: row for row in after["InvoiceItems"]}
        assert original.keys() - changes.keys() == {remove_id}
        added_id, = changes.keys() - original.keys()
        assert changes[added_id].split("\t") == [added_id, owner, "New line", "2.5000", "NULL"]
        assert changes[update_id].split("\t") == [update_id, owner, "Revised line", "1.2500", "NULL"]
        assert all(changes[key] == original[key] for key in original.keys() & changes.keys() if key != update_id)
        assert after["Invoices"] == before["Invoices"] and after["InvoiceDeliveryNotes"] == before["InvoiceDeliveryNotes"]
        assert query(customers_sql) == customers and query(links_sql) == links_before
        print("Verified owned item delete, partial update and insert, owner isolation and late-failure rollback.")

        note_owner, = query("SELECT i.Id FROM Invoices i LEFT JOIN InvoiceDeliveryNotes n ON n.Id=i.Id "
                            "WHERE n.Id IS NULL ORDER BY i.Id LIMIT 1")
        other_notes = set(after["InvoiceDeliveryNotes"])
        assert other_notes
        for args, expected in [
            (["--set-note", note_owner, "Leave at reception"], {f"{note_owner}\tLeave at reception"}),
            (["--set-note", note_owner, "Call on arrival"], {f"{note_owner}\tCall on arrival"}),
            (["--remove-note", note_owner], set()),
        ]:
            subprocess.run([work / "native/program", socket, *args], cwd=work, check=True)
            state = invoice_rows()
            assert set(state["InvoiceDeliveryNotes"]) == other_notes | expected
            assert state["Invoices"] == after["Invoices"] and state["InvoiceItems"] == after["InvoiceItems"]
            assert query(customers_sql) == customers and query(links_sql) == links_before
        missing = subprocess.run([work / "native/program", socket, "--set-note", "2147483647", "Missing owner"],
                                 cwd=work, text=True, capture_output=True)
        assert missing.returncode and "Unknown invoice" in missing.stdout
        assert invoice_rows() == after
        print("Verified adding, updating and explicitly removing one delivery note and rejecting a missing owner.")

        # Reject only the final delivery-note write in the first combined save.
        query("ALTER TABLE InvoiceDeliveryNotes ADD CONSTRAINT reject_note_text CHECK (Text <> 'reject-test-note')")
        query(f"INSERT INTO InvoiceRecipients VALUES ({note_owner},1)")
        baseline = invoice_rows()
        baseline_links = set(query(links_sql))
        baseline_customers = query(customers_sql)
        command = [work / "native/program", socket, "--edit-invoice", owner, keep_id, update_id]
        rejected = subprocess.run([*command, "reject-test-note"], cwd=work, capture_output=True, text=True)
        assert rejected.returncode and "Save delivery notes" in rejected.stdout and "reject_note_text" in rejected.stdout, rejected
        assert invoice_rows() == baseline
        assert set(query(links_sql)) == baseline_links and query(customers_sql) == baseline_customers

        subprocess.run([*command, "Updated delivery"], cwd=work, check=True)
        committed = invoice_rows()
        def keyed(rows):
            return {parts[0]: parts for parts in (row.split("\t") for row in rows)}

        invoices = keyed(baseline["Invoices"])
        invoices[owner][1] = "INV-revised"
        assert keyed(committed["Invoices"]) == invoices
        assert set(query(links_sql)) == (baseline_links - {f"{owner}\t1"}) | {f"{owner}\t3"}
        assert query(customers_sql) == baseline_customers
        expected_items = keyed(baseline["InvoiceItems"])
        del expected_items[keep_id]
        expected_items[update_id][3] = "7.5000"
        actual_items = keyed(committed["InvoiceItems"])
        fresh_id, = actual_items.keys() - keyed(baseline["InvoiceItems"]).keys()
        expected_items[fresh_id] = [fresh_id, owner, "Combined edit line", "1.0000", "NULL"]
        assert actual_items == expected_items
        notes = keyed(baseline["InvoiceDeliveryNotes"])
        notes[owner][1] = "Updated delivery"
        assert keyed(committed["InvoiceDeliveryNotes"]) == notes
        print("Verified combined invoice edits commit together and fully roll back on the last SQL write.")

        # Use explicit owner IDs well outside the new sequence range.
        query("INSERT INTO Invoices (Id,Number,CustomerName) "
              "SELECT 200000+seq,'Shared number',CONCAT('Existing ',seq) FROM seq_1_to_50")
        for offset in (1000, 2000):
            query(f"INSERT INTO Customers (Id,Name) SELECT {offset}+seq,CONCAT('Recipient ',{offset}+seq) FROM seq_1_to_50")
        for j in range(1, 4):
            query(f"INSERT INTO InvoiceItems (InvoiceId,Description) SELECT 200000+seq,CONCAT('Seed ',seq,'/{j}') FROM seq_1_to_50 ORDER BY seq")
        for customer in (1, 3):
            query(f"INSERT INTO InvoiceRecipients SELECT 200000+seq,{customer} FROM seq_1_to_50")
        query("INSERT INTO InvoiceDeliveryNotes SELECT 200000+seq,CONCAT('Old note ',seq) FROM seq_1_to_50")
        before = invoice_rows()
        expected_parents = keyed(before["Invoices"])
        expected_lines = keyed(before["InvoiceItems"])
        expected_links = set(query(links_sql))
        expected_notes = keyed(before["InvoiceDeliveryNotes"])
        customers = query(customers_sql)

        output = subprocess.check_output([work / "native/program", socket, "--mixed-save"], cwd=work, text=True)
        measurements = [line.split() for line in output.splitlines()]
        created = [value for name, value in measurements if name == "created"]
        assert len(created) == len(set(created)) == 50 and not (set(created) & expected_parents.keys())
        counters = {name: int(value) for name, value in measurements if name != "created"}
        assert counters == dict(Com_insert=7, Com_update=2, Com_delete=2, Com_commit=1, Com_rollback=0), counters

        new_lines = []
        for slot, new_id in enumerate(created, 1):
            expected_parents[new_id] = [new_id, "Shared number", f"Mixed new {slot}", "NULL", "NULL", "NULL", "NULL"]
            new_lines.extend([[new_id, f"New line {slot}/{j}", "1.0000", "NULL"] for j in range(1, 4)])
            expected_links.update([f"{new_id}\t1", f"{new_id}\t{2000 + slot}"])
            expected_notes[new_id] = [new_id, f"New note {slot}"]

            old_id = str(200000 + slot)
            expected_parents[old_id][1] = f"Revised {slot}"
            first, _, last = sorted((key for key, row in expected_lines.items() if row[1] == old_id), key=int)
            del expected_lines[first]
            expected_lines[last][2] = f"Changed {slot}"
            new_lines.append([old_id, f"Added {slot}", "1.0000", "NULL"])
            expected_links.remove(f"{old_id}\t1")
            expected_links.add(f"{old_id}\t{1000 + slot}")
            expected_notes[old_id] = [old_id, f"Edited note {slot}"]

        persisted = invoice_rows()
        assert keyed(persisted["Invoices"]) == expected_parents
        lines = keyed(persisted["InvoiceItems"])
        old_keys = keyed(before["InvoiceItems"]).keys()
        assert {key: row for key, row in lines.items() if key in old_keys} == expected_lines
        assert sorted(row[1:] for key, row in lines.items() if key not in old_keys) == sorted(new_lines)
        assert set(query(links_sql)) == expected_links
        assert keyed(persisted["InvoiceDeliveryNotes"]) == expected_notes and query(customers_sql) == customers
        print("Verified 50 new + 50 updated invoices, all child owners and 11 batched writes in one commit.")

        # The grouped fixture rolls two saves back, then retries the same objects.
        result = subprocess.check_output([work / "native/program", socket, "--grouped-saves"], cwd=work, text=True)
        first, second = result.splitlines()
        assert first != second
        grouped = invoice_rows()
        assert set(keyed(grouped["Invoices"])) - expected_parents.keys() == {first, second}
        group_items = [row.split("\t") for row in set(grouped["InvoiceItems"]) - set(persisted["InvoiceItems"])]
        assert sorted((r[1], r[2]) for r in group_items) == sorted([(first, "Line 0/0"), (second, "Second group line")])
        assert set(persisted["Invoices"]) <= set(grouped["Invoices"])
        assert set(persisted["InvoiceItems"]) <= set(grouped["InvoiceItems"])
        print("Verified q_transaction rollback across saves and successful retry with IDs published at commit.")

        victim = "200001"
        command = [work / "native/program", socket, "--grouped-delete", victim]
        links = query(links_sql)
        assert victim in keyed(grouped["Invoices"]) and victim in keyed(grouped["InvoiceDeliveryNotes"])
        assert any(row.split("\t")[1] == victim for row in grouped["InvoiceItems"])
        assert any(row.split("\t")[0] == victim for row in links)
        subprocess.run([*command, "rollback"], cwd=work, check=True)
        assert invoice_rows() == grouped
        assert query(links_sql) == links and query(customers_sql) == customers

        subprocess.run([work / "native/program", socket, "--caught-delete-failure", victim], cwd=work, check=True)
        assert invoice_rows() == grouped
        assert query(links_sql) == links and query(customers_sql) == customers
        print("Verified caught parent DELETE denial rolls back the earlier save and restores deleted items.")

        saved_id = subprocess.check_output([*command, "commit"], cwd=work, text=True).strip()
        saved = invoice_rows()
        assert set(keyed(saved["Invoices"])) == (set(keyed(grouped["Invoices"])) - {victim}) | {saved_id}
        kept = [row for row in grouped["InvoiceItems"] if row.split("\t")[1] != victim]
        new = set(saved["InvoiceItems"]) - set(kept)
        inserted, = new
        assert inserted.split("\t")[1:3] == [saved_id, "Line 0/0"]
        assert set(saved["InvoiceItems"]) == set(kept) | new
        assert saved["InvoiceDeliveryNotes"] == [r for r in grouped["InvoiceDeliveryNotes"] if r.split("\t")[0] != victim]
        assert query(links_sql) == [r for r in links if r.split("\t")[0] != victim]
        assert query(customers_sql) == customers
        print("Verified grouped save/delete commit and full restoration after the last save failed.")

        before_nested = invoice_rows()
        ids = subprocess.check_output([work / "native/program", socket, "--nested-groups"], cwd=work, text=True)
        outer_id, inner_id = ids.splitlines()
        nested = invoice_rows()
        parents = set(nested["Invoices"]) - set(before_nested["Invoices"])
        assert sorted(row.split("\t")[:2] for row in parents) == sorted([[outer_id, "Nested outer"], [inner_id, "Nested inner"]])
        lines = set(nested["InvoiceItems"]) - set(before_nested["InvoiceItems"])
        assert sorted(row.split("\t")[1:3] for row in lines) == sorted([[outer_id, "Line 0/0"], [inner_id, "Nested line"]])
        assert all(set(before_nested[t]) <= set(nested[t]) for t in before_nested)
        print("Verified nested SQL and callback failures roll back both levels, and a successful retry commits both.")

        links_before = query(links_sql)
        customers_before = query(customers_sql)
        before = nested
        for mode, invoice_number, item_count in [
            ("--independent-groups", "Independent inner", 3),
            ("--independent-inner-failure", "Committed outer", 2),
        ]:
            committed_id = subprocess.check_output([work / "native/program", socket, mode],
                                                   cwd=work, text=True).strip()
            after = invoice_rows()
            parents = keyed(after["Invoices"])
            assert parents.pop(committed_id)[1] == invoice_number
            assert parents == keyed(before["Invoices"])
            old_lines = keyed(before["InvoiceItems"])
            all_lines = keyed(after["InvoiceItems"])
            new_lines = [all_lines.pop(key)[1:] for key in all_lines.keys() - old_lines.keys()]
            assert sorted(new_lines) == [[committed_id, f"Line 0/{j}", "1.2500", "NULL"] for j in range(item_count)]
            assert all_lines == old_lines and after["InvoiceDeliveryNotes"] == before["InvoiceDeliveryNotes"]
            assert query(links_sql) == links_before and query(customers_sql) == customers_before
            before = after
        print("Verified independent commits and rollbacks in both directions on two connections.")

        propagated = subprocess.run([work / "native/program", socket, "--propagate-inner-failure"],
                                    cwd=work, capture_output=True, text=True)
        assert propagated.returncode == 1 and "reject_description" in propagated.stdout, propagated
        assert invoice_rows() == before
        assert query(links_sql) == links_before and query(customers_sql) == customers_before
        print("Verified an uncaught inner item error rolls back both connections and all their rows.")

        retry = subprocess.check_output([work / "native/program", socket, "--retry-inner-failure"],
                                        cwd=work, text=True)
        outer_id, inner_id = retry.splitlines()
        assert outer_id != inner_id
        after = invoice_rows()
        parents = keyed(after["Invoices"])
        assert parents.pop(outer_id)[1] == "Committed outer"
        assert parents.pop(inner_id)[1] == "Rejected inner"
        assert parents == keyed(before["Invoices"])
        old_lines = keyed(before["InvoiceItems"])
        lines = keyed(after["InvoiceItems"])
        added = [lines.pop(key)[1:] for key in lines.keys() - old_lines.keys()]
        expected = [[outer_id, f"Outer line {j}", "1.2500", "NULL"] for j in range(2)]
        expected.extend([inner_id, f"Line 0/{j}", "1.2500", "NULL"] for j in range(500))
        expected.append([inner_id, "Corrected inner line 500", "1.2500", "NULL"])
        assert sorted(added) == sorted(expected)
        assert lines == old_lines and after["InvoiceDeliveryNotes"] == before["InvoiceDeliveryNotes"]
        assert query(links_sql) == links_before and query(customers_sql) == customers_before
        print("Verified same-object retry on the same connections commits two invoices and all 503 item owners.")

        for mode in ("--missing-quantity", "--missing-authored-quantity"):
            missing = subprocess.run([work / "native/program", socket, mode],
                                     cwd=work, capture_output=True, text=True)
            assert missing.returncode == 1 and missing.stdout.strip() == "Missing App.Invoices.Items.Quantity", missing
            assert invoice_rows() == after
            assert query(links_sql) == links_before and query(customers_sql) == customers_before
        print("Verified missing App.Invoices.Items.Quantity rolls back the parent and first 500 items.")

        def authored_save():
            value = subprocess.check_output([work / "native/program", socket, "--authored-graph"],
                                            cwd=work, text=True).strip()
            assert value.isdecimal(), value
            return value

        # authored_save consumes the first parent and item IDs in its rollback check.
        query("ALTER SEQUENCE Invoice_Id_seq RESTART WITH 2147483647")
        query("ALTER TABLE InvoiceItems AUTO_INCREMENT=2147483647")
        authored = authored_save()
        assert authored == "2147483648"
        assert query(f"SELECT Id,InvoiceId FROM InvoiceItems WHERE InvoiceId={authored}") == [f"{authored}\t{authored}"]
        assert query("SELECT Id FROM Invoices WHERE CustomerName='Authored graph'") == [authored]
        assert query(f"SELECT Quantity,UnitPrice FROM InvoiceItems WHERE InvoiceId={authored}") == ["2.1250\t19.9876"]
        assert query(f"SELECT CustomerId FROM InvoiceRecipients WHERE InvoiceId={authored}") == ["1"]
        assert query(f"SELECT Text FROM InvoiceDeliveryNotes WHERE Id={authored}") == ["Authored note"]
        line, = query(f"SELECT Id FROM InvoiceItems WHERE InvoiceId={authored}")
        query(f"UPDATE Invoices SET IssueDate='2026-01-02', DueDate='2026-02-02', TaxRate=7.125 WHERE Id={authored}")
        query(f"INSERT INTO InvoiceItems (InvoiceId,Description,Quantity) VALUES ({authored},'Unseen',9)")
        foreign, = query(f"SELECT MIN(Id) FROM InvoiceItems WHERE InvoiceId<>{authored}")
        query("ALTER TABLE InvoiceDeliveryNotes ADD CONSTRAINT reject_merge_note CHECK (Text <> 'rejected merge note')")
        def selected(mode, item_id=line):
            return subprocess.run([work / "native/program", socket, "--selected", authored, item_id, mode],
                                  cwd=work, capture_output=True, text=True)

        original_number, = query(f"SELECT Number FROM Invoices WHERE Id={authored}")
        original = invoice_rows()
        selected("omitted").check_returncode()
        assert invoice_rows() == original
        for mode, key, message in [("required", line, "App.Invoices.Items.Quantity"),
                                   ("narrow", foreign, "incorrect owner")]:
            failed = selected(mode, key)
            assert failed.returncode and message in failed.stdout, failed
            assert invoice_rows() == original
        selected("narrow").check_returncode()
        assert query(f"SELECT Number FROM Invoices WHERE Id={authored}") == [original_number]
        assert query(f"SELECT Description,Quantity FROM InvoiceItems WHERE InvoiceId={authored} ORDER BY Id") == [
            "Authored item\t6.7500", "Unseen\t9.0000"]
        selected("wildcard").check_returncode()
        assert query(f"SELECT Number FROM Invoices WHERE Id={authored}") == ["Selected number"]
        assert query(f"SELECT Description,Quantity,UnitPrice FROM InvoiceItems WHERE Id={line}") == [
            "Selected description\t6.7500\t19.9876"]
        assert query(f"SELECT Text FROM InvoiceDeliveryNotes WHERE Id={authored}") == ["Authored note"]
        query(f"UPDATE InvoiceItems SET Description='Authored item', Quantity=2.125 WHERE Id={line}")
        print("Verified prepared narrow and wildcard saves, omission, ownership and occurrence validation.")
        # Keep this fixture isolated from the remaining authored-merge checks.
        mixed_id, = query("INSERT INTO Invoices (Number,CustomerName) VALUES ('Mixed','Selector') RETURNING Id")
        mixed_items = query(f"INSERT INTO InvoiceItems (InvoiceId,Description,Quantity) VALUES "
                            f"({mixed_id},'First',1),({mixed_id},'Second',2),({mixed_id},'Third',3) RETURNING Id")
        def selected_mixed(mode):
            return subprocess.run([work / "native/program", socket, "--selected-mixed", mixed_id, mixed_items[0], mode],
                                  cwd=work, capture_output=True, text=True)
        mixed_before = invoice_rows()
        for mode, field in [("missing", "Quantity"), ("excluded", "Description")]:
            failed = selected_mixed(mode)
            assert failed.returncode and f"Missing App.Invoices.Items.{field}" in failed.stdout, failed
            assert invoice_rows() == mixed_before
        success = selected_mixed("wildcard")
        success.check_returncode()
        edited, inserted = success.stdout.splitlines()
        assert edited == mixed_items[0]
        assert query(f"SELECT Id,Quantity FROM InvoiceItems WHERE InvoiceId={mixed_id} ORDER BY Id") == [
            f"{edited}\t5.0000", f"{mixed_items[1]}\t2.0000", f"{mixed_items[2]}\t3.0000", f"{inserted}\t1.0000"]
        assert query(f"SELECT Description,UnitPrice FROM InvoiceItems WHERE Id={inserted}") == ["Shipping 0\t19.0000"]
        query("ALTER TABLE InvoiceItems ALTER COLUMN UnitPrice SET DEFAULT 3.25")
        bulk = selected_mixed("bulk")
        bulk.check_returncode()
        kept, *published = bulk.stdout.splitlines()
        assert kept == edited and len(set(published)) == 501
        assert query(f"SELECT CONCAT(Id,':',Description) FROM InvoiceItems WHERE InvoiceId={mixed_id} "
                     f"AND UnitPrice=3.25 AND Quantity=1 ORDER BY Id") == [
                         f"{key}:Shipping {i}" for i, key in enumerate(published)]
        query("ALTER TABLE InvoiceItems ALTER COLUMN UnitPrice DROP DEFAULT")
        query(f"DELETE FROM InvoiceItems WHERE InvoiceId={mixed_id}")
        query(f"DELETE FROM Invoices WHERE Id={mixed_id}")
        print("Verified selected item update and inserts, sibling preservation, storage default, IDs and rollback.")
        for mode in ("commit", "retry"):
            root, = query("INSERT INTO Invoices (Number) VALUES ('Item intent') RETURNING Id")
            edit, sibling = query(f"INSERT INTO InvoiceItems (InvoiceId,Description,Quantity) VALUES "
                                  f"({root},'Original',1),({root},'Sibling',2) RETURNING Id")
            command = [work / "native/program", socket, "--item-intent", root, edit]
            before = invoice_rows()
            for invalid, message in [("identified-create", "Create-only requires a missing Id at App.Invoices.Items.Id"),
                                     ("missing-description", "Missing App.Invoices.Items.Description")]:
                failed = subprocess.run([*command, invalid], cwd=work, capture_output=True, text=True)
                assert failed.returncode and message in failed.stdout, failed
                assert invoice_rows() == before
            saved = subprocess.run([*command, mode], cwd=work, capture_output=True, text=True)
            assert saved.returncode == 0, saved
            created = saved.stdout.strip()
            assert query(f"SELECT Id,Description,Quantity,UnitPrice FROM InvoiceItems WHERE InvoiceId={root} ORDER BY Id") == [
                f"{edit}\tOriginal\t7.0000\tNULL", f"{sibling}\tSibling\t2.0000\tNULL", f"{created}\tCreated item\t4.0000\tNULL"]
            query(f"DELETE FROM InvoiceItems WHERE InvoiceId={root}")
            query(f"DELETE FROM Invoices WHERE Id={root}")
        print("Verified selected create-only and update-only items, rollback, null Id and same-object retry.")
        for mode, count in [("commit", 2), ("retry", 500), ("intent-commit", 2), ("intent-retry", 2)]:
            root, = query("INSERT INTO Invoices (Number,CustomerName) VALUES ('Root original','Existing') RETURNING Id")
            edit, sibling = query(f"INSERT INTO InvoiceItems (InvoiceId,Description,Quantity) VALUES "
                                  f"({root},'Edit',2),({root},'Sibling',3) RETURNING Id")
            args = [work / "native/program", socket, "--selected-roots", root, edit]
            before = invoice_rows()
            invalid = subprocess.run([*args, "excluded"], cwd=work, capture_output=True, text=True)
            assert invalid.returncode and "Missing App.Invoices.CustomerName" in invalid.stdout, invalid
            assert invoice_rows() == before
            if mode == "intent-commit":
                conflict = subprocess.run([*args, "intent-conflict"], cwd=work, capture_output=True, text=True)
                assert conflict.returncode and "Create-only requires a missing Id at App.Invoices.Id" in conflict.stdout, conflict
                assert invoice_rows() == before
            new, extra, *children = subprocess.check_output([*args, mode], cwd=work, text=True).splitlines()
            assert new != root and len(set(children + [extra])) == count + 1 and len(children) == count
            assert query("SELECT Id,CustomerName,TaxRate,CustomerId FROM Invoices WHERE Number='Root created'") == [
                f"{new}\tSelected root\tNULL\tNULL"]
            assert query(f"SELECT Number,CustomerName FROM Invoices WHERE Id={root}") == ["Root edited\tExisting"]
            assert query(f"SELECT Id,Description,Quantity FROM InvoiceItems WHERE InvoiceId={root} ORDER BY Id") == [
                f"{edit}\tEdit\t7.0000", f"{sibling}\tSibling\t3.0000", f"{extra}\tExisting addition\t4.0000"]
            assert query(f"SELECT Id,Description,Quantity FROM InvoiceItems WHERE InvoiceId={new} ORDER BY Id") == [
                f"{key}\tRoot item {i}\t1.0000" for i, key in enumerate(children)]
            assert query(f"SELECT COUNT(*) FROM InvoiceDeliveryNotes WHERE Id={new}") == ["0"]
            assert query(f"SELECT COUNT(*) FROM InvoiceRecipients WHERE InvoiceId={new}") == ["0"]
            query(f"DELETE FROM InvoiceItems WHERE InvoiceId IN ({root},{new})")
            query(f"DELETE FROM Invoices WHERE Id IN ({root},{new})")
        print("Verified mixed merge and explicit root intents, all item owners, omitted siblings, rollback and same-object retry.")
        first, other = query("INSERT INTO Invoices (Number,CustomerName) VALUES "
                             "('Keep number','First'),('Other number','Other') RETURNING Id")
        query(f"INSERT INTO InvoiceDeliveryNotes VALUES ({first},'Original'),({other},'Other note')")
        for mode, expected in [("omit", "Original"), ("omit-text", "Original"), ("edit", "Selected note"),
                               ("wrong-owner", "Selected note"), ("remove", None), ("create", "Selected note")]:
            result = subprocess.run([work / "native/program", socket, "--selected-note", first, other, mode],
                                    cwd=work, capture_output=True, text=True)
            if mode == "wrong-owner":
                assert result.returncode and "Incorrect owner at App.Invoices.DeliveryNote" in result.stdout, result
            else:
                result.check_returncode()
            assert query(f"SELECT Text FROM InvoiceDeliveryNotes WHERE Id={first}") == ([expected] if expected else [])
            assert query(f"SELECT Text FROM InvoiceDeliveryNotes WHERE Id={other}") == ["Other note"]
            assert query(f"SELECT Number FROM Invoices WHERE Id IN ({first},{other}) ORDER BY Id") == [
                "Keep number", "Other number"]
        query(f"DELETE FROM InvoiceDeliveryNotes WHERE Id IN ({first},{other})")
        query(f"DELETE FROM Invoices WHERE Id IN ({first},{other})")
        print("Verified selected one-to-one note edits, omission, removal, creation and owner isolation.")
        before_merge = invoice_rows()
        for parent, child, mode, message in (
                ("2147483647", line, "normal", "Unknown invoice"),
                (authored, "2147483647", "normal", "Missing item"),
                (authored, foreign, "normal", "incorrect owner"),
                (authored, line, "required", "Missing App.Invoices.Items.Quantity"),
                (authored, line, "late", "Unknown Customer"),
                (authored, line, "last-write", "reject_merge_note")):
            failed = subprocess.run([work / "native/program", socket, "--merge", parent, child, mode],
                                    cwd=work, capture_output=True, text=True)
            assert failed.returncode and message in failed.stdout, failed
            assert invoice_rows() == before_merge
        added = subprocess.check_output([work / "native/program", socket, "--merge", authored, line, "normal"],
                                        cwd=work, text=True).strip()
        assert query(f"SELECT Number,CustomerName,IssueDate,DueDate,TaxRate FROM Invoices WHERE Id={authored}") == [
            "Merged\tAuthored graph\tNULL\t2026-02-02\t7.1250"]
        assert query(f"SELECT Description,Quantity,UnitPrice FROM InvoiceItems WHERE InvoiceId={authored} ORDER BY Id") == [
            "Authored item\t4.5000\t19.9876", "Unseen\t9.0000\tNULL", "Merge addition\t3.0000\tNULL"]
        assert query(f"SELECT Id FROM InvoiceItems WHERE InvoiceId={authored} AND Description='Merge addition'") == [added]
        assert query(f"SELECT CustomerId FROM InvoiceRecipients WHERE InvoiceId={authored}") == ["1"]
        assert query(f"SELECT Text FROM InvoiceDeliveryNotes WHERE Id={authored}") == ["Authored note"]
        print("Verified authored merge, omission, explicit NULL, owned identity, replay and atomic failures.")
        snapshot = invoice_rows()
        def replace_items(child, scenario):
            return subprocess.run([work / "native/program", socket, "--replace", authored, child, scenario],
                                  cwd=work, capture_output=True, text=True)
        for child, scenario, error in [(foreign, "wrong-owner", "incorrect owner"),
                                       ("2147483647", "missing", "Missing item"),
                                       (line, "duplicate", "repeated Id"), (line, "late", "Unknown Customer")]:
            result = replace_items(child, scenario)
            assert result.returncode and error in result.stdout, result
            assert invoice_rows() == snapshot
        replace_items(line, "omitted").check_returncode()
        assert invoice_rows() == snapshot
        replace_items(line, "replace").check_returncode()
        assert query(f"SELECT Id,Quantity,UnitPrice FROM InvoiceItems WHERE InvoiceId={authored} AND Id={line}") == [
            f"{line}\t7.5000\t19.9876"]
        assert query(f"SELECT Description FROM InvoiceItems WHERE InvoiceId={authored} ORDER BY Id") == [
            "Authored item", "Replacement addition"]
        replace_items(line, "empty").check_returncode()
        assert not query(f"SELECT Id FROM InvoiceItems WHERE InvoiceId={authored}")
        print("Verified replacement retains matched IDs, inserts once on replay, clears only supplied Items and rolls back.")
        query(f"INSERT INTO InvoiceItems (InvoiceId,Description,Quantity) VALUES "
              f"({authored},'First',1),({authored},'Second',2),({authored},'Third',3)")
        filtered_rows = f"SELECT Id,Quantity FROM InvoiceItems WHERE InvoiceId={authored} ORDER BY Id"
        original = query(filtered_rows)
        assert len(original) == 3
        first_id = original[0].split("\t")[0]

        def filtered_save(scenario):
            return subprocess.run([work / "native/program", socket, "--filtered", authored, first_id, scenario],
                                  cwd=work, capture_output=True, text=True)

        filtered_save("merge").check_returncode()
        merged = [f"{first_id}\t8.5000", *original[1:]]
        assert query(filtered_rows) == merged
        rejected = filtered_save("replace")
        assert rejected.returncode and "Cannot replace filtered App.Invoices.Items" in rejected.stdout, rejected
        assert query(filtered_rows) == merged
        filtered_save("clear").check_returncode()
        assert not query(filtered_rows)
        print("Verified filtered Items merge, rejected replacement and explicit clear on a filtered invoice.")
        subprocess.run([work / "native/program", socket, "--delete-authored", authored], cwd=work, check=True)
        assert invoice_rows() == after and query(links_sql) == links_before and query(customers_sql) == customers_before
        print("Verified generated graph identity, duplicate rejection, retry, all relations and selective deletion.")

        subprocess.run([work / "native/program", socket, "--identity-retry"], cwd=work, check=True)
        for group in range(2):
            parent, = query(f"SELECT Id FROM Invoices WHERE Number='Identity batch {group}'")
            lines = query(f"SELECT Id,Description FROM InvoiceItems WHERE InvoiceId={parent} ORDER BY Id")
            assert len(lines) == 251
            for index, row in enumerate(lines):
                key, value = row.split("\t")
                assert value == f"{index}/{key}"
            subprocess.run([work / "native/program", socket, "--delete-authored", parent], cwd=work, check=True)
        assert invoice_rows() == after
        print("Verified 502 authored item identities across batches, rollback, same-object retry and replay.")

        def shared_save(scenario):
            result = subprocess.run([work / "native/program", socket, "--shared-customer", scenario],
                                    text=True, capture_output=True)
            assert result.returncode == 0, (result.stdout, result.stderr)
            return result.stdout.strip()

        def verify_shared(scenario, customers, invoices, reference):
            customer_rows = f"SELECT Id,Email FROM {customers} WHERE Name='Shared customer fixture'"
            invoice_rows_sql = f"SELECT Number,Id,{reference} FROM {invoices} WHERE Number LIKE 'Shared %'"
            prior_customers = set(query(customer_rows))
            prior_invoices = set(query(invoice_rows_sql))
            customer, first, second = map(int, shared_save(scenario).split())
            assert first != second and min(customer, first, second) > 0
            assert set(query(customer_rows)) - prior_customers == {f"{customer}\tshared@example.test"}
            actual_invoices = set(query(invoice_rows_sql))
            assert actual_invoices - prior_invoices == {
                f"Shared first\t{first}\t{customer}", f"Shared second\t{second}\t{customer}"}, actual_invoices

            others_sql = f"SELECT * FROM {customers} WHERE Id <> {customer} ORDER BY Id"
            other_customers = query(others_sql)
            for mode in ("root", "nested", "both", "conflict", "late"):
                result = subprocess.run([work / "native/program", socket, "--merge-customer", str(first),
                                         str(customer), mode], text=True, capture_output=True)
                if mode == "conflict":
                    assert result.returncode and "Conflicting values at App.Invoices.Customer.Email" in result.stdout, result
                elif mode == "late":
                    assert result.returncode and "reject_shared_note" in result.stdout, result
                else:
                    assert result.returncode == 0, result
                expected = "both" if mode in ("conflict", "late") else mode
                assert query(f"SELECT Email FROM {customers} WHERE Id={customer}") == [expected]
                assert set(query(invoice_rows_sql)) == actual_invoices
                assert query(others_sql) == other_customers
            print(f"Verified one shared Email update on {customers}, conflict rejection and late rollback.")

            subprocess.run([work / "native/program", socket, "--selected-customer-email",
                            str(first), str(second), str(customer)], check=True)
            assert query(f"SELECT Name,Email FROM {customers} WHERE Id={customer}") == [
                "Shared customer fixture\tselected@example.test"]
            assert set(query(invoice_rows_sql)) == actual_invoices
            assert query(others_sql) == other_customers
            print(f"Verified one selected Email update on {customers}, preserving Name and both {reference} values.")

            # Exercise the same authored edit against both physical mappings.
            other, = query(f"SELECT MIN(Id) FROM {customers} WHERE Id <> {customer}")
            saved_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            pair = f"SELECT Id,Number,{reference} FROM {invoices} WHERE Id IN ({first},{second})"

            def edit(mode, target, number, expected_target, error=None):
                result = subprocess.run([work / "native/program", socket, "--edit-customer", str(first),
                                         str(target), mode], text=True, capture_output=True)
                if error:
                    assert result.returncode and error in result.stdout, result
                else:
                    assert result.returncode == 0, result
                assert set(query(pair)) == {f"{first}\t{number}\t{expected_target}",
                                            f"{second}\tShared second\t{customer}"}
                assert query(f"SELECT * FROM {customers} ORDER BY Id") == saved_customers

            junction = "InvoiceRecipients" if invoices == "Invoices" else "BillLinks"
            links = f"SELECT * FROM {junction} ORDER BY InvoiceId,CustomerId"
            before_links = query(links)

            def selected(mode, target, expected_target, error=None):
                result = subprocess.run([work / "native/program", socket, "--selected-customer", str(first),
                                         str(second), str(target), mode], text=True, capture_output=True)
                if error:
                    assert result.returncode and error in result.stdout, result
                else:
                    assert result.returncode == 0, result
                assert set(query(pair)) == {f"{first}\tShared first\t{expected_target}",
                                            f"{second}\tShared second\t{customer}"}
                assert query(f"SELECT * FROM {customers} ORDER BY Id") == saved_customers
                assert query(links) == before_links

            if invoices == "Invoices":
                query("INSERT INTO Invoices (Number,CustomerName) "
                      "SELECT 'original','identity guard batch' FROM seq_1_to_499")
                selected("tamper", other, customer, "Cannot change persisted Id at App.Invoices.Customer.Id")
                assert query("SELECT COUNT(*) FROM Invoices WHERE CustomerName='identity guard batch' "
                             "AND Number='original'") == ["499"]
                query("DELETE FROM Invoices WHERE CustomerName='identity guard batch'")
            command = [work / "native/program", socket, "--customer-target", str(first), other]
            query(f"INSERT INTO {invoices} (Number,CustomerName) "
                  "SELECT 'original','scalar reference batch' FROM seq_1_to_500")
            fixture = f"FROM {invoices} WHERE CustomerName='scalar reference batch'"
            prior_ids = query(f"SELECT Id {fixture} ORDER BY Id")
            assert len(prior_ids) == 500
            for mode in ("mismatch", "implicit"):
                result = subprocess.run([*command, mode, ",".join(prior_ids) if mode == "mismatch" else ""],
                                        text=True, capture_output=True)
                assert result.returncode and "Stored reference mismatch at App.Invoices.Customer" in result.stdout, result
                assert query(f"SELECT COUNT(*) {fixture} AND Number='original'") == ["500"]
                assert set(query(pair)) == {f"{first}\tShared first\t{customer}", f"{second}\tShared second\t{customer}"}
                assert query(f"SELECT * FROM {customers} ORDER BY Id") == saved_customers
            null_target = [work / "native/program", socket, "--customer-target", prior_ids[0], other]
            failed = subprocess.run([*null_target, "mismatch", ""], text=True, capture_output=True)
            assert failed.returncode and "Stored reference mismatch at App.Invoices.Customer" in failed.stdout, failed
            assert query(f"SELECT COUNT(*) {fixture} AND Number='original' AND {reference} IS NULL") == ["500"]
            query(f"DELETE {fixture}")

            unaffected = f"SELECT * FROM {customers} WHERE Id<>{other} ORDER BY Id"
            before_others = query(unaffected)
            other_fields = f"SELECT Id,Name,TaxId FROM {customers} WHERE Id={other}"
            before_fields = query(other_fields)
            subprocess.run([*command, "assign", ""], check=True)
            assert query(f"SELECT Email FROM {customers} WHERE Id={other}") == ["reassigned@example.test"]
            assert query(other_fields) == before_fields and query(unaffected) == before_others
            assert set(query(pair)) == {f"{first}\tShared first\t{other}", f"{second}\tShared second\t{customer}"}
            assert query(links) == before_links
            saved_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            print(f"Verified stored {reference}, rollback across invoice batches and explicit reassignment with Email.")
            selected("assign", other, other)
            selected("omit", customer, other)
            selected("unsaved", customer, other, "Expected an existing Id at App.Invoices.Customer.Id")
            selected("missing", 2147483647, other, "Unknown Id at App.Invoices.Customer.Id")
            selected("clear", customer, "NULL")
            selected("assign", customer, customer)
            edit("omit", other, "omit", customer)
            edit("missing", 2147483647, "omit", customer, "Unknown Id at App.Invoices.Customer")
            edit("late", other, "omit", customer, "reject_shared_note")
            edit("assign", other, "assign", other)
            edit("clear", other, "clear", "NULL")
            print(f"Verified customer reassignment, clearing, omission and rollback through {invoices}.{reference}.")

            junction, lines, owner_column = (("InvoiceRecipients", "InvoiceItems", "InvoiceId")
                                             if invoices == "Invoices" else ("BillLinks", "`Bill``Lines`", "ParentBillId"))
            added, = query(f"INSERT INTO {customers} (Name) VALUES ('Recipient C'); SELECT LAST_INSERT_ID()")
            query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES "
                  f"({first},{customer}),({first},{other}),({second},{customer}),({second},{other})")
            recipient_email = [work / "native/program", socket, "--recipient-email", str(first),
                               str(second), str(customer)]
            before_pair = query(pair)
            before_links = query(links)
            subprocess.run([*recipient_email, "shared"], check=True)
            assert query(f"SELECT Name,Email FROM {customers} WHERE Id={customer}") == [
                "Shared customer fixture\trecipient@example.test"]
            assert query(pair) == before_pair and query(links) == before_links

            query(f"DELETE FROM {junction} WHERE InvoiceId={second} AND CustomerId={customer}")
            incomplete_links = query(links)
            before_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            failed = subprocess.run([*recipient_email, "missing"], capture_output=True, text=True)
            assert failed.returncode and "Missing membership at App.Invoices.Recipients" in failed.stdout, failed
            assert query(pair) == before_pair and query(links) == incomplete_links
            assert query(f"SELECT * FROM {customers} ORDER BY Id") == before_customers
            query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES ({second},{customer})")
            print(f"Verified one shared recipient update, zero link writes and missing-pair rollback on {junction}.")
            for mode in ("commit", "retry"):
                a, b, c, foreign = query(f"INSERT INTO {lines} ({owner_column},Description,Quantity) VALUES "
                                         f"({first},'A',1),({first},'B',2),({first},'C',3),({second},'Foreign',4) RETURNING Id")
                rows = f"SELECT * FROM {lines} ORDER BY Id"
                before_items, before_pair = query(rows), query(pair)
                command = [work / "native/program", socket, "--item-delete", str(first)]
                failed = subprocess.run([*command, foreign, b, "wrong-owner"], capture_output=True, text=True)
                assert failed.returncode and "Missing item or incorrect owner at App.Invoices.Items" in failed.stdout, failed
                assert query(rows) == before_items and query(pair) == before_pair
                saved = subprocess.run([*command, a, b, mode], capture_output=True, text=True)
                assert saved.returncode == 0, saved
                assert query(f"SELECT Id,{owner_column},Description,Quantity FROM {lines} "
                             f"WHERE Id IN ({a},{b},{c},{foreign}) ORDER BY Id") == [
                                 f"{b}\t{first}\tB\t9.0000", f"{c}\t{first}\tC\t3.0000", f"{foreign}\t{second}\tForeign\t4.0000"]
                query(f"DELETE FROM {lines} WHERE Id IN ({b},{c},{foreign})")
            print(f"Verified selected owned-item delete and update, wrong-owner rollback and same-graph retry on {lines}.")
            query(f"INSERT INTO {lines} ({owner_column},Description,Quantity) VALUES "
                  f"({first},'scope one',1),({first},'scope two',2)")
            item_sql = f"SELECT Id FROM {lines} WHERE {owner_column}={first} ORDER BY Id"
            items = query(item_sql)
            assert len(items) == 2
            others_sql = f"SELECT InvoiceId,CustomerId FROM {junction} WHERE InvoiceId<>{first} ORDER BY 1,2"
            others = query(others_sql)
            saved_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            original = {str(customer), other}
            desired = {other, added}

            for mode in ("commit", "filtered-retry" if invoices == "Invoices" else "retry"):
                result = subprocess.run([work / "native/program", socket, "--recipient-unlink", str(first),
                                         str(customer), added, mode], capture_output=True, text=True)
                assert result.returncode == 0, result
                assert set(query(f"SELECT CustomerId FROM {junction} WHERE InvoiceId={first}")) == desired
                assert query(others_sql) == others and f"{second}\t{customer}" in others
                assert query(f"SELECT * FROM {customers} ORDER BY Id") == saved_customers
                query(f"DELETE FROM {junction} WHERE InvoiceId={first} AND CustomerId={added}")
                query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES ({first},{customer})")
            print(f"Verified selected unlink/add, omitted sibling, shared recipient, rollback and same-graph retry on {junction}.")

            def membership(mode, expected, target=added, error=None, *, selected=False):
                command = "--selected-recipients" if selected else "--recipient-membership"
                result = subprocess.run([work / "native/program", socket, command, str(first),
                                         other, target, items[0], mode], text=True, capture_output=True)
                if error:
                    assert result.returncode and error in result.stdout, result
                else:
                    assert result.returncode == 0, result
                assert set(query(f"SELECT CustomerId FROM {junction} WHERE InvoiceId={first}")) == expected
                assert query(others_sql) == others
                assert query(f"SELECT * FROM {customers} ORDER BY Id") == saved_customers
                return result.stdout.strip()

            before_pair = query(pair)
            membership("merge", original | desired, selected=True)
            membership("swap", desired, selected=True)
            assert membership("replay", desired, selected=True) == "0"
            membership("omit", desired, selected=True)
            if invoices == "Invoices":
                membership("filtered-merge", desired, selected=True)
                membership("filtered", desired, error="Cannot replace filtered App.Invoices.Recipients", selected=True)
                membership("filtered-swap", original, str(customer), selected=True)
                membership("filtered-clear", set(), selected=True)
            membership("swap", original, str(customer), selected=True)
            assert query(pair) == before_pair and query(item_sql) == items
            if invoices == "Invoices":
                before_links = query(links)
                query("INSERT INTO Invoices (Number,CustomerName) "
                      "SELECT 'original','identity guard batch' FROM seq_1_to_499")
                result = subprocess.run([work / "native/program", socket, "--selected-customer", str(first),
                                         str(second), added, "tamper-recipient"], capture_output=True, text=True)
                assert result.returncode and "Cannot change persisted Id at App.Invoices.Recipients.Id" in result.stdout
                assert query(pair) == before_pair and query(links) == before_links
                assert query(f"SELECT * FROM {customers} ORDER BY Id") == saved_customers
                assert query("SELECT COUNT(*) FROM Invoices WHERE CustomerName='identity guard batch' "
                             "AND Number='original'") == ["499"]
                query("DELETE FROM Invoices WHERE CustomerName='identity guard batch'")
            print(f"Verified selected recipient merge, replacement, replay and owner isolation on {junction}.")
            membership("omit", original)
            membership("missing", original, "2147483647", "Unknown Customer")
            membership("late", original, error="reject_shared_note")
            membership("bad-path", original, error="App.Invoices.Recipents")
            membership("all-late", original, error="reject_shared_note")
            assert query(item_sql) == items
            if invoices == "Invoices":
                membership("filtered", original, error="Cannot replace filtered App.Invoices.Recipients")
            membership("swap", desired)
            assert query(item_sql) == items
            assert membership("replay", desired) == "0"
            query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES ({first},{customer})")
            query(f"DELETE FROM {junction} WHERE InvoiceId={first} AND CustomerId={added}")
            membership("items", original | desired)
            assert query(item_sql) == items[:1]
            for mode in ("all", "both"):
                if mode == "both":
                    query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES ({first},{customer})")
                query(f"INSERT INTO {lines} ({owner_column},Description,Quantity) VALUES ({first},'extra',2)")
                membership(mode, desired)
                assert query(item_sql) == items[:1]
            membership("filtered-clear" if invoices == "Invoices" else "empty", set())
            assert query(item_sql) == items[:1]
            print(f"Verified independent membership modes, isolation, zero-write replay and rollback on {junction}.")

            query(f"UPDATE {invoices} SET {reference}={other} WHERE Id={first}")
            parent_rows = f"SELECT Id,{reference} FROM {invoices} ORDER BY Id"
            prior_parents = query(parent_rows)
            prior_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            notes = "InvoiceDeliveryNotes" if invoices == "Invoices" else "Dispatch"
            note_rows = f"SELECT Id,Text FROM {notes} ORDER BY Id"
            for mode in ("commit", "retry"):
                a, b = query(f"INSERT INTO {invoices} (Number) VALUES ('Note intent'),('Note intent') RETURNING Id")
                query(f"INSERT INTO {notes} (Id,Text) VALUES ({b},'Original')")
                command = [work / "native/program", socket, "--note-intents", a, b]
                before = query(note_rows)
                missing = subprocess.run([*command, "missing"], capture_output=True, text=True)
                assert missing.returncode and "Missing App.Invoices.DeliveryNote" in missing.stdout, missing
                assert query(note_rows) == before
                saved = subprocess.run([*command, mode], capture_output=True, text=True)
                assert saved.returncode == 0, saved
                assert set(query(note_rows)) == (set(before) - {f"{b}\tOriginal"}) | {f"{a}\tCreated", f"{b}\tUpdated"}
                query(f"DELETE FROM {notes} WHERE Id IN ({a},{b})")
                query(f"DELETE FROM {invoices} WHERE Id IN ({a},{b})")
            print(f"Verified create-only and update-only notes, same-text update, conflict rollback and retry on {notes}.")
            prior_notes = query(note_rows)
            for mode in ("fail", "retry"):
                output = subprocess.check_output([work / "native/program", socket, "--shared-reassignment",
                                                  str(first), str(second), mode], text=True).splitlines()
                generated = int(output[0])
                counts = dict(line.split() for line in output[1:])
                # Each attempt inserts the customer, updates both invoices, then attempts the note INSERT.
                attempts = 1 if mode == "fail" else 2
                assert counts == {"Com_insert": str(2 * attempts), "Com_update": str(attempts),
                                  "Com_commit": str(attempts - 1), "Com_rollback": "1"}, counts
                if mode == "fail":
                    assert generated == 0
                    assert query(parent_rows) == prior_parents and query(note_rows) == prior_notes
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == prior_customers
                else:
                    assert generated > 0
                    assert query(f"SELECT Id FROM {customers} WHERE Name='Shared reassignment {first}'") == [str(generated)]
                    assert query(f"SELECT * FROM {customers} WHERE Id<>{generated} ORDER BY Id") == prior_customers
                    assert query(parent_rows) == [
                        f"{owner}\t{generated}" if int(owner) in (first, second) else f"{owner}\t{target}"
                        for owner, target in (line.split("\t") for line in prior_parents)]
                    assert query(f"SELECT Text FROM {notes} WHERE Id={second}") == ["Retried shared reassignment"]
            print(f"Verified one shared customer insert, one batched {reference} update and same-object retry.")

            # Give both invoices an existing link so omission during merge is observable.
            query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES ({first},{other})")
            prior_links = set(query(links))
            prior_parents = query(parent_rows)
            prior_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            prior_notes = query(note_rows)
            for mode in ("fail", "retry"):
                output = subprocess.check_output([work / "native/program", socket, "--shared-recipient",
                                                  str(first), str(second), mode], text=True).splitlines()
                generated = int(output[0])
                counts = dict(line.split() for line in output[1:])
                attempts = 1 if mode == "fail" else 2
                # One customer INSERT, one junction INSERT for both owners, one final note INSERT per attempt.
                assert counts == {"Com_insert": str(3 * attempts), "Com_update": "0",
                                  "Com_commit": str(attempts - 1), "Com_rollback": "1"}, counts
                assert query(parent_rows) == prior_parents
                if mode == "fail":
                    assert generated == 0 and query(note_rows) == prior_notes
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == prior_customers
                    assert set(query(links)) == prior_links
                else:
                    assert generated > 0
                    assert query(f"SELECT Id FROM {customers} WHERE Name='Shared recipient {first}'") == [str(generated)]
                    assert query(f"SELECT * FROM {customers} WHERE Id<>{generated} ORDER BY Id") == prior_customers
                    assert set(query(links)) == prior_links | {f"{first}\t{generated}", f"{second}\t{generated}"}
                    assert query(f"SELECT Text FROM {notes} WHERE Id={second}") == ["Retried shared recipient"]
            print(f"Verified one shared customer insert, one two-row {junction} insert and same-object retry.")

            # Slot zero in this fixture requests a new authored invoice. The second owner is already stored.
            all_invoices = f"SELECT * FROM {invoices}"
            prior_invoices = query(f"{all_invoices} ORDER BY Id")
            prior_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            prior_links = set(query(links))
            prior_notes = query(note_rows)
            for mode in ("fail", "retry"):
                output = subprocess.check_output([work / "native/program", socket, "--shared-recipient",
                                                  "0", str(second), mode], text=True).splitlines()
                target, owner = map(int, output[:2])
                attempts = 1 if mode == "fail" else 2
                # One customer, one invoice, one two-row junction INSERT, then the existing owner's note.
                assert dict(line.split() for line in output[2:]) == {
                    "Com_insert": str(4 * attempts), "Com_update": "0",
                    "Com_commit": str(attempts - 1), "Com_rollback": "1"}
                if mode == "fail":
                    assert (target, owner) == (0, 0)
                    assert query(f"{all_invoices} ORDER BY Id") == prior_invoices
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == prior_customers
                    assert set(query(links)) == prior_links and query(note_rows) == prior_notes
                else:
                    assert target > 0 and owner > 0 and owner != second
                    assert query(f"SELECT Id FROM {invoices} WHERE Number='Mixed recipient {second}'") == [str(owner)]
                    assert query(f"SELECT Id FROM {customers} WHERE Name='Mixed recipient {second}'") == [str(target)]
                    assert query(f"{all_invoices} WHERE Id<>{owner} ORDER BY Id") == prior_invoices
                    assert query(f"SELECT * FROM {customers} WHERE Id<>{target} ORDER BY Id") == prior_customers
                    assert set(query(links)) == prior_links | {f"{owner}\t{target}", f"{second}\t{target}"}
                    assert query(f"SELECT Text FROM {notes} WHERE Id={second}") == ["Retried mixed recipient"]
            print(f"Verified one shared new recipient across new and existing owners on {junction}, rollback and retry.")

            owners = query(f"INSERT INTO {invoices} (Number,CustomerName) VALUES "
                           "('Replacement first','Replacement'),('Replacement second','Replacement') RETURNING Id")
            a, b = str(customer), other
            original_pairs = [(owner, target) for owner in owners for target in (a, b)]
            tuples = ",".join(f"({owner},{target})" for owner, target in original_pairs)
            query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES {tuples}")
            original_links = set(query(links))
            original_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            original_notes = query(note_rows)
            removed = {(owner, a) for owner in owners}
            query("SET GLOBAL log_output='TABLE'; SET GLOBAL general_log=ON")
            for mode in ("fail", "retry"):
                output = subprocess.check_output([work / "native/program", socket, "--replace-shared-recipient",
                                                  *owners, b, mode], text=True).splitlines()
                generated, thread = map(int, output[:2])
                attempts = 1 if mode == "fail" else 2
                assert dict(line.split() for line in output[2:]) == {
                    "Com_insert": str(3 * attempts), "Com_update": "0",
                    "Com_commit": str(attempts - 1), "Com_rollback": "1"}
                # Inspect executed tuples so deleting and reinserting B cannot pass a final-state check.
                writes = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={thread} "
                               "AND command_type IN ('Query','Execute') "
                               f"AND (argument LIKE 'DELETE FROM `{junction}` %' OR "
                               f"argument LIKE 'INSERT INTO `{junction}` %') ORDER BY event_time")
                assert len(writes) == 2 * attempts, writes
                for delete, insert in zip(writes[::2], writes[1::2]):
                    assert delete.startswith("DELETE") and insert.startswith("INSERT"), writes
                    pair_pattern = r"\(\s*'?(\d+)'?\s*,\s*'?(\d+)'?\s*\)"
                    assert sorted(re.findall(pair_pattern, delete)) == sorted(removed), delete
                    added = re.findall(pair_pattern, insert)
                    assert sorted(owner for owner, _ in added) == sorted(owners), insert
                    assert len({target for _, target in added}) == 1 and added[0][1] not in (a, b), insert
                if mode == "fail":
                    assert generated == 0 and query(note_rows) == original_notes
                    assert set(query(links)) == original_links
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == original_customers
                else:
                    assert generated > 0 and added[0][1] == str(generated)
                    assert query(f"SELECT Id FROM {customers} WHERE Name='Replacement recipient {owners[0]}'") == [str(generated)]
                    assert query(f"SELECT * FROM {customers} WHERE Id<>{generated} ORDER BY Id") == original_customers
                    assert set(query(links)) == (original_links - {f"{owner}\t{a}" for owner in owners}
                                                 | {f"{owner}\t{generated}" for owner in owners})
                    assert query(f"SELECT Text FROM {notes} WHERE Id={owners[1]}") == ["Retried shared recipient"]
            # Restore [A,B] and repeat with the compiled Id,Name selector.
            query(f"DELETE FROM {junction} WHERE InvoiceId IN ({','.join(owners)}) AND CustomerId={generated}")
            query(f"INSERT INTO {junction} (InvoiceId,CustomerId) VALUES " +
                  ",".join(f"({owner},{a})" for owner in owners))
            assert set(query(links)) == original_links
            before_selected = query(f"SELECT * FROM {customers} ORDER BY Id")
            for mode in ("fail", "retry"):
                output = subprocess.check_output([work / "native/program", socket, "--replace-recipient-name",
                                                  *owners, b, mode], text=True)
                selected_id, thread = map(int, output.split())
                statements = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={thread} "
                                   "AND command_type IN ('Query','Execute') ORDER BY event_time")
                assert sum(sql.upper() == "ROLLBACK" for sql in statements) == 1, statements
                writes = [sql for sql in statements if sql.startswith(("INSERT ", "DELETE ", "UPDATE "))]
                if mode == "fail":
                    assert selected_id == 0 and not writes
                    assert set(query(links)) == original_links
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == before_selected
                else:
                    assert selected_id > 0 and len(writes) == 3, writes
                    create, delete, insert = writes
                    assert create.startswith(f"INSERT INTO `{customers}` (`Name`)"), create
                    assert delete.startswith(f"DELETE FROM `{junction}`") and sorted(re.findall(pair_pattern, delete)) == sorted(removed)
                    new_pairs = {(owner, str(selected_id)) for owner in owners}
                    assert insert.startswith(f"INSERT INTO `{junction}`") and sorted(re.findall(pair_pattern, insert)) == sorted(new_pairs)
                    assert set(query(links)) == (original_links - {f"{owner}\t{a}" for owner in owners}
                                                 | {f"{owner}\t{selected_id}" for owner in owners})
                    assert query(f"SELECT Name,Email FROM {customers} WHERE Id={selected_id}") == [
                        f"Selected recipient {owners[0]}\tNULL"]
                    assert query(f"SELECT * FROM {customers} WHERE Id<>{selected_id} ORDER BY Id") == before_selected
            print(f"Verified selected Id,Name replacement on {junction}, required path, rollback and retry.")
            for owner, old in zip(owners, (a, b)):
                query(f"UPDATE {invoices} SET {reference}={old} WHERE Id={owner}")
            prior_parents = query(parent_rows)
            prior_links = query(links)
            prior_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            for mode in ("fail", "retry"):
                output = subprocess.check_output([work / "native/program", socket, "--assign-customer-name",
                                                  *owners, mode], text=True)
                target, thread = map(int, output.split())
                statements = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={thread} "
                                   "AND command_type IN ('Query','Execute') ORDER BY event_time")
                assert sum(sql.upper() == "ROLLBACK" for sql in statements) == 1, statements
                writes = [sql for sql in statements if sql.startswith(("INSERT ", "DELETE ", "UPDATE "))]
                assert query(links) == prior_links
                if mode == "fail":
                    assert target == 0 and not writes
                    assert query(parent_rows) == prior_parents
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == prior_customers
                else:
                    assert target > 0 and len(writes) == 2, writes
                    assert writes[0].startswith(f"INSERT INTO `{customers}` (`Name`)"), writes
                    assert writes[1].startswith(f"UPDATE `{invoices}` SET `{reference}` = CASE"), writes
                    assert query(parent_rows) == [f"{owner}\t{target}" if owner in owners else f"{owner}\t{old}"
                                                  for owner, old in (row.split("\t") for row in prior_parents)]
                    assert query(f"SELECT Name,Email FROM {customers} WHERE Id={target}") == [
                        f"Selected customer {owners[0]}\tNULL"]
                    assert query(f"SELECT * FROM {customers} WHERE Id<>{target} ORDER BY Id") == prior_customers
            print(f"Verified one selected customer insert, one batched {reference} update and missing-Name retry.")
            def customer_intent(mode, target):
                result = subprocess.run([work / "native/program", socket, "--customer-intent", *owners, str(target), mode],
                                        capture_output=True, text=True)
                assert result.returncode == 0, result
                key, thread = map(int, result.stdout.split())
                statements = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={thread} "
                                   "AND command_type IN ('Query','Execute') ORDER BY event_time")
                assert sum(sql.upper() == "ROLLBACK" for sql in statements) == int(mode != "create"), statements
                return key, [sql for sql in statements if sql.startswith(("INSERT ", "UPDATE ", "DELETE "))]

            before = query(f"SELECT * FROM {customers} ORDER BY Id")
            created, writes = customer_intent("create", 0)
            assert created > 0 and len(writes) == 2, writes
            assert writes[0].startswith(f"INSERT INTO `{customers}` (`Name`)"), writes
            assert writes[1].startswith(f"UPDATE `{invoices}` SET `{reference}` = CASE"), writes
            assert query(f"SELECT * FROM {customers} WHERE Id<>{created} ORDER BY Id") == before
            assert query(f"SELECT Name,Email FROM {customers} WHERE Id={created}") == ["Created shared customer\tNULL"]
            assigned = query(parent_rows)
            assert assigned == [f"{owner}\t{created}" if owner in owners else f"{owner}\t{old}"
                                for owner, old in (row.split("\t") for row in prior_parents)]
            before = query(f"SELECT * FROM {customers} ORDER BY Id")
            for mode in ("create-conflict", "missing", "retry"):
                key, writes = customer_intent(mode, created)
                assert key == (0 if mode == "missing" else created)
                assert query(parent_rows) == assigned and query(links) == prior_links
                if mode == "retry":
                    customer_writes = [sql for sql in writes if sql.startswith(f"UPDATE `{customers}`")]
                    assert len(customer_writes) == 1 and "`Name`" in customer_writes[0], writes
                    assert not any(sql.startswith(("INSERT ", "DELETE ")) for sql in writes), writes
                    assert query(f"SELECT Name,Email FROM {customers} WHERE Id={created}") == ["Updated shared customer\tNULL"]
                else:
                    assert query(f"SELECT * FROM {customers} ORDER BY Id") == before
            print(f"Verified shared Customer write intents, one insert, batched {reference} assignment and missing-Id retry.")
            root_a, root_b = query(f"INSERT INTO {customers} (Name,Email) VALUES ('Root A','original'),"
                                   "('Root B','original') RETURNING Id")
            original_parents = query(f"SELECT * FROM {invoices} ORDER BY Id")
            for mode in ("commit", "retry"):
                query(f"UPDATE {customers} SET Email='original' WHERE Id IN ({root_a},{root_b})")
                run = subprocess.run([work / "native/program", socket, "--root-emails", root_a, root_b, owners[0], mode],
                                     capture_output=True, text=True)
                assert run.returncode == 0, run
                statements = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={int(run.stdout)} "
                                   "AND command_type IN ('Query','Execute') ORDER BY event_time")
                assert sum(sql.upper() == "ROLLBACK" for sql in statements) == int(mode == "retry"), statements
                writes = [sql for sql in statements if sql.startswith(("INSERT ", "UPDATE ", "DELETE "))]
                assert len(writes) == (2 if mode == "retry" else 1), writes
                assert all(sql.startswith(f"UPDATE `{customers}` SET `Email` = CASE") for sql in writes), writes
                assert writes[-1].count("WHEN ") == 2, writes
                assert query(f"SELECT Name,Email FROM {customers} WHERE Id IN ({root_a},{root_b}) ORDER BY Id") == [
                    "Root A\tfirst@example.test", "Root B\tsecond@example.test"]
                assert query(f"SELECT * FROM {invoices} ORDER BY Id") == original_parents
            print(f"Verified App.Customers email mask, one batched UPDATE on {customers}, invoice exclusion and same-graph retry.")
            before_customers = query(f"SELECT * FROM {customers} ORDER BY Id")
            before_links = query(links)
            run = subprocess.run([work / "native/program", socket, "--customer-target",
                                  owners[0], root_a, "wildcard", ""], capture_output=True, text=True)
            assert run.returncode == 0, run
            assert query(f"SELECT Number,{reference} FROM {invoices} WHERE Id={owners[0]}") == [
                f"Wildcard number\t{root_a}"]
            assert query(f"SELECT * FROM {customers} ORDER BY Id") == before_customers
            assert query(links) == before_links
            writes = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={int(run.stdout)} "
                           "AND command_type IN ('Query','Execute') AND argument REGEXP '^(INSERT|UPDATE|DELETE) '")
            assert writes and all(sql.startswith(f"UPDATE `{invoices}`") for sql in writes), writes
            print(f"Verified both App wildcards skip collections and the invoice wildcard writes only scalars and {reference}.")
            query("SET GLOBAL general_log=OFF")
            print(f"Verified A-to-C replacement on {junction}, untouched B links, rollback and same-object retry.")

        query("ALTER TABLE InvoiceDeliveryNotes ADD CONSTRAINT reject_shared_note "
              "CHECK (Text <> 'reject-shared-customer-note')")
        before_shared = invoice_rows()
        customers_before_shared = query("SELECT * FROM Customers ORDER BY Id")
        shared_save("fail")
        assert invoice_rows() == before_shared
        assert query("SELECT * FROM Customers ORDER BY Id") == customers_before_shared
        verify_shared("retry", "Customers", "Invoices", "CustomerId")
        print("Verified late rollback and same-object retry with one new customer shared by two invoices.")

        # Runtime JSON is not consulted. The required flag only changes after regenerating the writer.
        variant = work / "variant"
        variant.mkdir()
        if len(sys.argv) > 4:
            source = variant / "src"
            shutil.copytree(sample / "src/model", source)
            root = source / "app.model"
            root.write_text(root.read_text().replace("Quantity: { required: true }", "Quantity: { required: false }"))
            # Rebuild from changed physical names, including a quoted table identifier.
            replacements = {"Invoices": "Bills", "InvoiceItems": "Bill`Lines", "Customers": "Accounts",
                            "InvoiceRecipients": "BillLinks", "InvoiceDeliveryNotes": "Dispatch",
                            "Invoice_Id_seq": "Bill_seq", "InvoiceId": "ParentBillId"}
            for file in source.glob("*.model"):
                if file == root:
                    continue
                text = file.read_text()
                for old, new in replacements.items():
                    text = text.replace(f'"{old}"', f'"{new}"')
                file.write_text(text.replace("    InvoiceId: {", "    ParentBillId: {"))
            # Shift Email's alphabetic slot to exercise the regenerated Customer mask.
            customer_model = source / "customer.model"
            customer_model.write_text(customer_model.read_text().replace(
                "    Name: {", '    Alias: { type: "string" },\n    Name: {'))
            invoice_model = source / "invoice.model"
            invoice_model.write_text(invoice_model.read_text().replace("    Number: {", '    Memo: { type: "string" },\n    Number: {'))
            invoice_model.write_text(invoice_model.read_text().replace('reference: "CustomerId"', 'reference: "BuyerKey"'))
            fixture = app / manifest["entry"]
            fixture.write_text(fixture.read_text().replace('$invoice->Number = "Reflected";',
                                                           '$invoice->Memo = "Added by reflection";\n    $invoice->Number = "Reflected";'))
            def ident(name):
                return "`" + name.replace("`", "``") + "`"
            query("RENAME TABLE " + ", ".join(f"{ident(old)} TO {ident(new)}" for old, new in replacements.items()
                                              if old != "InvoiceId"))
            query("ALTER TABLE Accounts ADD COLUMN Alias VARCHAR(255)")
            query("ALTER TABLE Bills MODIFY COLUMN Id INT UNSIGNED NOT NULL DEFAULT (NEXT VALUE FOR Bill_seq), ADD COLUMN Memo VARCHAR(255), "
                  "CHANGE CustomerId BuyerKey INT UNSIGNED NULL")
            query("ALTER TABLE `Bill``Lines` CHANGE InvoiceId ParentBillId INT UNSIGNED NOT NULL")
            subprocess.run([sys.executable, sample / "refresh_writer.py", Path(sys.argv[4]).resolve(), compiler,
                            "--models", source, "--output", app / "samples/invoice/generated"], check=True)
            compile_writer()
            optional = subprocess.run([work / "native/program", socket, "--missing-quantity"],
                                      cwd=variant, text=True, capture_output=True)
            assert optional.returncode == 0, optional
            optional_id = optional.stdout.strip()
            assert optional_id.isdecimal()
            assert query(f"SELECT COUNT(*), COUNT(Quantity) FROM `Bill``Lines` WHERE ParentBillId={optional_id}") == ["501\t500"]
            authored = authored_save()
            assert query(f"SELECT Memo FROM Bills WHERE Id={authored}") == ["Added by reflection"]
            assert query(f"SELECT Quantity FROM `Bill``Lines` WHERE ParentBillId={authored}") == ["2.1250"]
            line, = query(f"SELECT Id FROM `Bill``Lines` WHERE ParentBillId={authored}")
            query(f"INSERT INTO `Bill``Lines` (ParentBillId,Description) VALUES ({authored},'remove')")
            remove, = query(f"SELECT MAX(Id) FROM `Bill``Lines` WHERE ParentBillId={authored}")
            subprocess.run([work / "native/program", socket, "--edit-invoice", authored, remove, line, "New note"],
                           cwd=work, check=True)
            assert query(f"SELECT Number FROM Bills WHERE Id={authored}") == ["INV-revised"]
            assert query(f"SELECT Quantity FROM `Bill``Lines` WHERE ParentBillId={authored} ORDER BY Id") == ["7.5000", "1.0000"]
            assert query(f"SELECT Text FROM Dispatch WHERE Id={authored}") == ["New note"]
            assert query(f"SELECT CustomerId FROM BillLinks WHERE InvoiceId={authored}") == ["3"]
            subprocess.run([work / "native/program", socket, "--delete-authored", authored], cwd=work, check=True)
            assert query(f"SELECT COUNT(*) FROM BillLinks WHERE InvoiceId={authored}") == ["0"]
            print("Verified regenerated path overrides, renamed storage, sequence, owner column and all write shapes.")
            verify_shared("reference-only", "Accounts", "Bills", "BuyerKey")
            print("Verified shared creation through the renamed singular reference and tables.")

        renamed = len(sys.argv) > 4
        sequence = "Bill_seq" if renamed else "Invoice_Id_seq"
        items = "`Bill``Lines`" if renamed else "InvoiceItems"
        owner = "ParentBillId" if renamed else "InvoiceId"
        query(f"ALTER SEQUENCE {sequence} RESTART WITH 4294967294")
        query(f"ALTER TABLE {items} AUTO_INCREMENT=4294967294")
        assert authored_save() == "4294967295"
        assert query(f"SELECT Id, {owner} FROM {items} WHERE Id=4294967295") == ["4294967295\t4294967295"]
        print("Verified the maximum uint32 invoice and item IDs and the stored item owner.")


        if len(sys.argv) > 4:
            shutil.copy(Path(__file__).with_name("db_save.phs"), app / manifest["entry"])
            fresh_models = work / "fresh-models"
            shutil.copytree(sample / "src/model", fresh_models)
            address_model = fresh_models / "address.model"
            address_model.write_text(address_model.read_text().replace("properties: { Street:", """
  properties: {
    Notes: { type: "DeliveryNote", "type.list": true, "struct.sub": true },
    Street:"""))
            selectors = work / "fresh-selectors"
            shutil.copytree(sample / "src/selectors", selectors)
            (selectors / "nested_notes.phs").write_text("return Invoice::{Address.{Notes.{Text}}};")
            fixture = app / manifest["entry"]
            prefix = Path(__file__).with_name("nested_owned.phs").read_text()
            fixture.write_text(fixture.read_text().replace("$args = cli_arguments();", prefix + "\n$args = cli_arguments();"))
            app_model = fresh_models / "app.model"
            app_model.write_text(app_model.read_text().replace("    Customers: {",
                '    ArchivedCustomers: { type: "Customer", "type.list": true },\n    Customers: {'))
            subprocess.run([sys.executable, sample / "refresh_writer.py", Path(sys.argv[4]).resolve(), compiler,
                            "--storage", "occurrence", "--models", fresh_models, "--selectors", selectors,
                            "--output", app / "samples/invoice/generated"], check=True)
            sys.path.insert(0, str(sample.parents[1] / "reader"))
            from generate import generate, publish_metadata
            ddl_inputs = work / "fresh-ddl-inputs"
            _, fresh_metadata = generate(Path(sys.argv[4]), compiler, work / "fresh-model-output",
                                         sorted(fresh_models.glob("*.model")), "php")
            publish_metadata(ddl_inputs, fresh_metadata)
            files.write_text(json.dumps([str(path) for path in ddl_inputs.glob("*.json")]))
            compile_writer()
            query("CREATE DATABASE occurrence_items_test")

            def fresh_sql(sql):
                return subprocess.check_output([*cli[:-1], "occurrence_items_test"], input=sql, text=True).splitlines()

            fresh_sql(schema_preview("--occurrence-ddl") + schema_preview("--entry-init"))
            fresh_sql("ALTER SEQUENCE InvoiceItem_Id_seq RESTART WITH 901")

            def items_command(*args):
                return subprocess.check_output([work / "native/program", socket, "--occurrence-items",
                                                *map(str, args)], text=True).splitlines()

            def items():
                return fresh_sql("SELECT CONCAT_WS(' ', InvoiceId,Id,CAST(Quantity AS SIGNED)) "
                                 "FROM Invoices_Items ORDER BY InvoiceId,Id")

            published = [tuple(map(int, row.split())) for row in items_command("create")]
            (left, keep), (left2, omitted), (right, other), (right2, last) = published
            assert left == left2 and right == right2 and left != right
            assert sorted([keep, omitted, other, last]) == list(range(901, 905))
            survivors = [f"{right} {other} 1", f"{right} {last} 1"]
            assert items() == [f"{left} {keep} 1", f"{left} {omitted} 1", *survivors]
            items_command("merge", left, keep)
            assert items() == [f"{left} {keep} 5", f"{left} {omitted} 1", *survivors]
            items_command("replace", left, keep)
            assert items() == [f"{left} {keep} 5", *survivors]
            items_command("delete", left)
            assert items() == survivors and fresh_sql("SELECT Id FROM Invoices") == [str(right)]
            print("Verified occurrence Items sequence, published IDs, merge, matched replacement and owner-scoped delete.")

            customer, = fresh_sql("INSERT INTO Customers (Name) VALUES ('existing') RETURNING Id")
            fresh_sql("ALTER SEQUENCE Customer_Id_seq RESTART WITH 701; "
                      "ALTER SEQUENCE Invoice_Id_seq RESTART WITH 801; "
                      "ALTER TABLE Invoices_Address ADD CONSTRAINT reject_new_address CHECK (Street <> 'rejected street')")
            output = subprocess.check_output([work / "native/program", socket, "--new-parent-addresses",
                                              customer, str(right)], text=True)
            new_customer, new_invoice, a, b = map(int, output.split())
            assert new_customer >= 701 and new_invoice >= 801 and a != b and min(a, b) > 0
            assert fresh_sql("SELECT Id,Name FROM Customers ORDER BY Id") == [
                f"{customer}\texisting", f"{new_customer}\tnew address owner"]
            assert fresh_sql("SELECT Id,CustomerId FROM Invoices ORDER BY Id") == [
                f"{right}\tNULL", f"{new_invoice}\t{new_customer}"]
            assert fresh_sql("SELECT Id,CustomerId,Street FROM Customers_Address") == [f"{a}\t{new_customer}\tcustomer street"]
            assert fresh_sql("SELECT Id,InvoiceId,Street FROM Invoices_Address") == [f"{b}\t{new_invoice}\tinvoice street"]
            assert items() == survivors
            print("Verified both new parents and owned addresses, late rollback, private IDs and same-object retry.")

            kept_customer, = fresh_sql(f"INSERT INTO Customers_Address (CustomerId,Street) VALUES ({customer},'kept customer') RETURNING Id")
            kept_invoice, = fresh_sql(f"INSERT INTO Invoices_Address (InvoiceId,Street) VALUES ({right},'kept invoice') RETURNING Id")
            for table, cleared, kept in (("Customers_Address_Notes", a, kept_customer),
                                         ("Invoices_Address_Notes", b, kept_invoice)):
                fresh_sql(f"INSERT INTO {table} (AddressId,Text) VALUES ({cleared},'clear'),({kept},'keep')")
            query("SET GLOBAL log_output='TABLE'; SET GLOBAL general_log=ON")
            thread = int(subprocess.check_output([work / "native/program", socket, "--clear-addresses",
                                                  *map(str, (new_customer, new_invoice, right, a, b, kept_invoice))]))
            statements = query(f"SELECT argument FROM mysql.general_log WHERE thread_id={thread} "
                               "AND command_type IN ('Query','Execute') ORDER BY event_time")
            query("SET GLOBAL general_log=OFF")
            rollback = next(i for i, sql in enumerate(statements) if sql.upper().startswith("ROLLBACK"))
            before = [sql for sql in statements[:rollback] if sql.startswith(("DELETE FROM", "UPDATE "))]
            assert [stmt.split("`")[1] for stmt in before] == [
                "Customers_Address_Notes", "Customers_Address", "Invoices_Address_Notes", "Invoices_Address", "Invoices_Address"], before
            assert before[-1].startswith("UPDATE") and "rejected street" in before[-1], before
            for table, kept in (("Customers_Address_Notes", kept_customer), ("Invoices_Address_Notes", kept_invoice)):
                assert fresh_sql(f"SELECT AddressId,Text FROM {table}") == [f"{kept}\tkeep"]
            assert fresh_sql("SELECT Id,CustomerId,Street FROM Customers_Address") == [f"{kept_customer}\t{customer}\tkept customer"]
            assert fresh_sql("SELECT Id,InvoiceId,Street FROM Invoices_Address") == [f"{kept_invoice}\t{right}\tkept invoice"]
            assert fresh_sql("SELECT Id FROM Customers ORDER BY Id") == [customer, str(new_customer)]
            assert fresh_sql("SELECT Id FROM Invoices ORDER BY Id") == [str(right), str(new_invoice)]
            assert items() == survivors
            print("Verified omitted Address, owner-scoped clears on both paths, late rollback and same-graph retry.")

            archived, = fresh_sql("INSERT INTO ArchivedCustomers (Name) VALUES ('archived') RETURNING Id")
            fresh_sql(f"INSERT INTO Invoices_Recipients VALUES ({right},{customer}),({new_invoice},{customer})")
            subprocess.run([work / "native/program", socket, "--weak-homes",
                            *map(str, (right, customer, new_customer, archived))], check=True)
            assert fresh_sql("SELECT Id,CustomerId FROM Invoices ORDER BY Id") == [
                f"{right}\t{new_customer}", f"{new_invoice}\t{new_customer}"]
            assert fresh_sql("SELECT InvoiceId,CustomerId FROM Invoices_Recipients ORDER BY InvoiceId") == [
                f"{right}\t{new_customer}", f"{new_invoice}\t{customer}"]
            assert fresh_sql("SELECT Id FROM Customers ORDER BY Id") == [customer, str(new_customer)]
            assert fresh_sql("SELECT Id FROM ArchivedCustomers") == [archived]
            print("Verified both weak edges reject archive-only IDs and retry against the declared customer home.")

            # Use an empty junction when changing its declared target in this fixture.
            fresh_sql("DELETE FROM Invoices_Recipients")
            invoice_model = fresh_models / "invoice.model"
            invoice_model.write_text(invoice_model.read_text().replace(
                '"struct.target": "Customers"', '"struct.target": "ArchivedCustomers"', 1))
            subprocess.run([sys.executable, sample / "refresh_writer.py", Path(sys.argv[4]).resolve(), compiler,
                            "--storage", "occurrence", "--models", fresh_models, "--selectors", selectors,
                            "--output", app / "samples/invoice/generated"], check=True)
            compile_writer()
            subprocess.run([work / "native/program", socket, "--split-homes", str(right)], check=True)
            assert fresh_sql("SELECT Name FROM Customers WHERE Name LIKE 'split%'") == ["split active"]
            assert fresh_sql("SELECT Name,Email FROM ArchivedCustomers WHERE Name LIKE 'split%'") == [
                "split archive\tarchive@example.test"]
            assert fresh_sql("SELECT i.Id,c.Name FROM Invoices i JOIN Customers c ON c.Id=i.CustomerId "
                             f"WHERE i.Id={right}") == [f"{right}\tsplit active"]
            assert fresh_sql("SELECT j.InvoiceId,c.Name FROM Invoices_Recipients j "
                             "JOIN ArchivedCustomers c ON c.Id=j.CustomerId") == [f"{right}\tsplit archive"]
            print("Verified separate weak target tables, shared sequence, conflicting-home rollback and retry.")

            fresh_sql("ALTER SEQUENCE DeliveryNote_Id_seq RESTART WITH 3001; "
                      "ALTER TABLE Invoices_DeliveryNote ADD CONSTRAINT reject_note_text CHECK (Text <> 'invalid note')")
            saved = subprocess.check_output([work / "native/program", socket, "--occurrence-notes", str(right)], text=True)
            note_owner, note_id, cleared_id = map(int, saved.split())
            assert min(note_id, cleared_id) >= 3001 and note_owner != note_id
            assert fresh_sql("SELECT Id,InvoiceId,Text FROM Invoices_DeliveryNote") == [
                f"{note_id}\t{note_owner}\tfresh note"]
            print("Verified independent note IDs, owner matching, selected clear, rollback and same-graph retry.")


            fresh_sql("ALTER TABLE Invoices_Address_Notes ADD CONSTRAINT reject_nested CHECK (Text <> 'invalid nested')")
            other_note, = fresh_sql(f"SELECT Id FROM Invoices_Address_Notes WHERE AddressId={kept_invoice}")
            printed = subprocess.check_output([work / "native/program", socket, "--nested-owned",
                                               str(new_customer), other_note], text=True)
            owner, customer_address, customer_note, invoice_address, kept = map(int, printed.split())
            assert fresh_sql(f"SELECT Id,Text FROM Customers_Address_Notes WHERE AddressId={customer_address}") == [
                f"{customer_note}\tcustomer nested note"]
            assert fresh_sql(f"SELECT Id,Text FROM Invoices_Address_Notes WHERE AddressId={invoice_address}") == [
                f"{kept}\tmerged"]
            items_command("delete", owner)
            assert fresh_sql(f"SELECT Id FROM Invoices_Address_Notes WHERE AddressId={invoice_address}") == []
            assert fresh_sql("SELECT Id,Text FROM Invoices_Address_Notes") == [f"{other_note}\tkeep"]
            assert fresh_sql(f"SELECT Text FROM Customers_Address_Notes WHERE Id={customer_note}") == ["customer nested note"]
            print("Verified nested owned notes at two paths, merge, matched replacement, rollback, retry and invoice deletion.")
