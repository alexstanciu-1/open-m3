# Small billing compiler benchmark

From the repository root, pass the compiled OpenM3 model-reader and a prepared Simple C++ checkout matching simplecpp.rev.

~~~sh
python3 -B samples/billing-small/compile.py "$MODEL_READER" "$SCPP_ROOT" --workload --output /tmp/billing-small-profile-1
~~~

Ninja uses ten jobs by default. Pass `--jobs N` to override it.

Both the default benchmark and the invoice workflow run with **compiler reflection off**. OpenM3 reads the authored model once and uses its own metadata to generate typed classes and CSV exporters. Each exporter writes the record Id and declared scalar fields in declaration order. It quotes text, escapes embedded quotes and leaves absent values empty. Owned collections and references are separate records. The benchmark includes 94 types, 1,224 declared properties and 23 root collections selected from the full billing sample.

| Build option | What compiles and runs |
| --- | --- |
| Default | The model classes, typed exports and a minimal linked entry. |
| `--workload` | The same sources plus the handwritten billing operations and their offline tests. |
| `--model-only` | Just the model classes and a minimal entry, for isolating generation and native build costs. |
| `--reflection` | Explicit opt-in to emit the Simple C++ attributes and native reflection header for comparison. Can be combined with any build mode. |

The workload issues invoices from an accepted quote, prices a line sold per ten units, groups VAT by category and rate, and checks that issued names survive edits to the source records. It applies a EUR 200 receipt across two invoices. The first is paid in full at EUR 180.50 and the second has EUR 161.00 outstanding. It exports both invoices and verifies CSV row boundaries and quoting. A second sale confirms ten units at EUR 80 per ten and bills two dispatches of six and four. After the first dispatch, the catalogue price changes to EUR 120 per ten. Both invoices retain the confirmed price and a single EUR 80 receipt settles them. Business source size counts the handwritten files in `billing/`. Fixtures and assertions live in `tests/`, and `workload/main.phs` is the runner. [Billing operations](billing/) · [Sale test](tests/partial_sale.phs) · [Workflow](workload/main.phs) · [Typed export generator](csv_export.py)

The recurring example imports meter readings keyed by source and external event ID.
An exact replay adds no units. A conflicting reading or register mismatch produces
an exception with its input row. For 30 GB consumed and 20 GB included, the sample
charges 10 GB at EUR 1.75. An upgrade from one to two seats halfway through November
adds EUR 90 in monthly charges. The invoice is EUR 129 including the sample's 20%
tax rate. A separate billing run retries a failed subscription while preserving a
previously issued invoice. These operations use caller-supplied in-memory history.
The monthly pricing example uses calendar months, actual service days and permanent
quantity or price changes. [Recurring sale test](tests/usage_intake.phs)

The merchandise return example authorizes three of six invoiced units and receives
two damaged units. Closing inspection releases the short-delivered unit. Two credit
notes cover the original EUR 48 sale. Partial credits allocate the original taxable
base cumulatively so a sequence of small returns preserves the original tax cents.
[Return workflow test](tests/return_sale.phs)

The account example converts two qualified leads for the same buyer to one
customer. A registration and tax review opens the credit facility. Outstanding
invoices and credit notes determine the available amount. Dated contact roles
route invoices across a staff handover and statements to the configured mailbox.
[Account workflow test](tests/customer_onboarding.phs)

The settlement example applies USD receipts to a EUR invoice at the published fixing
on the receipt date. It reconciles both currency legs, unapplied cash and net card
proceeds after fees. Installments allocate cents cumulatively, then age unpaid
balances against each due date and grace period. A separate sale applies its
eligible early payment discount. The money examples use two-decimal currencies.
[Settlement test](tests/currency_settlement.phs) · [Installment test](tests/installments.phs)

The contract example freezes rates from an accepted offer and applies a signed
temporary amendment. It checks pricing before the amendment, during its term and
after expiry. A later index review uses the signed base price and the contract's
indexed share, lag and cap. [Contract test](tests/contract_changes.phs)

The opportunity flow converts a buyer decision into a priced proposal, preserves the
previous offer when the buyer selects an alternative, then confirms the accepted
revision as an order. The tax example prices a supply before and after certificate
revocation. The carrier example checks a nested packing manifest, volumetric weight,
and short or damaged receipts. Document allowances and freight charges allocate cents
across the applicable tax bases before settlement. [Opportunity and quote test](tests/deal_to_order.phs) · [Tax test](tests/product_tax.phs) · [Carrier test](tests/consignment.phs) · [Adjustment test](tests/document_terms.phs)

The service report crosses a signed price change, and the project delivery is billed
in two stages after inspection and release of its retainage. The contract calendar
handles notice windows and end-of-month renewal. Bank imports reconcile replayed
statements and structured payment references against issued invoices. All of these
examples execute offline. [Service test](tests/reported_services.phs) · [Project test](tests/project_acceptance.phs) · [Renewal test](tests/contract_exit.phs) · [Bank import test](tests/bank_import.phs)

## WSL cold build baseline

Historical baseline before adding partial dispatches. Three alternating runs of each configuration on AMD Ryzen 5 PRO 4650G, Simple C++ c1f3c8010, Clang 18.1.3, libc++ and Ninja 1.11.1 at -O2. Each run started with empty generated, C++ and native directories. Times cover model generation through linking. The prebuilt model-reader, runtime libraries and filesystem cache were reused. The executable ran successfully after each timed build. A database is unnecessary.

| Ninja jobs | Reflection off | Three builds (s) | Median (s) |
| ---: | --- | --- | ---: |
| 10 | Default | 19.67, 21.55, 19.41 | 19.67 |
| 10 | With invoice workflow | 21.42, 26.01, 20.84 | 21.42 |
| 4 | Default | 28.41, 33.59, 30.03 | 30.03 |
| 4 | With invoice workflow | 30.97, 32.83, 33.32 | 32.83 |

Supply a new directory with `--output` to retain the generated source and module manifest in `model/`, emitted C++ in `cpp/`, and the build graph, executable and .ninja_log in `native/`. Omitting the option uses a disposable directory. The earlier 36-type reflection-enabled baseline is available in [the original fixture](https://github.com/alexstanciu-1/open-m3/tree/f6f7a023b75e2b5f274d317728b1479c0bf40c8b/samples/billing-small).
