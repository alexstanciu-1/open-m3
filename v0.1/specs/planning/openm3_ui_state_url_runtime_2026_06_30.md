# Open M3 UI State URL Runtime

Date: 2026-06-30

## Decision

For v1, DescriptiveJS is the URL/UI-state runtime. Open M3 materializes addressable UI state definitions into DescriptiveJS URL definitions.

Replacement is allowed later, but not part of current scope.

## Concept

Open M3 treats URL definitions as UI state descriptors, not as web-only page routing.

A path such as:

```text
contact
```

means:

```text
activate the `contact` UI state
```

For PWA/web targets, that state is projected to a browser URL such as `/contact`. For native webview targets, the same state may be projected to app navigation/deep-link state. For tests and AI-agent workflows, the same state can be invoked without a browser URL at all.

Canonical idea:

```text
addressable UI state
  -> optional URL projection
  -> optional native navigation projection
  -> runtime state mutation
```

## DescriptiveJS Baseline

DescriptiveJS already has a URL controller runtime in:

```text
open_m3_primary/_legacy_code/descriptivejs/src/core/url-controller.js
```

The current runtime supports:

- root URL definition object
- nested `urls`
- `index` handler for default/current state
- `test` handler for dynamic matching
- `get` handler for URL generation
- `init` hook
- `notfound` hook
- `unload` hook
- lazy-loaded child URL modules through `src`
- programmatic navigation through `$.url.set(...)`
- URL generation through `$.url.get(...)`

DescriptiveJS boot loads the configured URL definition, parses the browser location into `$.request.url`, creates reactive UI state in `$.ui`, and runs the URL definition tree. URL handlers typically mutate UI state, for example setting a template path:

```js
contact: {
  index: function ($) {
    $.ui.content.template = 'ui/misc/contact.tpl';
  }
}
```

This is already close to the Open M3 direction: route/address resolution drives UI state, and MVVM renders from that state.

## Open M3 Source Shape

Open M3 should describe states in its own model, then materialize to DescriptiveJS `$url_def` modules.

Possible descriptive shape:

```json
{
  "uiStates": {
    "home": {
      "path": "",
      "view": "home",
      "title": "Home"
    },
    "contact": {
      "path": "contact",
      "view": "contact",
      "title": "Contact"
    },
    "invoiceDetail": {
      "path": "invoices/:invoiceId",
      "view": "invoice.detail",
      "params": {
        "invoiceId": "number"
      }
    }
  }
}
```

Materialization can lower this into DescriptiveJS `get`, `test`, `index`, `init`, and nested `urls` declarations.

## Runtime Boundary

The Open M3 source model should not use DescriptiveJS-specific URL implementation fields as its canonical vocabulary.

Open M3 owns:

- state names
- path/deep-link shape
- params
- view/template selection intent
- title/metadata intent
- access/capability requirements
- state initialization actions

DescriptiveJS owns the v1 runtime execution:

- browser URL parsing
- URL generation
- matching nested URL definitions
- mutating `$.ui` runtime state
- lazy-loading URL modules
- coordinating with the MVVM runtime

## Needed Runtime Improvements

The DescriptiveJS URL engine is useful but needs tightening before heavier use:

1. Add or verify browser back/forward support through `popstate`.
2. Clarify lifecycle semantics for `init`, `index`, `notfound`, and `unload`.
3. Avoid route state leaking through mutable shared `this.args` where dynamic params are involved.
4. Define a cleaner params contract for dynamic states.
5. Make lazy-loaded URL module behavior predictable and diagnosable.
6. Normalize URL generation and matching from the same state declaration.
7. Support non-web navigation adapters later using the same Open M3 state model.

## Target Projection

The same Open M3 UI state can materialize differently per target:

```text
PWA/web
  /contact

Simple C++ desktop webview
  app state: contact, optional URL/hash reflection

iOS/Android webview
  app navigation state: contact, optional deep link

CLI/test/AI agent
  openm3 ui open contact
```

This keeps URLs as one projection of addressable UI state, not the source concept itself.
