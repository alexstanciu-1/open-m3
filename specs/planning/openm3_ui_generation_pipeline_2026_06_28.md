# Open M3 UI Generation Pipeline

Date: 2026-06-28

Purpose: define how Open M3 UI models can be produced, whether by hand-authored description or by model-driven component generators.

## Core Concept

Open M3 UI is description-driven. A UI model can be authored directly, or it can be generated from a data model through reusable component generator elements.

The full pipeline is:

```text
data model -> component generator element + runtime contract -> Open M3 UI model -> target materialization
```

The first two stages are optional. This is valid:

```text
Open M3 UI model -> target materialization
```

This matters because some apps/screens will be designed directly as UI, while others should be derived from domain/data models. Both paths must coexist.

## Component Generator Element

A component generator element is a reusable generator that derives UI structure, bindings, actions, and behavior from a model context and a runtime contract.

In Omi Frame, the main component generator is `Grid`. It is complex and includes many sub-concepts:

- data source
- list/table
- form
- read-only view
- search/filtering
- sorting
- pagination/show-more
- actions
- references/dropdowns
- collections
- popups
- exports/imports
- runtime PHP/JS behavior

Open M3 should generalize this idea. `grid` is one component generator, not the only one.

Potential component generator elements:

- `grid`
- `table`
- `form`
- `field`
- `dropdown`
- `multiSelect`
- `filterBar`
- `searchBox`
- `pagination`
- `collectionEditor`
- `referencePicker`
- `actionButton`
- `tabs`
- `detailPanel`
- `summaryCard`

Some are standalone generators. Some are sub-generators used by a larger generator such as `grid`.

## Runtime Contract

The generator element should not only emit visual shape. It also needs a runtime contract:

- state required by the component
- actions exposed by the component
- events emitted by the component
- adapter calls needed by the component
- data loading and mutation behavior
- validation behavior
- capabilities required from the target/runtime/backend

This runtime contract becomes part of the normalized Open M3 UI model so target materializers do not need to rediscover behavior from raw data-model metadata.

## Open M3 UI Model

The Open M3 UI model is the canonical materializer input. It can be:

- hand-authored directly
- generated from data model + component generator elements
- generated and then patched/overridden by app-specific UI model overlays

The UI model should describe intent and behavior, not target-specific output markup. Target materializers are responsible for rendering that UI model to PWA, Simple C++ webview hosts, and later native UI declarations where applicable.

MVVM declarations are part of the UI model core, not a nested `mvvm` namespace. Fields such as `text`, `model`, `show`, `if`, `each`, `class`, `style`, and `on` are canonical Open M3 UI node fields. For DescriptiveJS v1 they materialize to `q-text`, `q-model`, `q-show`, `q-if`, `q-each`, `:class`, `:style`, and event/action wiring. See `openm3_ui_mvvm_core_model_2026_06_29.md`.

## Example

Invoice grid generated from a data model:

```text
Invoice data model
  -> grid generator
      -> table generator
      -> filterBar generator
      -> form generator
      -> collectionEditor generator for InvoiceItems
      -> action generators for view/edit/save
      -> runtime contract for load/search/save
  -> Open M3 UI model
  -> PWA materialization
```

Hand-authored screen without model generation:

```text
src/ui/dashboard.json
  -> Open M3 UI model
  -> PWA/webview materialization
```

## Design Rule

Do not force all UI to be generated from data models. Data-model-driven generation is a productivity layer, not a requirement. The canonical artifact is the Open M3 UI model.

## Relationship To Omi Frame

Omi Frame proved the value of a powerful component generator through `Grid`, but it bundled the data model, backend config, template generation, runtime behavior, and patches tightly together.

Open M3 should preserve the proven value while separating the layers:

- data model describes domain/data
- component generator derives reusable UI intent from that model
- runtime contract describes behavior
- Open M3 UI model normalizes the result
- target materializers render to PWA/webview/native targets
