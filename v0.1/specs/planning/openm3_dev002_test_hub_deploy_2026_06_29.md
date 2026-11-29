# Open M3 dev002 Test Hub Deploy

Date: 2026-06-29

## Purpose

`alex-ai.dev002.travelfuse.ro` is the public test hub for Open M3 generated artifacts. Development remains local. The test hub receives generated PWA files, backend bridge files, screenshots, release metadata, and any CI-produced installers/binaries for non-PWA targets.

## Apache Layout

Apache exposes:

```text
Alias /openm3 /home/alex-ai/openm3/public_html/
```

Private/runtime files live outside the alias root:

```text
/home/alex-ai/openm3/apps/<app>/
```

Public files live under:

```text
/home/alex-ai/openm3/public_html/apps/<app>/
```

## Deploy Script

Script:

```bash
scripts/deploy_openm3_test_hub.sh
```

Default app:

```text
samples/invoice_project
```

Default remote:

```text
alex-ai@dev002.travelfuse.ro:/home/alex-ai/openm3
```

Default public URL:

```text
https://alex-ai.dev002.travelfuse.ro/openm3/apps/invoice_project/
```

## Remote Paths

```text
/home/alex-ai/openm3/public_html/apps/<app>/pwa/
/home/alex-ai/openm3/public_html/apps/<app>/backend/
/home/alex-ai/openm3/public_html/apps/<app>/builds/
/home/alex-ai/openm3/public_html/apps/<app>/screenshots/
/home/alex-ai/openm3/public_html/apps/<app>/release.json

/home/alex-ai/openm3/apps/<app>/backend/pwa/
/home/alex-ai/openm3/apps/<app>/materialized/<target>/
/home/alex-ai/openm3/apps/<app>/releases/
/home/alex-ai/openm3/apps/<app>/logs/
/home/alex-ai/openm3/apps/<app>/temp/
```

The public `backend/` bridge path is needed by the current generated PWA relative include layout. The deploy script writes `.htaccess` with `Require all denied` there so direct HTTP browsing is blocked while PHP filesystem includes still work.

## Typical Usage

Dry run:

```bash
scripts/deploy_openm3_test_hub.sh --dry-run
```

Deploy current generated invoice sample:

```bash
scripts/deploy_openm3_test_hub.sh
```

Materialize all targets first, then deploy:

```bash
scripts/deploy_openm3_test_hub.sh --materialize --all-targets
```

Deploy extra CI-downloaded installers/binaries:

```bash
scripts/deploy_openm3_test_hub.sh --artifact-dir .generated/ci-artifacts
```

## Non-PWA Artifacts

The script publishes installer/binary files found under generated non-PWA target folders or extra artifact directories. Supported extensions include:

```text
.apk .aab .ipa .app.zip .dmg .pkg .exe .msi .AppImage .deb .rpm .tar.gz .zip
```

Public build URL:

```text
https://alex-ai.dev002.travelfuse.ro/openm3/apps/<app>/builds/
```

Full generated non-PWA target folders are synced privately to:

```text
/home/alex-ai/openm3/apps/<app>/materialized/<target>/
```

## Current Limitation

The deploy script syncs files only. Database provisioning and remote Omi/PHP runtime setup are separate deployment steps. For the invoice sample, remote MariaDB schema/data must exist before the public PWA API can return invoice data.

## Apache DirectoryIndex Compatibility

The current `alex-ai` Apache alias uses `DirectoryIndex index.php`. Generated PWA output currently emits `index.html`. The deploy script writes a small public `pwa/index.php` wrapper that serves `index.html`, so this URL works directly:

```text
https://alex-ai.dev002.travelfuse.ro/openm3/apps/<app>/pwa/
```

Without the wrapper, `pwa/index.html` works but `pwa/` returns `403 Forbidden` under the current Apache config.

## Runtime Provisioning

The invoice sample runtime on dev002 is provisioned with:

```bash
scripts/provision_invoice_dev002_runtime.sh
```

It performs:

- copies Omi Frame to `/home/alex-ai/openm3/runtime/omi-frame`
- creates/updates MariaDB database `openm3_invoice_project`
- creates invoice sample tables and seed data
- writes PWA runtime environment to `/home/alex-ai/openm3/public_html/apps/invoice_project/pwa/.htaccess`

The PWA `.htaccess` contains:

```apache
SetEnv OPENM3_OMI_FRAME_ROOT /home/alex-ai/openm3/runtime/omi-frame
SetEnv OPENM3_APP_ROOT /home/alex-ai/openm3/public_html/apps/invoice_project/pwa
SetEnv OPENM3_DB_NAME openm3_invoice_project
SetEnv OPENM3_DB_USER alex-ai
SetEnv OPENM3_DB_HOST localhost
SetEnv OPENM3_DB_SOCKET /var/run/mysqld/mysqld.sock
```

`OPENM3_APP_ROOT` is required because the public deployment uses an Apache `Alias` and the generated backend is deployed under `backend/` while the web app root is `pwa/`.

Verified public runtime URL:

```text
https://alex-ai.dev002.travelfuse.ro/openm3/apps/invoice_project/pwa/
```

Verified API URL:

```text
https://alex-ai.dev002.travelfuse.ro/openm3/apps/invoice_project/pwa/api/invoice.php
```
