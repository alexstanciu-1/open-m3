# Open M3 UI MVVM Core Model

Date: 2026-06-29

Decision: MVVM declarations are first-class fields in the Open M3 UI model. They are not placed under an `mvvm` prefix/object.

The UI model is already an MVVM-oriented description. A node should describe its view role and binding/action behavior directly:

```json
{
  "type": "text",
  "id": "invoice_status",
  "text": { "bind": "viewModel.status" },
  "show": "viewModel.ready"
}
```

For DescriptiveJS v1 this materializes to standard DescriptiveJS declarations such as:

```html
<p data-dp-id="invoice_status" q-text="viewModel.status" q-show="viewModel.ready"></p>
```

For v1, DescriptiveJS is also the URL/UI-state runtime. Open M3 addressable UI states should materialize into DescriptiveJS URL definitions, while the Open M3 source model remains target-neutral. See `openm3_ui_state_url_runtime_2026_06_30.md`.

## Core Declarations

Initial canonical fields:

- `text`: static text string or `{ "bind": "..." }`, materialized as text content or `q-text`.
- `html`: `{ "bind": "..." }`, materialized as `q-html`.
- `model`: expression, materialized as `q-model` for two-way input/select/textarea bindings.
- `show`: expression, materialized as `q-show`.
- `if`: expression, materialized as `q-if`.
- `each`: repeat declaration, materialized as `q-each` on a template.
- `class`: map of class name to expression, materialized as `:class`.
- `style`: map of style name to expression, materialized as `:style`.
- `on`: event/action declarations, materialized to target runtime event wiring.

Example repeat:

```json
{
  "type": "list",
  "id": "invoice_items",
  "each": {
    "items": "viewModel.invoice.items",
    "item": "item"
  },
  "children": [
    { "type": "text", "text": { "bind": "item.description" } }
  ]
}
```

Example event:

```json
{
  "type": "button",
  "id": "invoice_reload",
  "label": "Reload Invoice",
  "on": {
    "click": {
      "action": "invoice.load",
      "payload": { "source": "invoice_reload" }
    }
  }
}
```

## Compatibility Shorthands

The current materializer still accepts older shorthand fields while samples migrate:

- `bind` on `text` nodes maps to `text.bind`.
- `bind` + `itemName` on `list` nodes maps to `each`.
- `action` on `button` nodes maps to `on.click.action`.

These are compatibility inputs, not the preferred model shape.

## Target Boundary

The Open M3 UI model must not use DescriptiveJS `q-*` attributes as its canonical source vocabulary. DescriptiveJS is the v1 MVVM runtime target, so `q-text`, `q-each`, `q-model`, and related attributes are materialized output.

Future native targets should materialize the same core fields into native MVVM declarations rather than carrying DescriptiveJS directive names forward.

## Planned Refinements

Open M3 owns the canonical UI model. DescriptiveJS is part of the Open M3 project family and may be changed when the runtime contract needs to improve. The default decision is still to keep the Open M3 model target-neutral, then lower it into DescriptiveJS v1 declarations for PWA and webview targets.

These refinements were identified from the current Open M3 model and DescriptiveJS legacy capabilities, with earlier systems used only as historical input.

### Include / Component

Open M3 should add a first-class include/component node for reusable UI fragments:

```json
{
  "type": "include",
  "component": "invoice_line",
  "props": {
    "line": { "bind": "line" },
    "currency": { "bind": "viewModel.currency" }
  }
}
```

The component is the Open M3 concept. DescriptiveJS `q-func` / `q-call` are implementation helpers, not the definition of a component. A component may materialize through one of several strategies:

- DescriptiveJS `q-func` / `q-call` when the component should remain a runtime callable fragment.
- build-time template expansion when the component is static and expansion is simpler.
- target-native component/view declarations in later native materializers.
- remote-loaded or packaged UI fragments later, if the runtime needs them.

This also covers recursive/tree rendering. The Open M3 model should describe the component call; the materializer decides whether to use DescriptiveJS calls or expansion. A component may still use `q-func` / `q-call` internally after materialization; those remain runtime helpers inside the rendered component.

### Branches

Open M3 currently has `if`. It should add a branch form for `if` / `else-if` / `else`:

```json
{
  "type": "branch",
  "cases": [
    {
      "if": "viewModel.status === 'draft'",
      "node": { "type": "text", "text": "Draft" }
    },
    {
      "elseIf": "viewModel.status === 'confirmed'",
      "node": { "type": "text", "text": "Confirmed" }
    },
    {
      "else": true,
      "node": { "type": "text", "text": "Unknown" }
    }
  ]
}
```

DescriptiveJS v1 does not need a first-class `q-else`. The materializer can lower branches to multiple `q-if` templates by negating earlier cases. The `else` branch is equivalent to an `else-if true` guarded by all previous conditions being false. Grouped branch evaluation can be added later if repeated expression evaluation becomes measurable; it is not part of the immediate scope.

### Dynamic Attributes

Open M3 should add generic dynamic attributes:

```json
{
  "type": "image",
  "attrs": {
    "src": { "bind": "photo.url" },
    "alt": { "bind": "photo.alt" },
    "loading": "lazy"
  }
}
```

DescriptiveJS already supports generic `:attr` bindings, for example `:title="myTitle"`. The Open M3 materializer should output `:src`, `:alt`, `:href`, and other dynamic attributes from `attrs` bindings. Static values should remain static attributes.

### Class Binding

Open M3 should support both object-style and expression/string class binding:

```json
{
  "class": {
    "is-overdue": "invoice.daysOverdue > 0"
  },
  "className": { "bind": "viewModel.invoiceClass" }
}
```

Current DescriptiveJS supports object-style `:class` only. The preferred small runtime improvement is to keep that object form and interpret numeric keys as class-list expressions:

```html
<div :class="{ active: isActive, '0': wrapClass, '1': wrapClass_2 }"></div>
```

Rules:

- non-numeric keys keep current boolean toggle behavior.
- numeric keys evaluate their value as a string/list of classes to apply dynamically.
- DescriptiveJS should track the previous dynamic class list for numeric entries so base/static classes are not removed.

This keeps existing DescriptiveJS syntax compatible, keeps the runtime change small, and lets Open M3 express class intent freely while materializing it into the object form.

### Expression Normalization

Open M3 expressions should remain authored in Open M3 terms:

```json
{
  "text": { "bind": "viewModel.customer.name" },
  "className": { "bind": "wrapClass" }
}
```

The DescriptiveJS materializer is responsible for producing expressions that read watched proxy properties correctly. For example, a top-level Open M3 expression such as `wrapClass` may lower to a DescriptiveJS expression such as `$data.wrapClass` or another scoped equivalent if that is required for reliable proxy watching.

The normalization rules should be centralized in the materializer so samples and component generators do not need to know DescriptiveJS scoping details.

### Keyed Loops

Open M3 should keep `each.key` as part of the canonical repeat declaration:

```json
{
  "type": "list",
  "each": {
    "items": "viewModel.lines",
    "item": "line",
    "key": "line.id"
  }
}
```

DescriptiveJS test templates contain `:key` examples, but `:key` is not currently implemented as special loop reconciliation behavior. Open M3 should keep `each.key` available as semantic information, but v1 should not depend on it.

Keyed loops are a later optimization/correctness feature for cases such as row reordering, focus preservation, row-local state, animation, diagnostics, or large-list performance. If those needs appear, the preferred fix is to improve DescriptiveJS loop reconciliation rather than weakening the Open M3 model.

## Current Bias

Open M3 should keep the v1 MVVM model focused on UI intent, bindings, actions, components, and target materialization. Additional metadata should be added only when a concrete Open M3 consumer needs it.

For v1, the immediate UI-model/runtime work should focus on:

1. include/component abstraction
2. generic dynamic attributes
3. centralized expression normalization
4. numeric-key class-list support in DescriptiveJS `:class`
5. branch lowering, with optimization deferred
6. keyed loop support only when a concrete correctness or performance need appears
