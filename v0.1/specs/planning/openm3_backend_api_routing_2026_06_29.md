# Open M3 Backend API Routing

Date: 2026-06-29

Decision: UI code calls the app backend as its stable boundary. If a request must reach a remote backend, the app backend performs that proxy/forwarding step.

This keeps frontend/PWA/webview code independent from deployment topology:

```text
UI runtime
  -> app backend API
     -> app-local handler, or
     -> proxy/forward to remote backend
        -> ORM/backend runtime
```

The app backend is not exclusive with a remote backend. A single application may have both:

- app-backend-only APIs, such as local diagnostics, app capabilities, session bootstrap, PWA metadata, or lightweight UI state.
- app-backend proxy APIs, where the app backend forwards to a remote backend service.
- app-backend ORM APIs, where the app backend calls the remote-only ORM runtime behind the backend boundary.

From the UI perspective these are all app backend APIs.

## Common API Gateway

The app backend should expose a common Open M3 API gateway. For PHP materialization this can be a generated endpoint such as:

```text
api/openm3.php
```

Older or sample-specific endpoints may remain during migration, but the stable frontend contract should be route-based:

```text
UI runtime
  -> app backend gateway
     -> route registry
        -> app-local handler
        -> remote-backend proxy
        -> ORM adapter
```

The gateway is the place where Open M3 can later inject:

- authentication and privilege checks
- route allowlists
- request/response logging
- diagnostics and correlation IDs
- rate limits and abuse controls
- capability checks
- app-backend to remote-backend signing


## Unified API Route Shape

Open M3 backends use one HTTP entrypoint/router, not one PHP script per operation. Runtime URLs are descriptive route paths under `/app/api/` and are routed by the web server to a single backend entrypoint.

Canonical route families:

```text
/app/api/db/customer
/app/api/db/customers
/app/api/db/invoice
/app/api/process/place-order
```

The app configuration declares that `db/*` routes are backed by the configured ORM, optionally with remote backend path configuration. For v1 that ORM runtime is Omi Frame. `process/*` routes are process/action routes and may use the ORM internally, but they are not named as raw persistence resources.

Apache/PWA deployments route these paths with `.htaccess`:

```apache
RewriteRule ^api/?$ api/index.php [QSA,L]
RewriteRule ^api/(.*)$ api/index.php?openm3_route=$1 [QSA,L]
```

The generated `api/index.php` reads `openm3_route`, method, query string, and JSON body, then dispatches through the Open M3 backend route registry. The frontend calls `adapter.backendUrl('db/invoice')`, not `invoice.php`. The same URL shape is used whether the app backend handles the request locally or proxies it to a remote backend over normal HTTP(S).

FastCGI/`cgi-fcgi` is only a materialization/provisioning bridge for Omi sync, for example invoking `index.php?force_resync=1` and then `index.php?force_dbsync=1` through PHP-FPM without depending on a web server. Runtime app/remote backend calls use normal web requests.

## Request Envelope

The frontend should call Open M3 routes, not deployment-specific backend paths.

Example:

```json
{
  "version": 1,
  "requestId": "uuid",
  "route": "invoice.load",
  "operation": "data.query",
  "source": "Invoices",
  "selector": "Id,Number,Customer.{Id,Name},Lines.{Id,Description,Quantity,Price,Total}",
  "binds": {
    "invoiceId": 1
  }
}
```

Example response:

```json
{
  "ok": true,
  "requestId": "uuid",
  "route": "invoice.load",
  "data": {},
  "statePatch": {},
  "diagnostics": [],
  "meta": {
    "adapter": "omi-frame",
    "durationMs": 12
  }
}
```

Errors should use the same envelope shape:

```json
{
  "ok": false,
  "requestId": "uuid",
  "route": "invoice.load",
  "error": {
    "code": "access.denied",
    "message": "Access denied"
  },
  "diagnostics": []
}
```

## Selectors

Selectors are a first-class Open M3 API concept. They are not only response shaping; they may define the data projection, relation traversal, transport shape, and save/update surface.

At the declarative level, selectors should default to string form:

```json
{
  "selector": "Id,Number,Customer.{Id,Name},Lines.{Id,Description,Total}"
}
```

String selectors are the preferred authoring form because they are compact, readable, easy to log, and close to the proven Omi/H2B selector model. Materializers and runtime adapters may parse them into structured selector trees before dispatching to the backend/ORM.

Object selectors may still be accepted for generated or advanced cases, but they are not the default hand-authored form.

Selector pushdown is expected where the adapter can support it. For the Omi Frame adapter, this means forwarding the selector through the adapter so Omi can pass it into `QApi::Query`, `QMySqlStorage::ApiQuery`, `QModelQuery`, and SQL projection logic.

## Generic Data Routes

Open M3 should support generic data routes for elevated use cases such as data inspection, repair tools, migrations, and AI-agent workflows.

Examples:

```text
db.query
db.save
db.delete
db.inspect
```

These routes must be privileged, explicitly enabled, and logged. They may expose lower-level data concepts such as source names, selectors, binds, and save payloads, but only through the Open M3 gateway.

Normal application UI should prefer app-specific routes such as:

```text
invoice.load
invoice.saveDraft
customer.search
```

Both app-specific routes and elevated generic routes may use selectors.

## Capability Shape

```json
{
  "backend": {
    "kind": "remote-php",
    "mode": "remote-backend",
    "access": "remote-only",
    "uiBoundary": "app-backend",
    "remoteBackendAccess": "via-app-backend",
    "baseUrl": "./api",
    "apiRouting": {
      "uiBoundary": "app-backend",
      "defaultTarget": "app-backend",
      "remoteBackendAccess": "via-app-backend",
      "routes": {
        "invoice": {
          "path": "db/invoice",
          "target": "app-backend"
        },
        "externalPricing": {
          "path": "pricing.php",
          "target": "proxy-remote-backend",
          "remote": "primary"
        }
      }
    }
  }
}
```

`backend.baseUrl` is the app backend base URL from the UI perspective. It is not a direct remote-backend URL.

Remote backend addresses, credentials, routing secrets, and ORM boot details belong in backend/runtime configuration, not in frontend UI model files.

## PWA Testing

For local PWA tests, Apache serves the generated app and app backend at one origin:

```text
http://127.0.0.1:4183/
http://127.0.0.1:4183/api/db/invoice
```

The generated PWA adapter resolves UI API calls with `adapter.backendUrl(...)`, which joins the app backend base URL with an API path.
