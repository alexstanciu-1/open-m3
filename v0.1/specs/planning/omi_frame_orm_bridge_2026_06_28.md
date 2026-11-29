# Omi Frame ORM Bridge Direction - 2026-06-28

## Decision

For v1, the ORM runtime is Omi Frame. Open M3 materializes adapter/backend code into Omi Frame. Replacement is allowed later, but not part of current scope.

The important boundary is that Omi Frame is an adapter/runtime dependency, not the descriptive source of truth.

The ORM is remote-only from the UI perspective. PWA/webview frontend code talks to an Open M3 UI backend API. Only that backend runtime may boot or call Omi Frame.

Open M3 remains responsible for:

- app description
- model description
- UI description
- process description
- materialization planning
- target/runtime capability declarations
- future Open M3 ORM model semantics

Omi Frame provides for v1:

- PHP model runtime classes
- SQL storage/runtime behavior
- query execution
- storage synchronization
- model persistence operations
- compatibility reference behavior for the future Open M3 ORM

## Integration Shape

The Open M3 app should declare backend/runtime persistence capability, not import Omi Frame implicitly.

Example direction:

```json
{
  "backend": {
    "kind": "remote-php",
    "mode": "remote-backend",
    "access": "remote-only",
    "orm": {
      "adapter": "omi-frame",
      "access": "remote-only",
      "remoteOnly": true,
      "version": "pinned-ref",
      "mode": "v1-runtime"
    }
  }
}
```

Generated PHP backend artifacts should go under `.generated/build/<target>/backend`. For the Omi Frame bridge, those artifacts include Omi-compatible PHP model classes generated from Open M3 model definitions.

```text
Open M3 model description
  -> Omi-compatible PHP model classes
  -> Omi Frame boot project loads generated model folder
  -> Omi Frame sync/query/storage runtime
  -> Open M3 backend endpoints call through adapter contracts
  -> UI runtime consumes stable backend data/action contracts
```

The frontend should see stable Open M3 action/data contracts. It should not know about `QModel`, `QModelQuery`, `QMySqlStorage`, PHP class names, or Omi Frame runtime internals.

Selectors are an Open M3 API concept, not an Omi leak. The preferred declarative selector form is a compact string such as `Id,Number,Customer.{Id,Name}`. The Omi adapter may translate/pass that selector into Omi Frame so it can reach `QApi::Query`, `QMySqlStorage::ApiQuery`, `QModelQuery`, and SQL projection logic.

Open M3 may also expose generic data routes such as `db.query`, `db.save`, or `db.inspect` for elevated/admin/AI-agent workflows. These routes must pass through the Open M3 app backend gateway, be explicitly enabled, and be logged. Normal UI flows should use app-specific routes such as `invoice.load` or `customer.search`.

## Sync Strategy

Omi Frame's existing sync path is designed around incremental updates, and Open M3 should preserve that behavior. Full sync must not be the default.

For generated Open M3 model files, the materializer should avoid rewriting unchanged PHP files where possible. It should compare content first and only update the file when content actually changed, so mtimes remain meaningful and Omi Frame can stay incremental.

Full sync should be used only when a deleted file, missing generated state, or sync error requires it.

## Boundary Rules

1. Open M3 descriptions should not be written in Omi Frame PHP syntax.
2. Omi Frame-specific generated code is allowed under `.generated/`.
3. Runtime CRUD/query paths go through the generated Open M3 Omi adapter.
4. Direct DB access is allowed only for provisioning/existence checks/diagnostics.
5. Schema creation/update belongs to the ORM runtime.
6. Pin the Omi Frame source/ref once CI uses it.
