# Imported interface resolves to the wrong C++ namespace

An invoice declared in `Omi\OpenM3\InvoiceProject` imports the marker interface `OpenM3\Model\StoredRecord` and implements it by its short name. The import should bind to the declared interface even though the invoice namespace also contains a component named `OpenM3`.

## Verified on dev002

All three revisions were tested with the same three PHS files in fresh output directories with PHP 8.5, Clang 18.1.3, C++23, libc++, -O2, Ninja -j1 and reflection disabled. The entry point just returns zero. The fixture has no OpenM3 or database dependency.

| Simple C++ revision | Generated C++ base of Invoice | Result |
| --- | --- | --- |
| [c1f3c8010](https://github.com/alexstanciu-1/simplecpp/commit/c1f3c8010) | `scpp_records_ns_OpenM3_ns_Model::StoredRecord` | Native build exited 0. Program exited 0. |
| [9ebfaa42c](https://github.com/alexstanciu-1/simplecpp/commit/9ebfaa42caa0be4219ffafbb3d444575c7d9f0c9) | `OpenM3::Model::StoredRecord` | Native build exited 1 while compiling generated invoice.cpp. |
| [a5cd49f84](https://github.com/alexstanciu-1/simplecpp/commit/a5cd49f849f0e10e662717d6facb28dd24e5cc15) | `::App::OpenM3::Model::StoredRecord` | Native build exited 0. Program exited 0. |

On 9ebfaa42c, Clang reported the following at invoice.cpp:8:33.

```text
error: no member named 'Model' in namespace 'App::Omi::OpenM3'; did you mean '::App::OpenM3::Model'?
    8 | struct Invoice : public virtual OpenM3::Model::StoredRecord {
```

On the failing revision, C++ lookup finds the enclosing `App::Omi::OpenM3`. The fixed compiler emits the globally qualified base, which selects the interface named by the PHS import.

The full generated OpenM3 invoice model also built and its executable exited 0 on a5cd49f84. With reflection off, fresh output, a prebuilt runtime and Ninja -j10, generation through native linking took 1.125 s on dev002.

## Reproduce

Use a prepared Simple C++ checkout for each revision, each with its own generated runtime headers, native layout facts and Clang runtime archive. Make PHP 8.5, Python 3, Ninja, clang++ and the libc++ headers and libraries available. If libc++ is installed outside the system paths, set CPLUS_INCLUDE_PATH, LIBRARY_PATH and LD_LIBRARY_PATH for that installation. From the extracted fixture run each command separately.

```bash
./run.sh /path/to/simplecpp-c1f3c8010
./run.sh /path/to/simplecpp-9ebfaa42c
./run.sh /path/to/simplecpp-a5cd49f84
```

The runner prints the fresh build directory for inspecting generated C++ and runs the executable after a successful build.
