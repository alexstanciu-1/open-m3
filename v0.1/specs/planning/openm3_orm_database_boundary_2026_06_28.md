# Open M3 ORM Database Boundary

Date: 2026-06-28

Rule: Open M3 application data access must go through the configured ORM adapter. For v1, the ORM runtime is Omi Frame. Open M3 materializes adapter/backend code into Omi Frame. Replacement is allowed later, but not part of current scope.

Current v1 boundary: the ORM is remote-only from the UI perspective. PWA/webview frontend code may call an Open M3 app backend API, but it must not load, link, or directly invoke Omi Frame. Omi Frame is only accessed inside the backend runtime behind generated PHP endpoints or backend action handlers.

If a remote backend is needed, the app backend proxies/forwards to it. The UI still calls the app backend boundary.

## Allowed Direct DB Access

- Database existence checks.
- Database creation/provisioning.
- Low-level diagnostics/doctor checks.

## Not Allowed Directly

- Schema creation/update.
- Runtime CRUD.
- Runtime queries.
- Backend endpoints reading/writing app data.
- Materialized UI/backend paths using hand-written SQL for app data.

## Required Flow

```text
Open M3 model -> generated Omi-compatible class model -> Omi ORM schema sync -> Omi ORM/QApi CRUD/query -> remote backend endpoint -> UI runtime
```

## Omi Frame Capability Constraint

Open M3 can describe richer model semantics than Omi Frame. The Omi adapter must only emit concepts Omi Frame can represent safely:

- class-level model properties
- scalar storage types
- app data-class properties
- Omi storage annotations

Nested Open M3 property-model mutations must not be projected into Omi Frame as if Omi supported them. Unsupported richer semantics should remain in Open M3 metadata/UI-model layers or be handled by a later Open M3 ORM adapter.

## Current Implementation

The PWA materializer emits:

- `backend/omi-frame/code_inst/model/*.class.php`
- `backend/omi-frame/code_inst/model/App.class.php`
- `backend/omi-frame/openm3_omi_adapter.php`
- `backend/omi-frame/schema-sync.php`
- `backend/omi-frame/models.manifest.json`

Generated PWA frontend code calls the configured UI backend base URL. Backend endpoints call the Omi adapter. If Omi Frame is not configured through `OPENM3_OMI_FRAME_ROOT` or `OPENM3_OMI_BOOT`, runtime CRUD fails with a diagnostic instead of falling back to raw SQL.

## API Routing Boundary

Runtime APIs are routed through one Open M3 backend entrypoint, for example `/app/api/db/customer` or `/app/api/process/place-order`. The router may call Omi Frame/QApi behind the backend boundary, but generated apps must not create one PHP file per API call.

Provisioning/materialization may use `cgi-fcgi` to invoke Omi Frame sync through PHP-FPM. Runtime app-backend to remote-backend calls remain normal HTTP(S) requests.
