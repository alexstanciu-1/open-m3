# Retire the handwritten module reader

The [audit](native-reader-retirement.md) records the starting point at `0d16930`. The compiled reader is the application entry point. Keep the existing invoice C++ sample API available alongside the independent native benchmark as a compatibility reference.

| Order | Work | Acceptance check |
|---|---|---|
| 1 | Pagination bounds | Reject overflowing literals during parsing and negative captured limits and offsets before accessing the session, including child limits on empty pages. Accept zero. |
| 2 | Repeated relationship selections | Merge unqualified occurrences into one step and reject conflicting filters or ordering at the repeated selection. |
| 3 | Typed comparisons and membership | Exercise integer, decimal, date and text membership in flat reads and graph predicates. Keep variable lists on direct SQL and reject incompatible vector types. Use explicit null tests for compiled queries. |
| 4 | Recursive graph traversal | Exercise a root predicate crossing two edges. Verify selection and attachment beneath a singular edge against a graph with a meaningful second hop. |
| 5 | Mixed invoice page | Run the same filtered Items, DeliveryNote, grouped root predicates, paging and list inputs against both readers. Compare order, fields, identities and relation states. |
| 6 | Decoder boundaries | Verify unsigned IDs, nullable dates, required NULL, empty and binary strings, width mismatch and decimal conversion at the appropriate model or cursor boundary. |
| 7 | Caller transaction recovery | Fail hydration with unread rows. Verify transaction ownership, roll back and execute the same site again. |
| 8 | Runtime selector contract | Keep the sample prepare-from-text and positional API usable. The application API uses typed compiled query sites. |
| 9 | Selection metadata | Keep result-level selection metadata and hidden persisted IDs in the standalone compatibility API. Compiled sites expose model identity and selected relation state on returned objects. |
| 10 | Physical removal | Move the native implementation under the invoice benchmark, preserve the sample include, isolate its build and run both parity and benchmark entry points. |

Record verification against the actual compiler pin and database as each change lands. Keep the oracle available throughout migration.

## Implementation and evidence

- **Pagination and repeated paths.** The parser checks written page operands against signed 64-bit bounds. Companion generation emits guards for captured limits and offsets before any session lookup. The compiler merges repeated unfiltered relationship selections before assigning layouts. The second occurrence supplies the diagnostic position when the selections conflict. [Parser](../modules/query/parser.phs) · [Provider](../modules/orm/read/generator/query/plan.phs) · [Diagnostic tests](../samples/invoice/tests/query/provider/check.py)
- **Bind contract.** Compiled scalar captures use their mapped integer, string or floating-point kind. Integer columns accept integer vectors, text and date columns accept string vectors, and decimal columns accept floating-point vectors. Empty sets retain their established IN and NOT IN semantics. Use `IS NULL` or `IS NOT NULL` for null tests. Heterogeneous or nullable dynamic argument lists and MariaDB's implicit cross-type coercions remain available through the runtime-selector sample. The typed compiled API requires an explicit conversion at the caller. [Provider type checks](../modules/orm/read/generator/query/plan.phs) · [Compatibility binder](../samples/invoice/bench/native_reader/arguments.hpp)
- **Graph traversal.** Each path hop in a parent predicate becomes a correlated EXISTS. A singular selection of scalar fields still joins in its parent's step. A singular selection that itself owns a traversal uses a batched step keyed by the original owner. Its first result column supplies target IDs for dependent steps. Shared target IDs are deduplicated before loading their children. The Hotel fixture crosses Hotel → link → facility, checks three qualifying roots, and follows a shared facility to its labels, including an empty collection. [Planner](../modules/orm/read/generator/query/graph.phs) · [Generated attachment logic](../modules/orm/read/generator/graph_models.py) · [Hotel regression](../samples/hotel/tests/read/rooms.phs.in)
- **Mixed page, hydration and recovery.** The paired executable checks IDs, field values, filtered item membership and complete note state across two pages, a zero limit and an empty ID vector. Separate checks exercise signed pagination failures before installing a reader session, required NULL with unread rows in a caller transaction, rollback and reuse, unsigned owner and identity values, persisted-ID protection, nullable dates, and cursor conversion failures. [Invoice fixture](../samples/invoice/tests/query/reader_parity.phs.in) · [Native oracle and runner](../samples/invoice/tests/query/read_plan.py)
- **API and removal.** The compiled result exposes identity on returned models and relation state per object. A caller that needs a runtime selector, empty-page selection metadata or a low-level hidden persisted ID can still use the invoice C++ sample. Its original public include resolves the five relocated headers under the benchmark. The `--profile` runner builds the benchmark independently of the plan regression. [Sample API](../samples/invoice/app/invoice_reader.hpp) · [Native baseline](../samples/invoice/bench/native_reader/plan.hpp) · [Usage](../modules/query/README.md)

## Verification

All ten inventory items are resolved on Simple C++ `6f41cceb57e3` and MariaDB 10.11.14.

| Check | Observed result |
|---|---|
| Invoice native and compiled parity, `read_plan.py --compare-provider` | Both readers returned invoices 2 and 1 on page one, invoice 3 on page two and empty pages for an empty list and a zero limit. Only invoice 1 received items 42 and 43. The bounds, caller rollback, decoder, maximum-ID and reuse checks passed in the same fixture. |
| Provider regression, `provider/check.py` | PHP and JS callers, whole-root projection, incompatible captures and schema invalidation passed. Protocol checks also verify one Items SELECT for two dotted paths, the largest signed limit, overflow and conflicting path diagnostics. |
| Hotel, `samples/hotel/tests/read/check.py` | Existing Hotel and Property output matched archived Omi. The additional OpenM3 assertions returned Hotels 10, 20 and 30, reused the Pool object, attached labels 81 and 82 once and retained an empty complete collection on Spa. |
| Standalone native baseline, `read_plan.py --profile` | Completed direct and prepared runs for dense and sparse pages of 1, 100 and 1,000 invoices. The five relocated headers are byte-identical to the originals. |
| Build hygiene | Invoice regeneration check, changed-line style check and `git diff --check` passed. |

The decimal boundary belongs to the driver. Model fixtures test mapped DECIMAL values and the same `0.1` comparison through bound and direct SQL. Raw cursor fixtures exercise rounding, exponent notation, malformed numeric text and result-width mismatch. Text outside MariaDB's DECIMAL output can have driver-specific syntax: the pinned direct cursor uses finite C-locale floating-point conversion, which accepts a leading plus, while the standalone native text decoder rejects that spelling. The sample retains its original decoder contract.
