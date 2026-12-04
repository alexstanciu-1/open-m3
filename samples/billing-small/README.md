# Small billing model for compiler optimization

From the repository root, pass the compiled OpenM3 model-reader and a prepared Simple C++ checkout matching simplecpp.rev.

~~~sh
python3 samples/billing-small/compile.py "$MODEL_READER" "$SCPP_ROOT"
~~~

The driver starts with empty generation, C++ and native build directories. It generates PHP-flavor model classes and reflection, builds a minimal linked program with Clang at -O2 and Ninja at four jobs, then runs the program. Total wall time covers generation through link. The reader and Simple C++ runtime are prebuilt. Run three times for a median. A database is unnecessary.

## Optimization baseline

The fixture selects 36 types and 306 properties from the full billing sample. Its 13 root collections cover lead and opportunity tracking, quotes, contracts, orders, accepted service, invoices and payment allocations. Declarations retain their original scalar types, required flags, ownership and reference homes. All 36 types are reachable from App.

Cold wall times on the parent project at 154558b with Simple C++ c1f3c8010, Clang 18.1.3, libc++ and Ninja 1.11.1 at four jobs. Three fresh builds per host, each followed by a successful executable run.

| Host | Three cold builds | Median |
| --- | --- | ---: |
| WSL | 31.10 s, 32.62 s, 29.22 s | 31.10 s |
| dev002 | 13.75 s, 13.78 s, 13.74 s | 13.75 s |

The WSL baseline is calibrated for about 30 seconds. On the median WSL run, model generation and reflection took 0.82 s, and the compiler build through link took 30.27 s. Ninja accounted for 29.59 s within the compiler build. Faster results after compiler optimization are desirable.

For profiling, add `--output /tmp/billing-small-profile-1` to the command above. Choose a new directory each time. It retains the generated model in `model/`, emitted C++ in `cpp/`, and the executable, build graph and .ninja_log in `native/`.
