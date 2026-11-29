# Open M3 End-To-End Flow: Place Order, Confirm, Invoice

Date: 2026-06-28

Purpose: define a concrete process-oriented flow that exercises the Open M3 description, materialization, runtime, UI, process, ORM-adapter, diagnostics, and scheduling pieces currently in place.

## Flow Summary

```text
place order -> wait for confirmation -> confirm order -> issue invoice
```

This flow is represented in `samples/order_to_invoice`.

## Description Layer

The sample uses peer descriptions:

- app description: `app.dp.json`
- capabilities: `app.capabilities.json`
- data model: `Customer`, `Product`, `Order`, `OrderItem`, `Invoice`
- process model: `commerce.order_to_invoice`
- scheduled process model: `commerce.invoice_followup`
- UI model: `src/ui/main/ui.json`
- sample PWA action runtime: app-specific `component.js.tpl` overlay

The process is the design lens for the sample, but it does not own the model or UI descriptions.

## Order Process Shape

`commerce.order_to_invoice` has three explicit steps:

1. `placeOrder`
   - included from `steps/place_order.json`
   - runs action `order.place`
   - updates order state to `placed`

2. `confirmOrder`
   - included from `steps/confirm_order.json`
   - registers wait `order.confirm`
   - on resume, runs action `order.confirm`
   - updates order state to `confirmed`

3. `issueInvoice`
   - included from `steps/issue_invoice.json`
   - runs action `invoice.issue`
   - creates/updates issued invoice state

The materializer lowers included process fragments into the generated process manifest while preserving `includedFrom` markers for diagnostics.

## Runtime Behavior

For PWA:

- the generated JavaScript process runtime loads `app/processes/process.manifest.js`
- the UI starts the flow with `flow.startOrder`
- the PWA first calls `api/order-flow.php` so the PHP process runtime and ORM adapter can own backend execution
- if the backend/Omi environment is not configured, the PWA falls back to local JavaScript process execution for demonstration
- local execution runs until `confirmOrder` enters a wait
- the UI resumes the wait with `flow.confirmOrder`
- the process continues through invoice issue and finishes

For backend PHP:

- the materializer emits `backend/processes/process_runtime.php`
- the same lowered process manifest is emitted as `backend/processes/process.manifest.json`
- `api/order-flow.php` starts/resumes `commerce.order_to_invoice` through the PHP process runtime
- backend action handlers perform CRUD only through the generated Omi Frame adapter

For Simple C++:

- this remains a later runtime target after the JS/PHP process contract stabilizes

## ORM Boundary

The sample defines models so materialization emits Omi Frame model artifacts. Runtime CRUD should go through the ORM adapter. The generated `api/order-flow.php` endpoint calls the PHP process runtime and uses the generated Omi adapter for `order.place`, `order.confirm`, and `invoice.issue`.

When Omi Frame is not configured, the endpoint returns a clear diagnostic and the PWA falls back to local JavaScript process execution so the UI flow remains testable.

## Scheduling Extension

The sample also defines `commerce.invoice_followup` to exercise scheduled process suspension.

```text
invoice issued -> schedule follow-up -> external scheduler/CLI/host resumes when due -> run follow-up action
```

The scheduled process has two steps:

1. `waitUntilDue`
   - included from `steps/wait_until_due.json`
   - registers a `schedule` with `delaySeconds`
   - leaves the process instance in `scheduled` status

2. `runFollowup`
   - included from `steps/run_followup.json`
   - runs action `invoice.followup` after explicit scheduler resume

The process runtime registers schedules and exposes due schedules, but does not own real clock execution in `v0.1`. That keeps scheduling portable across PWA, PHP backend, Simple C++ hosts, cron/systemd, CI, and future scheduler services.

The generated PHP endpoint exposes scheduler-oriented commands:

- `startFollowup`
- `schedules`
- `resume` with `resumeKey`, `waitKey`, or `scheduleKey`

## Expected User Flow

1. Open the PWA.
2. Click `Place Order`.
3. UI shows order status `placed` and process status `waiting` at `confirmOrder`.
4. Click `Confirm Order`.
5. Process resumes, confirms the order, issues invoice `INV-1001`, and finishes.

## Success Criteria

- process manifest is generated
- process includes are lowered
- JavaScript process engine can start, wait, resume, schedule, list due schedules, and finish
- PHP process engine can start, wait, resume, schedule, list due schedules, and finish
- UI state reflects process progress
- PHP process endpoint is generated and reports missing Omi configuration clearly
- Omi Frame model artifacts are generated for the data model
