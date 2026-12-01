# Embedded PHP invoice parser

Build from the OpenM3 root with a C++17 compiler, PHP 8.5 development headers
and the matching Embed SAPI library. On Ubuntu with the versioned packages installed:

```sh
c++ -std=c++17 $(php-config8.5 --includes) prototypes/php_embed/parse_model.cpp \
    -lphp8.5 -o /tmp/openm3-parse-model
/tmp/openm3-parse-model /path/to/simplecpp/compiler/boot.php \
    samples/invoice/src/model/invoice.model
```

Use a prepared Simple C++ checkout with the fragment parser from commit
`3ee87737f` and its generated compiler files. The executable starts one PHP
interpreter and passes the original model bytes and the offset of the sample's
`readonly_if` function to the parser. Its output uses zero-based byte offsets.
The body span includes both braces, and the resume offset points immediately
after the closing brace.
