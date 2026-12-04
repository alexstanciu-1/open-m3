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
| `--workload` | The same sources with invoice, payment and CSV assertions in the entry. |
| `--model-only` | Just the model classes and a minimal entry, for isolating generation and native build costs. |
| `--reflection` | Explicit opt-in to emit the Simple C++ attributes and native reflection header for comparison. Can be combined with any build mode. |

The workload issues invoices from an accepted quote, prices a line sold per ten units, groups VAT by category and rate, and checks that issued names survive edits to the source records. It applies a EUR 200 receipt across two invoices. The first is paid in full at EUR 180.50 and the second has EUR 161.00 outstanding. It exports both invoices and verifies CSV row boundaries and quoting. [Workflow](workload/main.phs) · [Typed export generator](csv_export.py)

## WSL cold build baseline

Three alternating runs of each configuration on AMD Ryzen 5 PRO 4650G, Simple C++ c1f3c8010, Clang 18.1.3, libc++ and Ninja 1.11.1 at -O2. Each run started with empty generated, C++ and native directories. Times cover model generation through linking. The prebuilt model-reader, runtime libraries and filesystem cache were reused. The executable ran successfully after each timed build. A database is unnecessary.

| Ninja jobs | Reflection off | Three builds (s) | Median (s) |
| ---: | --- | --- | ---: |
| 10 | Default | 19.67, 21.55, 19.41 | 19.67 |
| 10 | With invoice workflow | 21.42, 26.01, 20.84 | 21.42 |
| 4 | Default | 28.41, 33.59, 30.03 | 30.03 |
| 4 | With invoice workflow | 30.97, 32.83, 33.32 | 32.83 |

Supply a new directory with `--output` to retain the generated source and module manifest in `model/`, emitted C++ in `cpp/`, and the build graph, executable and .ninja_log in `native/`. Omitting the option uses a disposable directory. The earlier 36-type reflection-enabled baseline is available in [the original fixture](https://github.com/alexstanciu-1/open-m3/tree/f6f7a023b75e2b5f274d317728b1479c0bf40c8b/samples/billing-small).
