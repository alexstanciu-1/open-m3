# Descriptive Materializer Component Strategy

Date: 2026-06-27

Updated: 2026-07-02

Purpose: define how materializer components are organized so the same descriptive UI can emit PWA and native webview targets without duplicating whole target trees.

## Direction

Materialization is component-graph based.

There is no top-level `templates/web_app_basic` family. The reusable materialization graph is rooted at:

```text
materializers/materialization.json
materializers/components/**
```

Template expansion is still used, but templates are recognized by file extension and live inside component `files/` folders. Component manifests decide when those files participate in a target.

Targets are compatibility metadata and selectors, not primary folders. This keeps the source description stable while allowing one component graph to emit multiple targets:

```text
src/ui/main/ui.json
  -> materializers/components/**
  -> .generated/build/pwa/app
  -> .generated/build/webview-win/app + host
  -> .generated/build/webview-mac/app + host
  -> .generated/build/webview-linux/app + host
  -> .generated/build/webview-ios/app + host
  -> .generated/build/webview-android/app + host
```

## Canonical First Targets

Use explicit UI materialization target names:

```text
pwa
webview-win
webview-mac
webview-linux
webview-ios
webview-android
```

These names describe the generated frontend/host shape. CI runner names and platform package names may use aliases such as `windows`, `macos`, `linux`, `ios`, and `android`, but the materializer target should stay explicit.

## Component Folder Shape

Folders are grouped by role first, then by solution or OS only when the files actually diverge.

Current preferred shape:

```text
materializers/
  materialize.php
  materialization.json
  components/
    app/
      base/
        component.json
        files/...
      pwa/
        component.json
        files/...
      webview/
        component.json
        files/...

    ui/
      base/
        app/
          component.json
          files/...
        runtime-descriptivejs/
          component.json
          files/...

    backend/
      processes/
        component.json
        files/...

    host/
      webview/
        simplecpp/
          common/
            component.json
            files/...
          win-linux/
            component.json
            files/...
          mac/
            component.json
            files/...
          ios-android/
            component.json
            files/...
        android/
          component.json
          files/...
        ios/
          component.json
          files/...
```

`ui/base/` is a grouping namespace for base UI components, not a single component. Leaf folders such as `ui/base/app` and `ui/base/runtime-descriptivejs` are the actual components.

## Materialization Manifest

The root materialization graph has a manifest:

```json
{
  "name": "base",
  "version": 1,
  "targets": [
    "pwa",
    "webview-win",
    "webview-mac",
    "webview-linux",
    "webview-ios",
    "webview-android"
  ],
  "defaultTarget": "pwa",
  "runtime": "descriptivejs-v1",
  "description": "Base Open M3 materialization graph for PWA and Simple C++ webview targets."
}
```

The materializer validates that the requested target is listed in `targets`.

## Component Manifest

Each leaf component has a `component.json`:

```json
{
  "name": "ui.base.app",
  "layer": "ui",
  "order": 20,
  "targets": ["pwa", "webview-any"],
  "files": "files",
  "pathMappings": {
    "./": "app/ui/main/"
  },
  "requires": ["ui.base.runtime-descriptivejs"],
  "provides": ["ui.ir", "ui.manifest", "ui.component"]
}
```

Rules:

- `name` is globally unique inside the selected graph.
- `targets` uses the materializer target selector syntax.
- `files` points to one or more folders relative to the component folder.
- `pathMappings` maps paths inside `files/` to generated output folders.
- `requires` names other selected components.
- `provides` names capabilities for diagnostics and future graph validation.
- `order` controls layer order; later layers can overwrite earlier output paths.

## Path Mappings

Component source folders should be local to the component, not mirrors of the deploy tree.

Example:

```text
materializers/components/ui/base/menu/
  component.json
  files/
    menu.css.tpl
    menu.js.tpl
```

```json
{
  "files": "files",
  "pathMappings": {
    "./": "app/ui/main/"
  }
}
```

This writes:

```text
.generated/build/{target}/app/ui/main/menu.css
.generated/build/{target}/app/ui/main/menu.js
```

Rules:

- mapping keys are source prefixes relative to the component `files` folder.
- mapping values are output prefixes relative to the target build folder.
- `./` means the component `files` root.
- longest matching source prefix wins.
- if omitted, the materializer behaves as if `{"./": "./"}` was declared.

This keeps components readable while still allowing multi-root components:

```json
{
  "pathMappings": {
    "client/": "app/ui/main/",
    "server/": "backend/processes/"
  }
}
```

## v1 Runtime Decision

For v1, DescriptiveJS is the MVVM runtime. Open M3 materializes into it. Replacement is allowed later, but not part of current scope.

Components may include Open M3 adapters, manifests, generated process helpers, and target packaging, but they should not imply that Open M3 is rebuilding the DescriptiveJS MVVM engine for v1.

## Target Selector Syntax

The first selector syntax stays small:

```text
pwa                    exact target
webview-any            target family
pwa+webview-any        union of selectors
webview-win+webview-linux
*                      all targets
```

Rules:

- `+` means union.
- `*` matches all targets.
- `*-any` target families are resolved by the materializer.
- exact target selectors are more specific than wildcard selectors.
- if multiple layers write the same file, the last matching layer wins for now.
- overwritten files must be recorded in diagnostics and the artifact manifest.

## Resolution

For a target, build the artifact plan from layers:

```text
1. built-in components from materializers/components/**
2. app/source components from src/materializers/components/**
3. explicit app materialization config later
```

Example for `pwa` in `samples/invoice_project`:

```text
materializers/components/app/base/files/**
materializers/components/ui/base/runtime-descriptivejs/files/**
materializers/components/ui/base/app/files/**
materializers/components/ui/base/menu/files/**
materializers/components/backend/processes/files/**
materializers/components/app/pwa/files/**
samples/invoice_project/src/materializers/components/ui/base/app-invoice/files/**
samples/invoice_project/src/materializers/components/app/pwa-invoice/files/**
```

The app component should be able to replace one generated file without copying the whole component tree.

## App-Level Overrides

Apps and samples may override output by adding local components:

```text
samples/invoice_project/
  src/
    materializers/
      components/
        ui/base/app-invoice/
          component.json
          files/styles.css.tpl
        app/pwa-invoice/
          component.json
          files/index.php.tpl
```

The local component is selected by target and layered after built-in components.

## Generated Output

For `pwa`:

```text
.generated/build/pwa/app/
  index.html
  manifest.webmanifest
  service-worker.js
  ui/main/ui.ir.json
  ui/main/component.js
  ui/main/styles.css
  runtime/descriptivejs/runtime.js
  runtime/adapters/pwa.js
```

For webview targets:

```text
.generated/build/webview-win/
  host/
    main.phs
    prism.json
  app/
    index.html
    webview-bridge.js
    ui/main/ui.ir.json
    ui/main/component.js
    ui/main/styles.css
    runtime/descriptivejs/runtime.js
    runtime/adapters/simplecpp-webview.js
```

The `app/` folder should be loadable by Simple C++ with:

```php
webview_load_app($view, "app")
```

## CI Smoke Goal

The validation path should regenerate and verify the invoice sample for the active targets:

1. run the materializer for the target
2. confirm output folder exists
3. confirm the target emits an app folder with `index.html`
4. validate JSON manifests
5. confirm artifact manifest records materialization, target, component layers, source files, overwritten files, and generated files
6. launch/render the PWA output and capture a screenshot artifact

Native webview compilation is a separate CI capability check and should not be required for local materializer development.

## Locked First Implementation Decisions

1. Template files use `*.tpl`.
2. Component conflicts use last matching layer wins for now.
3. Overwritten files are recorded in diagnostics and the artifact manifest.
4. App-level overrides live under `src/materializers/components/`.
5. The invoice sample is the canonical active sample during the current descriptive-programming pass.
