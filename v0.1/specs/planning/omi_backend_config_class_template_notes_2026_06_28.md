# Omi Backend Config, Class, and Template System Notes

Date: 2026-06-28

Purpose: record the Omi Frame pieces that complement the grid generator: backend config, generated backend view classes, class patching, template patching, URL compilation, resources, and runtime control composition.

## Files Inspected

- `/tmp/omi-frame-current/dev-kit/index.php`
- `/tmp/omi-frame-current/dev-kit/~backend_config/@Global.php`
- `/tmp/omi-frame-current/dev-kit/~backend_config/Projects.php`
- `/tmp/omi-frame-current/src/useful/code/QCodeSync2.php`
- `/tmp/omi-frame-current/common-app/controller/Controller.class.php`
- `/tmp/omi-frame-current/common-app/view/backend/*`
- `/tmp/omi-frame-current/src/view/QWebControl.class.php`
- `/tmp/omi-frame-current/src/view/QViewBase.class.php`

## Boot-Time Wiring

The dev-kit boot config defines the backend generation environment:

- `Q_GENERATED_VIEW_FOLDER_TAG = backend`
- `Q_GENERATED_VIEW_FOLDER = ~includes/generated-ui/`
- `QGEN_SaveDirBase = Q_GENERATED_VIEW_FOLDER`
- `QGEN_ConfigDirBase = ~backend_config/`
- `Q_Gen_Namespace = Omi\App\View`
- `Q_DATA_CLASS = Omi\App`
- `QGEN_Templates_Path = ../common/gens/templates/`
- `Q_GENERATE_GRID_BOXES_BY_DEFAULT = true`
- `Q_MODEL_SUBPART_IS_DEFAULT = true`
- `Q_RUN_CODE_NEW_AS_TRAITS = true`

It then registers watch folders/layers:

- common generators
- common app models
- dev-kit model/classes
- generated backend view folder
- common views
- common app controllers/views
- dev-kit views
- local code

The important point is that generation is layer-aware. Omi does not just include files directly; it watches layers, computes class composition, generates traits/classes, and then autoloads the compiled result.

## Backend Config Layer

`~backend_config` is a PHP config layer read by the grid generator. The dev-kit examples are minimal:

- `@Global.php` is present as global config.
- `Projects.php` defines `$__CONF` with property overrides such as `@info`, `@readonly`, `@getter`, `@html`.

The grid generator uses this config via `gen_config` and loads:

- `@Global.php`
- `<view>.php`
- `<first_view>@<view>.php`

This means Omi has a middle override layer between model metadata and generated UI. That is directly relevant to Open M3's proposed `data-model -> ui-model -> materialization` pipeline.

## Sync And Generation Flow

`QCodeSync2` does a two-stage flow when `Q_RUN_CODE_NEW_AS_TRAITS` is enabled:

1. Temporarily removes generated backend view folders from the watch set.
2. Syncs model/code layers first.
3. Determines whether generation is needed:
   - full sync
   - model changed or added
   - model removed files
   - backend config changes
4. Iterates properties on `Q_DATA_CLASS`.
5. Skips scalar/non-instantiable properties.
6. Generates grids for app properties and declared storage views.
7. Scans generated backend folder for changes.
8. Runs a second sync pass over generated view files.
9. Compiles classes/templates/resources/URLs into generated traits/classes.

This is close to the flow we want, but Open M3 should make it explicit and target-neutral:

`source changes -> derive ui-model -> materialize target files -> compile/package target runtime`

## Incremental Behavior

Omi supports incremental sync through file mtimes and cached encrypted/gzipped hashes. Full sync is used for explicit resync and upgrade scenarios. The backend generation stage may still trigger broadly when models or backend config changed.

Relevant behavior:

- Full sync clears hash state.
- Incremental sync compares mtimes and cached content.
- Removed files are tracked and can force generated cleanup.
- Dependencies are tracked for template inheritance/patching.
- Generated files are written only when content changes.

Open M3 should keep this idea but make the invalidation rules explicit:

- default incremental by source mtime/content hash
- full only on deleted file, corrupt/missing state, previous failed sync, explicit force, or materializer/schema version change

## Logical Class Composition

Omi treats multiple physical files as one logical class/control:

- `Class.php` -> PHP class or patch class
- `Class.tpl` -> default template, compiled to render method
- `Class.form.tpl`, `Class.listItem.tpl`, etc. -> tagged render methods
- `Class.url.php` -> URL controller XML, compiled to URL trait
- `Class.js` / `Class.css` -> resources attached to the compiled view class

File naming determines tags:

- `.tpl` becomes `tpl@<tag>`.
- `.url.php` becomes `url`.
- `.js` / `.css` become `res@js` / `res@css`.
- PHP patch classes can use `@class.name` to target a final class name different from the physical class name.

Generated classes are composed with traits:

- `<Class>_GenModel_`
- `<Class>_GenView_`
- `<Class>_GenUrl_`

Then the final generated class uses these traits and extends the selected base/patch class.

## Template Compilation

Templates are compiled into render methods:

- `Class.tpl` -> `renderTpl()` or default render method depending tag handling
- `Class.form.tpl` -> `renderForm()`
- `Class.listInner.tpl` -> `renderListInner()`
- `Class.listItem.tpl` -> `renderListItem()`
- etc.

If no explicit `q-args` is present, grid-like render methods default to:

`$settings = null, $data = null, $bind_params = null, $grid_mode = null, $id = null, $vars_path = '', $_qengine_args = null`

The generated render method:

- restores saved render args when called without args
- calls `includeJsClass()`
- includes the compiled `.ztpl...gen.php` file

Resources from parent classes are collected and exposed through `_get_Tpl_Compiled_Res()`.

## Template Patching

Backend view overrides can patch generated templates. Example: `common-app/view/backend/Users/Users.form.tpl` contains:

- `<qParent>` to patch the parent/generated template
- `<qWrap q="selector">` to wrap matched nodes
- `<qReplace q="selector">` to replace matched nodes
- `<qAppend q="selector">` to append into matched nodes

`QCodeSync2::compile_xml_file()` finds the parent file to patch and calls `inheritFrom(...)` on parsed XML/template tokens. Dependencies are recorded so parent changes can invalidate dependent patch templates.

This is a major design lesson: Omi allows local app-specific template customization without forking the generator template itself.

For Open M3, this maps to two separate extension mechanisms:

- target template overrides, for materializer authors
- ui-model or view patch overlays, for app authors

## Backend View Patches

Backend view classes under `common-app/view/backend` show app-level behavior patches:

- PHP class patch extends generated backend class, e.g. `Users_mods_view_ extends Users_backend_`.
- Can override behavior such as `stay_on_page_after_save()` and `doSubmitData()`.
- Can add local JS/CSS resources.
- Can replace specific generated template fragments.

This is useful, but Open M3 should prefer declarative action hooks first and code hooks second.

## URL Compilation

`.url.php` files are parsed as XML-like URL controllers and compiled into `<Class>_GenUrl_` traits. If a class has URL support, generated setup can make it implement `QIUrlController`.

The grid runtime uses URL files for:

- mode routing
- export routes
- ID routes
- submit handling during load/unload

Open M3 should keep URL/routing as a materialized target concern, driven by route/action description in the UI model.

## Runtime Control Base

`QWebControl` extends `QViewBase` and provides:

- `renderMethod`
- `changed`
- parent/children control structure through `QViewBase`
- JS/CSS include registries
- JS class mapping
- render args support

This is Omi's server-side component model. For Open M3, equivalent concepts should live in the runtime contract:

- component/control identity
- render function or template binding
- resources
- children
- actions
- adapter-specific render/update mechanism

## Main Architectural Takeaway

Omi has several implicit layers:

1. data model metadata and storage annotations
2. app data-class properties and storage views
3. backend config overrides
4. generator config resolution
5. generated grid PHP classes and templates
6. backend view class/template patches
7. compiled traits/classes/resources/URLs
8. runtime PHP/JS behavior

For Open M3 we should make the middle explicit:

`data model -> component generator element + runtime contract -> Open M3 UI model -> target materialization`

That gives us the same flexibility as Omi, but with a cleaner boundary:

- data model remains persistence/domain oriented
- component generator elements derive reusable UI intent from model context when needed
- runtime contract captures actions, events, bindings, state, and adapter requirements
- Open M3 UI model captures field/control/action/layout semantics
- app view patches modify UI model or view model, not generated HTML where possible
- materializer templates are target-specific
- runtime adapters implement behavior for PWA, webview, native, and Omi/PHP backend

The first two stages are optional. A directly authored Open M3 UI model can be materialized without a data-model-driven generator pass.

## Implications For The New Generator

The new generator should support:

- a normalized UI model artifact, either authored directly or generated from data model + component generator elements + UI overrides
- per-target template families
- app-level template overrides
- app-level UI model patches
- deterministic merge order, last-one-wins for now
- incremental materialization with explicit invalidation rules
- resource colocation per logical component
- optional target-specific code hooks
- clear separation between generated artifacts and source descriptions

This preserves the strongest Omi ideas while avoiding the old implicit coupling.
