# OpenM3 coding style

## Names, types and ownership

- Use the owning module's namespace and naming conventions. Preserve authored model names, reflected property names and public APIs exactly.
- Declare field, parameter and result types. Keep required values nonnullable. Distinguish absence, failure and present values such as zero, false or an empty string.
- Let declarations express collection key and element types. Document units, ranges, sentinels and ownership where the type leaves them unclear. For a borrowed value, identify its owner and how long the borrow is valid.
- Keep representation and local invariants with the data type. Put traversal, planning and execution policy with the code that performs those operations.

## Layout

- In brace-based code, indent blocks with tabs displayed at four columns. Indent continuations at least one additional level. In Python, use four spaces.
- Put a named function or method's opening brace on its own line. For other blocks, put it on the header line for up to five body lines and on its own line for longer bodies. Count nonblank code lines, including nested blocks.
- Write every block over multiple lines, with its closing brace on its own line. Start a following branch, handler or trailing loop condition on a new line.
- Use one statement per line. Separate functions and distinct steps with a blank line. Aim for 120 columns and wrap at meaningful boundaries. Group operands in compound conditions so evaluation order is clear.
- In native C++, indent namespace contents one level. Place pointer and reference symbols beside the declarator, as in `const Row &row`. Qualify instance members with `this->` and static members with their owning class.

## Documentation and member order

- Give each declared type a short comment describing its role. Document the purpose of functions longer than five body lines and shorter functions whose contract needs explanation.
- Order class members by constants, static fields, instance fields, constructors, destructors, instance methods and static methods. Separate nonempty groups with a blank line. Use group headings when a class has more than two groups and more than five declared members. Place each heading before the first member’s documentation and attributes. Use these headings in order: `/** CONSTANTS */`, `/** STATIC PROPERTIES */`, `/** PROPERTIES */`, `/** CONSTRUCTOR */`, `/** DESTRUCTOR */`, `/** METHODS */`, `/** STATIC METHODS */`. Count each declared field, constant and method once. Within a method group, place entry points before their helpers.

## Generated code and verification

Change generated code through its generator or template. Preserve authored literals and source-map byte spans. For formatting-only changes, compare executable tokens and literal contents, then run the affected checks. For the model reader, use the [reader build and verification instructions](../reader/README.md).

## Enforcement

Run `python3 tools/check_style.py` from the checkout to check changes since HEAD, including new files. Use `--base COMMIT` to check a branch. The OpenM3 style workflow runs the check on pushes and pull requests. For handwritten `.phs` and `.php` files it checks tab indentation, named-function brace placement, role comments on type declarations, and purpose comments on named functions with more than five code lines. The declaration checks run when the declaration line changes. They recognize Simple C++ reflection attributes and `data struct`. Editing a class or direct member declaration, heading or group boundary checks the whole class for group order, blank lines and headings. An edit confined to a method body leaves the class layout alone. A group heading does not count as a purpose comment. Run `python3 tools/test_style.py` to exercise these rules. This adapts the token-based declaration checks from the [upstream checker](https://github.com/alexstanciu-1/simplecpp/blob/b2606d2e9/compiler/tools/check_style.py). Review the remaining conventions, including native C++ and Python layout, during code review.

Adapted from the [Simple C++ compiler coding style](https://github.com/alexstanciu-1/simplecpp/blob/b2606d2e9/compiler/docs/code_style.md).
