# Omi Frame Grid Capability Inventory

Date: 2026-06-28

Purpose: capture the useful capabilities in the Omi Frame grid generator and runtime so Open M3 can reuse the ideas without inheriting the old coupling or implementation shape.

## Source Files Inspected

- Generator:
  - `/tmp/omi-frame-current/common/gens/Grid.php`
  - `/tmp/omi-frame-current/common/gens/GridTpls.php`
  - `/tmp/omi-frame-current/common/gens/Grid_Config_.php`
  - `/tmp/omi-frame-current/common/gens/templates/*`
- Runtime:
  - `/tmp/omi-frame-current/common/view/Grid/Grid.class.php`
  - `/tmp/omi-frame-current/common/view/Grid/Grid_Methods.php`
  - `/tmp/omi-frame-current/common/view/Grid/Grid_Security.php`
  - `/tmp/omi-frame-current/common/view/Grid/Grid.js`
  - `/tmp/omi-frame-current/common/view/Grid/Grid.url.php`
  - `/tmp/omi-frame-current/common/view/Grid/*.tpl`

## High-Level Shape

Omi Frame grid is not just a table widget. It is a generated CRUD surface over Omi model metadata:

For Open M3 terminology, Omi `Grid` should be understood as a component generator element: it derives an Open M3-like UI/control model plus runtime behavior from a data model context. It is one large generator, not the only kind of generator we should support.

- PHP generator reads model metadata, selectors, storage annotations, and per-view config.
- It emits generated grid PHP classes plus `.tpl` templates for list, bulk, form, view, and nested collection/reference fragments.
- Runtime PHP loads data through `QApi`, applies submit actions, exports/imports, and renders partial HTML fragments.
- Runtime JS manages client interactions, but mostly around server-rendered HTML partials, not a purely client-side grid data model.

The useful design pattern for Open M3 is: `data model -> component generator element + runtime contract -> Open M3 UI model -> target materialization`. The data-model and generator stages are optional; a UI model may also be authored directly.

## Generator Capabilities

### View Generation

- Generates a PHP class per grid view.
- Supports generated class inheritance, defaulting to `\Omi\View\Grid`.
- Sets per-view metadata:
  - `from`
  - `_is_reference`
  - static `FromAlias`
  - `gridHeadingText`
  - static `CONFIG`
  - static `Extra_Selectors`
- Handles multiple generated modes for the same view:
  - `list`
  - `bulk`
  - `view`
  - `form`
- Supports additional generated views discovered from model storage metadata.
- Has an incremental-friendly write path through `filePutContentsIfChanged*`.

### Template System

- Uses template families:
  - `h2b`
  - `v01-classic`
  - `v02-modern`
- Supports template overrides from the generator config folder via `~templates/<template>`.
- Uses focused template fragments for:
  - lists
  - rows
  - no-results states
  - bulk edit
  - forms
  - form tabs
  - form elements
  - scalar view/edit
  - references
  - collections
  - sections
  - search fields
  - search variants
- This matches the Open M3 materializer-template direction well.

### Selector-Driven UI

- Uses model selectors to decide which properties are present in list/form/view output.
- Can use:
  - explicit `selector:list`
  - app/model-provided list selector
  - app/model-provided form selector
  - generated list/form entity helpers
- Adds `Extra_Selectors` when a rendered UI needs extra caption/display fields not present in the base selector.
- Flattens selectors for layout planning.

### Search Generation

- Uses `QQueryAnalyzer` to inspect model listing queries.
- Generates search fields from query bind parameters.
- Supports operation metadata from query analyzer:
  - equality-style filters
  - `LIKE`
  - `IN`
  - `BETWEEN`
  - other supported Omi query opcodes
- Generates quick-search and advanced-search config structures:
  - `_QSEARCH_`
  - `_Q_SET_SEARCH_`
- Generates order-by data for sortable list headings.
- Maps data types to input types:
  - int/float/string -> text
  - time -> time
  - date -> date
  - datetime -> datetime-local
- Search template variants include:
  - intervals
  - like
  - options
  - range

### List Generation

- Generates top-level list mode.
- Generates nested collection list mode.
- Generates row templates and row rendering methods.
- Computes headings from selectors and model captions.
- Supports sortable headings.
- Supports quick search fields in headings.
- Supports no-results rendering.
- Supports list-level actions through generated markup.
- Supports list checkboxes for selection.
- Supports show-more pagination/infinite-scroll style loading.

### Bulk Edit Generation

- Generates bulk mode separately from read-only list mode.
- Allows fields to opt into bulk editing through `display.bulk` / `@bulk.property`.
- Supports generated bulk edit forms.
- Runtime supports applying selected values to selected records.

### Form/View Generation

- Generates read-only view templates.
- Generates editable form templates.
- Generates top-level form wrappers.
- Generates nested forms for expanded references/subparts.
- Supports:
  - hidden identity fields
  - default values
  - mandatory fields
  - readonly fields
  - conditional readonly
  - conditional render
  - validation metadata
  - value fixers
  - help/info text

### Layout Capabilities

- Supports tabs.
- Supports generated Main tab.
- Supports property-driven individual tabs.
- Supports custom tabs via config.
- Supports sections and sub-sections.
- Supports forced sections for nested subparts/collections.
- Supports custom groups and placeholder-based layout injection:
  - `@groups`
  - `@boxes`
  - before/after placeholders
  - tracked property content
- Supports custom popup width.

### Scalar Field Capabilities

- Text input.
- Password input.
- Textarea.
- Boolean checkbox.
- File input.
- Date/datetime fields.
- Datepicker/flatpickr support.
- Enum values.
- Set values.
- Enum captions.
- Enum styles.
- Enum display mode, including dropdown-like enum UI.
- Multi-language scalar fields.
- WYSIWYG editor for text fields.
- Placeholder, style, extra attributes.
- Per-mode CSS classes and row classes.

### Reference Field Capabilities

- Detects pure references and reference collections.
- Can render references as:
  - dropdown controls
  - read-only reference view
  - expanded subpart form/view
  - reference list view
- Supports dropdown metadata:
  - binds/filter
  - dropdown property
  - dropdown selector
  - caption selector
  - tree dropdown
  - custom load class
  - controller-backed dropdown actions
  - insert full selected data
  - view-to-load for popup controls
- Adds dropdown validation attributes.
- Can hide none option for mandatory dropdowns.
- Supports reference control actions:
  - new
  - edit
  - view

### Collection Capabilities

- Detects scalar collections and reference collections.
- Supports nested generated list/form for collection properties.
- Supports subpart collections.
- Supports checkbox collections.
- Supports one-to-many metadata.
- Supports custom query/binds/selector for checkbox collections.
- Supports avoid-duplicates metadata.
- Supports default rows.
- Supports collection row add/remove.
- Supports collection row picking from a popup list.
- Supports collection row replication across selected rows.

### Config Sources

The generator merges config from several layers:

- global config
- view config
- view-specific overrides
- model storage metadata
- inline generator config
- template override folder

Important config vocabulary observed:

- Property config:
  - `label.display`
  - `input.type`
  - `input.max`
  - `input.min`
  - `listing.link`
  - `listing.caption`
  - `listing.mobile_hide_column`
  - `checkbox.extraLabel`
  - `view.style`
  - `dropdown.action_args`
  - `misc_elem`
  - `misc_elem_logo`
  - `hidden.if`
  - `hidden.btn_view`
  - `collection.popup.edit`
  - `collection.hide.add`
  - `collection.hide.delete`
- View config:
  - `misc_elem`
  - `steps`
  - `test_prop`
  - `popup_width`
  - `list_checkboxes`
  - `show_bulk_button`
- Extra config keys used by generator:
  - `@caption`
  - `@caption_add`
  - `@caption_edit`
  - `@caption_view`
  - `@caption_list`
  - `@caption_delete`
  - `@view.checkboxes`
  - `@settings`
  - `@tabs`
  - `@sections`
  - `@subSections`
  - `@withSecurity`
  - `@list-selector`
  - `@groups`
  - `@boxes`
  - `@mandatory`
  - `@validation`
  - `@fix`
  - `@readonly`
  - `@readonly_if`
  - `@render_if`
  - `@no_render`
  - `@default`
  - `@info`
  - `@style`
  - `@attrs`
  - `@display.hideLabel`
  - `@display.placeholder`
  - `@display.individual`
  - `@display.textarea`
  - `@display.editor`
  - `@display.datepicker`
  - `@date.format`
  - `@tab`
  - `@section`
  - `@subSection`
  - `@enum.values`
  - `@enum.captions`
  - `@enum.styles`
  - `@enum.display`
  - `@set.values`
  - `@set.captions`
  - `@set.styles`
  - `@set.display`
  - `@dropdown.binds`
  - `@dropdown.property`
  - `@dropdown.selector`
  - `@dropdown.captionSelector`
  - `@dropdown.tree`
  - `@dropdown.loadClass`
  - `@dropdown.controller`
  - `@dropdown.insert_full_data`
  - `@dropdown.useControls`
  - `@coll.checkboxes`
  - `@coll.checkboxCustomQuery`
  - `@coll.checkboxBinds`
  - `@coll.checkboxSelector`
  - `@coll.avoidDuplicates`
  - `@coll.hasDefaultRow`

## Runtime PHP Capabilities

### Grid Modes

Runtime recognizes these grid actions/modes:

- `list`
- `add`
- `edit`
- `merge`
- `view`
- `delete`
- `bulk`

`setupGrid()` chooses render method by mode:

- `add`, `edit`, `merge` -> form
- `view`, `delete` -> view
- `bulk` -> bulk
- `list` -> list

### Data Loading

- Loads single-record modes with `QApi::QueryById`.
- Loads list/bulk modes with `QApi::Query`.
- Uses mode-specific selectors.
- Applies search binds and `LIMIT`.
- Parses URL query params into `grid_params`.
- Supports default list pagination through `rowsOnPage`.

### Submit/Mutation

- Converts array data to model objects.
- Supports:
  - add -> `QApi::Merge`
  - edit -> `QApi::Merge`
  - merge -> `QApi::Merge`
  - replace -> `QApi::Replace`
  - bulk -> `QApi::Merge`
  - delete -> `QApi::DeleteById` or `QApi::Delete`
- Handles submitted files.
- Extracts `_json_` misc payloads and merges them into submitted arrays.
- Supports stay-on-page / redirect-after-save behavior.

### API-Enabled Runtime Methods

- `RenderPopupForm`
- `Render_Method`
- `FormSubmit`
- `GetListData`
- `DeleteItem`
- `GetImportForm`
- `ImportCSVFile`
- `GetQSSearchData`
- `GetSearchData`
- `ProvisioningSync`
- `DropdownPopupFormSubmit`
- `RenderListData`
- `RenderViewPopup`
- `DeleteItemFromList`
- `Multi_Delete`
- `Bulk_Set_Values`

### Partial Rendering

- Renders list rows from server for quick search.
- Renders list rows from server for show-more.
- Renders add-row HTML for collections.
- Renders popup forms/views/lists.
- Returns HTML snippets to JS for DOM replacement/insertion.

### Export

- PDF export.
- PDF test route.
- Excel export.
- CSV export.
- CSV item export.
- Export limit config:
  - default all: 10000
  - CSV: 100000
- Export permission hooks:
  - `export`
  - `export_pdf`
  - `export_excel`
  - `export_csv`

### Import

- CSV import can be enabled with `can_import_from_csv`.
- Runtime can render an import form.
- Runtime can process uploaded CSV through an import view/control.

### Security Hooks

- Per-action permission hooks:
  - `allowAdd`
  - `allowView`
  - `allowEdit`
  - `allowDelete`
- URL-level security checks can use `static::$_USE_SECURITY_FILTERS`.
- Permission checks use current user and `static::$FromAlias`.
- Property render/readonly conditions also use `q_security_new(...)`.

## Runtime JavaScript Capabilities

### Initialization

- Initializes defaults and changed-field tracking.
- Initializes date pickers.
- Initializes checkbox collections.
- Initializes multi-language widgets.
- Initializes WYSIWYG editors.
- Restores selected tab from hash/query params.
- Adds debounced scroll handler for lazy list loading.

### Form Data Collection

- Serializes form inputs into flat PHP-style field names.
- Can convert PHP-style names into nested objects.
- Tracks changed fields by moving `name-x` to `name`.
- Includes unchecked changed checkboxes as `0`.
- Supports file payload markers for API upload.
- Supports dropdown full-data submission.
- Supports popup property identity data.

### Submit Flow

- Supports normal post submit.
- Supports AJAX submit through `omi.api`.
- Calls server method `<GridClass>::FormSubmit`.
- Prevents duplicate submit while one is running.
- Runs child-control hooks:
  - `beforeGridSubmit`
  - `beforeCollectSubmitData`
- Runs grid hooks:
  - `beforeSave`
  - `afterSave`
- Supports callbacks for success/error.
- Supports loader overlay.
- Redirects after save, stays on page, reloads, or does nothing based on server response.

### Search Flow

- Quick search:
  - debounced
  - collects `.js-search-field` and `.js-oby-field`
  - calls `GetQSSearchData`
  - replaces rows only
  - updates URL with `history.pushState`
  - updates show-more visibility
- Advanced search:
  - collects search form data
  - calls `GetSearchData`
  - replaces main grid body
  - updates URL
- Keeps quick-search fields and advanced-search fields in sync.
- Sort headings update hidden order fields and trigger quick search.

### Validation

- Mandatory-field validation.
- Custom `q-valid` JavaScript validation expressions.
- Custom `q-fix` JavaScript value fixers.
- Shows validation blocks.
- Focuses invalid field.
- Switches to the tab containing the invalid field.
- Handles dropdown mandatory validation.

### Field Widgets

- Date picker and flatpickr integration.
- Trumbowyg WYSIWYG integration.
- Legacy WYSIWYG integration through `bwTextarea`.
- File name display.
- Image preview from selected file inputs.
- Multiple image uploader that maps files into newly-added collection rows.
- Multi-language scalar widget:
  - parses JSON value
  - supports legacy plain string as default language
  - add/remove language rows
  - language selector per row
  - syncs hidden JSON storage
  - can use WYSIWYG per language

### Popups

- Builds modal or sidebar popup containers.
- Renders server-provided popup HTML.
- Supports popup width override from rendered content.
- Supports popup lifecycle hooks:
  - `beforePopupAdd`
  - `afterPopupAdd`
  - `beforePopupEdit`
  - `afterPopupEdit`
  - `beforePopupSave`
  - `afterPopupSave`
  - `onPopupSetup`
- Supports popup add/edit/view/list for reference controls.
- Supports dropdown popup submit and then updates selected dropdown value.
- Supports popup property editing and identity propagation back to host form.

### Collections

- Add collection rows by requesting server-rendered row HTML.
- Remove rows by adding transform-delete hidden fields or removing unsaved rows.
- Show more collection/list rows by requesting server-rendered row HTML.
- Scroll-triggered show-more when near bottom.
- Checkbox collections:
  - toggle all
  - shift-click range selection
  - mark selected/unselected hidden identity fields
- Replicate changed values across selected collection rows.
- Pick elements from a popup list and insert collection rows.
- Avoid duplicate dropdown selections in a collection through event hooks.

### Bulk Actions

- Collect selected row data.
- Delete selected records through `Multi_Delete`.
- Open generated popup form for set values.
- Apply selected values to selected records through `Bulk_Set_Values`.

### Exports/Imports

- Appends current URL search binds to export links.
- Opens CSV import popup.
- Connects import popup back to main grid.

### Generic JS Action Hook

- `.js-click` with `data-js-action` dispatches to `js_<action>()`.
- Arguments can contain `@form:<input-name>` references that are resolved from the current form.
- Existing built-in actions include:
  - `with-selected-delete`
  - `with-selected-set-values`
  - `pick-elements`
  - `collection-chk-toggle`

## URL/Routing Capabilities

- Parses query string manually to preserve nested parameter names.
- Routes export URLs:
  - `/export/pdf`
  - `/export/pdf-test`
  - `/export/excel`
  - `/export/csv`
  - `/export/csv/<id>`
- Routes grid mode URLs:
  - `/list`
  - `/bulk`
  - `/add`
  - `/edit/<id>`
  - `/view/<id>`
  - `/delete/<id>`
- Runs setup after route resolution.
- Processes submit data before setup when request contains `__submitted`.

## What Transfers Well To Open M3

### Strong Candidates

- Template-based materialization for grid/list/form fragments.
- Mode vocabulary: list/add/edit/view/delete/bulk.
- Selector-driven list/form/view generation.
- Generated search model from query/filter description.
- Declarative property flags:
  - label
  - visibility
  - readonly
  - render-if
  - required
  - validation
  - default
  - widget type
  - enum/set options
  - reference dropdown metadata
  - collection metadata
- Form layout concepts:
  - tabs
  - sections
  - sub-sections
  - custom layout boxes/groups
- Partial-render action model:
  - render rows
  - render popup
  - render collection row
  - submit form
  - search
  - export/import
- Runtime event names as inspiration for lifecycle hooks.
- Incremental generation by writing only changed files.

### Use With Caution

- Server-rendered HTML partials are useful for PHP/Omi adapter compatibility, but Open M3 should not force that model on PWA/native-webview targets.
- JS validation through raw expressions is powerful but risky; Open M3 should prefer named validators or declarative validator objects.
- `name` / `name-x` changed-field tracking is clever but DOM-specific; Open M3 should expose changed-field semantics in runtime state and let adapters decide how to encode submits.
- Query analyzer driven search is powerful, but Open M3 should represent filters explicitly in description where possible.
- The runtime uses broad jQuery conventions; Open M3 should express behaviors declaratively and compile to modern adapter code.

## Proposed Open M3 Capability Groups

For our own descriptive UI vocabulary, the Omi grid capabilities suggest these groups:

- `dataSource`
  - model
  - endpoint/action
  - selector
  - filters
  - sort
  - pagination
- `grid`
  - columns
  - rows
  - actions
  - selection
  - quickSearch
  - advancedSearch
  - exports
  - imports
- `form`
  - fields
  - sections
  - tabs
  - validation
  - defaults
  - readonly/render conditions
  - submit behavior
- `field`
  - scalar/reference/collection
  - widget
  - caption
  - placeholder
  - options
  - binds
  - style classes
- `reference`
  - dropdown
  - popup add/edit/view/list
  - caption selector
  - filters/binds
  - full-data behavior
- `collection`
  - inline rows
  - add/remove
  - picker popup
  - default rows
  - selection
  - duplicate policy
- `runtime`
  - actions
  - lifecycle events
  - partial rendering
  - MVVM state patches
  - adapter calls
- `security`
  - action permissions
  - property permissions
  - readonly/render policies

## First Practical Open M3 Target

For the invoice sample, the first useful subset is:

- grid list over `Invoice`
- columns from selector
- quick search by invoice number/customer/status
- row selection
- row action: view/edit
- form view/edit for invoice header
- nested collection editor for invoice lines
- scalar widgets: text, number, date, enum
- calculated totals as MVVM/runtime state
- PWA adapter first
- Omi/PHP backend adapter for persistence

This gives us a real db-to-ui flow while keeping the first grid materializer small enough to test quickly.
