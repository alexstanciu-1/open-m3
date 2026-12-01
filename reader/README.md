# OpenM3 model reader

The Simple C++ reader accepts the invoice sample's object literals, arrays, identifier
or double-quoted keys, JSON strings, booleans, null, and inline JS-flavor `fn` values.
It writes one JSON object per input file, in argument order. Each function value
records its parameter names, the half-open byte range of its braced body, and the
offset at which the reader resumed. Offsets refer to the original file.

Prepare the runtime as described below, then build with Linux Clang/libc++, PHP 8.5 development headers and Embed SAPI, and a
prepared Simple C++ v0.2 checkout containing the fragment API from `3ee87737f`.
The build uses that checkout's default Clang runtime, generated headers and native facts.

```sh
python3 reader/build.py "$SCPP_ROOT" /tmp/openm3-model-build
/tmp/openm3-model-build/model-reader "$SCPP_ROOT/compiler/boot.php" samples/invoice/src/model/invoice.model
python3 reader/check.py /tmp/openm3-model-build/model-reader "$SCPP_ROOT/compiler/boot.php"
```

For a locally extracted PHP 8.5 SDK, pass `--php-prefix /path/to/sdk/usr` to the
build script. Its library directory must provide the embed library and its SONAME.

The native host initializes PHP once per invocation. The adapter keeps one compiler
frontend for that build and creates a closure bound to one source snapshot per
input file. The Simple C++ reader calls that closure at each function's byte offset.

## Generate and compile the invoice class

The Simple C++ emitter uses the JSON runtime to read the model and its source
spans. Prepare the compiler checkout once before building the reader:

```sh
(cd "$SCPP_ROOT" && cmake --preset default -DSCPP_ENABLE_JSON=ON -DSCPP_ENABLE_FILESYSTEM=ON && cmake --build --preset default --target scpp_json scpp_filesystem)
```

Generate the classes, compile with the invoice test entry, and run the native program:

```sh
models=samples/invoice/src/model
python3 reader/generate.py /tmp/openm3-model-build/model-reader "$SCPP_ROOT" /tmp/invoice-build \
    "$models"/*.model --metadata-dir samples/invoice/model --entry reader/tests/invoice_rule.js
/tmp/invoice-build/program
```

The five files under `samples/invoice/src/model/` are the authored sample.
The command regenerates its checked-in runtime JSON in `samples/invoice/model/`.
The native invoice application loads those files without PHP. Both the class emitter
and ORM consume `ModelDefinition` from the Model module. Legacy JSON spelling
`type.name` and authored `type` resolve to the same property type.
A path refinement such as `App.Invoices.Items.Quantity.required` applies at that use.
The generated `InvoiceItem.Quantity` field uses its declaration's optionality.

Omit `--entry` to generate the classes, metadata and source maps without compiling.
Without `--metadata-dir`, runtime JSON is written under `OUTPUT/model/`.
Each map identifies the original model and gives half-open UTF-8 byte ranges.
Generated signatures map to their authored declarations. Copied rule bodies map
byte for byte, so compiler diagnostics can be reported at the original expression.
For this slice a model date uses string storage, optional scalars use nullable
types, and list fields use vectors of their declared element type.
