# Billing sample

This is a larger, independent OpenM3 model for a seller that quotes work, signs contracts, issues invoices and collects payments. The small invoice app remains the writer regression fixture. The billing fixture exercises model generation, occurrence storage and SQL access patterns. Its SQL workload seeds the database directly. It does not measure ORM save throughput.

## What lives together

| Read or operation | Data layout |
| --- | --- |
| List invoices, show a customer's statement, find overdue invoices | One 16-column invoice header including its Id. Keep seller and customer IDs, issued buyer display name, dates, currency, totals and current open amount together. A customer rename leaves an issued invoice recognizable. |
| Open an invoice | Fetch lines by invoice Id in position order. Store the sold description, quantity, unit price, tax and line net amount on the line. An optional product reference opens the current catalog entry. |
| Reproduce the issued document | The invoice owns its issue details, party snapshots and addresses, tax breakdown and adjustments. Payment terms, document references and line detail have separate occurrences. Fetch them when printing, exporting or investigating. File records locate external content. |
| Follow a sales relationship | A Party holds legal identity. A Customer is one seller's account for that party, with an account code, owner and optional credit terms, billing preferences, contacts and sites. Leads, activities and opportunities can develop before an invoice exists. |
| Inspect the commercial agreement | A quote records the offer and acceptance. A contract refers to the signed quote and owns terms, agreed rates, milestones and amendments. An invoice can point back to its contract. The billed line retains its historical price. |
| Verify work before billing | Orders record what the buyer authorized. Service reports capture billable time, shipments record goods sent, and returns record quantities received back. Each document references its order or agreement. |
| Apply a receipt | A payment owns allocations referencing invoices. One payment can cover multiple invoices and multiple payments can cover one invoice. The header carries the current open amount so the ordinary collections queue needs no allocation aggregation. |

The distinction between document totals, the amount payable at issue and later payments follows established invoice practice. Peppol also separates invoice lines, tax breakdowns, allowances, charges and supporting documents. ERPNext provides practical examples of the customer, opportunity and contract lifecycle. These sources informed the fixture's boundaries. [Peppol invoice structure](https://docs.peppol.eu/poacc/billing/3.0/syntax/ubl-invoice/) · [Peppol monetary totals](https://docs.peppol.eu/poacc/billing/3.0/syntax/ubl-invoice/cac-LegalMonetaryTotal/) · [Stripe partial payments](https://docs.stripe.com/invoicing/partial-payments) · [ERPNext Opportunity](https://docs.frappe.io/erpnext/opportunity) · [ERPNext Contract](https://docs.frappe.io/erpnext/contract)

## Graph and storage

All 123 record types are reachable from App. The model declares 1,656 properties and 40 root collections. Fresh occurrence DDL generates 136 tables across the application. For example, the owned route Invoices.Issued.Buyer.Address has its own occurrence. Invoices.Customer terminates at the Customers collection, and that reference adds one ID column to the invoice header. An invoice with no supporting documents or installments needs no rows in those tables. [App](model/app.model) · [Invoice](model/invoice.model) · [Invoice line](model/invoice_line.model) · [Customer](model/customer.model) · [Contract](model/contract.model)

| Hops from App | Routes ending in ownership | All routes including terminal references |
| ---: | ---: | ---: |
| 1 | 40 | 40 |
| 2 | 68 | 173 |
| 3 | 18 | 76 |
| 4 | 8 | 13 |
| 5 | 0 | 1 |
| 6–8 | 0 | 0 |

Counts use named record relationships, stop at a weak reference and exclude a return to a type already on the path. Half the smaller TF-ecomm/fuse2 measure is 118 types, 1,948 properties and about 100 root collections. This fixture reaches 104.2% of the type target. Counting each declaration at its shortest owned path, with the property itself as the last hop, gives 40 properties at hop one, 581 at two, 875 at three and 150 at four. That is 1,646 unique declarations through hop four, or 84.5% of the property target. The ten original fields first reachable at hop five are excluded. It exercises breadth, occurrence reuse and realistic invoice queries. The production graphs remain better tests of very wide selectors or unusually deep ownership.

## Reproduce the checks

Pass the path to the compiled OpenM3 model-reader. The default check validates reachability, reference homes, occurrence mapping and DDL. The database check additionally needs local MariaDB client and server binaries.

~~~sh
python3 samples/billing/check.py "$MODEL_READER"
python3 samples/billing/check.py "$MODEL_READER" --ddl > /tmp/billing-schema.sql
python3 samples/billing/check.py "$MODEL_READER" --db
~~~

The disposable workload uses 100 customer accounts, 10,000 invoices and 30,000 lines. It checks a converted lead through opportunity, quote, contract and invoice, checks three billable hours on an accepted service report against the same customer and contract as its sales order, retains issued buyer and item names after master-data edits, and verifies a receipt of 60 leaves 300 open on an invoice issued for 360. On this dataset MariaDB used the following indexes. Each plan read one table and avoided a filesort.

| Operation | Table | Index |
| --- | --- | --- |
| Latest invoices for one customer and seller | Invoices | ix_customer_statement |
| Open invoices due by a date for one seller | Invoices | ix_invoice_due |
| Lines of one invoice in document order | Invoices_Lines | uq_invoice_position |

Composite indexes are explicit SQL applied once to a fresh fixture until they can be declared in the model. The number index enforces uniqueness per seller for populated invoice numbers. The allocation index consolidates each payment/invoice pair. The indexes cost space and writes. The checks verify plan shape and results on this dataset. [Indexes](indexes.sql) · [Workload](workload.sql) · [Checks](check.py)

## Before production posting

Issuing must freeze the party and item snapshots, assign the legal document number, enforce currency and rounding rules, and persist the issued amounts in one transaction. Applying or reversing a payment must update allocations and OpenAmount atomically, serialize competing changes and protect against duplicate receipts. Credit notes need an explicit sign convention and a reference to the original document. Retention and deletion rules for issued records belong in the posting policy. The fixture models these data relationships without implementing a posting service.

The generated SQL stores monetary values in DECIMAL(20,4). The SQL fixture uses exact literals. The authored float type alone does not ensure exact arithmetic when preparing values in Simple C++. A posting implementation needs decimal arithmetic or validated scaled integers before binding, currency-specific rounding and enough unit-price and exchange-rate precision for the businesses served. Calendar dates suffice for this fixture. A production event trail also needs timestamps.
