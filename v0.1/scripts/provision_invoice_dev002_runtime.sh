#!/usr/bin/env bash
set -euo pipefail

REMOTE="alex-ai@dev002.travelfuse.ro"
REMOTE_ROOT="/home/alex-ai/openm3"
APP_NAME="invoice_project"
DB_NAME="openm3_invoice_project"
DB_USER="alex-ai"
OMI_SOURCE="/home/alex-ai/transfer-2026-04-29/open_m3/open_m3_primary/_legacy_code/omi-frame"
SEED=1

usage() {
  cat <<'USAGE'
Usage: scripts/provision_invoice_dev002_runtime.sh [options]

Provision the dev002 runtime dependencies for the invoice sample:
  - /home/alex-ai/openm3/runtime/omi-frame
  - MariaDB database/tables/sample data
  - deployed PWA .htaccess PHP environment variables

Options:
  --remote <ssh>          Default: alex-ai@dev002.travelfuse.ro
  --remote-root <path>    Default: /home/alex-ai/openm3
  --app <name>            Default: invoice_project
  --db-name <name>        Default: openm3_invoice_project
  --db-user <name>        Default: alex-ai
  --omi-source <path>     Existing remote Omi Frame source to copy from
  --no-seed               Create schema only, do not replace seed invoice data
  -h, --help              Show this help
USAGE
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --remote) REMOTE="${2:?--remote requires value}"; shift 2 ;;
    --remote-root) REMOTE_ROOT="${2:?--remote-root requires value}"; shift 2 ;;
    --app) APP_NAME="${2:?--app requires value}"; shift 2 ;;
    --db-name) DB_NAME="${2:?--db-name requires value}"; shift 2 ;;
    --db-user) DB_USER="${2:?--db-user requires value}"; shift 2 ;;
    --omi-source) OMI_SOURCE="${2:?--omi-source requires value}"; shift 2 ;;
    --no-seed) SEED=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

ssh "$REMOTE" bash -s -- "$REMOTE_ROOT" "$APP_NAME" "$DB_NAME" "$DB_USER" "$OMI_SOURCE" "$SEED" <<'REMOTE_SCRIPT'
set -euo pipefail
REMOTE_ROOT="$1"
APP_NAME="$2"
DB_NAME="$3"
DB_USER="$4"
OMI_SOURCE="$5"
SEED="$6"

OMI_TARGET="$REMOTE_ROOT/runtime/omi-frame"
PWA_ROOT="$REMOTE_ROOT/public_html/apps/$APP_NAME/pwa"

printf '[openm3-provision] remote_root=%s app=%s db=%s\n' "$REMOTE_ROOT" "$APP_NAME" "$DB_NAME"

PHP_BIN=""
for candidate in php8.5 php8.4 php8.3 php; do
  if command -v "$candidate" >/dev/null 2>&1; then
    if "$candidate" -r 'exit(PHP_VERSION_ID >= 80300 ? 0 : 1);'; then
      PHP_BIN="$candidate"
      break
    fi
  fi
done

if [ -z "$PHP_BIN" ]; then
  echo "[openm3-provision] ERROR: PHP 8.3 or newer is required for the Omi ORM runtime." >&2
  exit 1
fi

"$PHP_BIN" -r '
$required = ["ctype", "date", "json", "mbstring", "mysqli", "pcre", "reflection", "spl", "tokenizer"];
$missing = [];
foreach ($required as $extension) {
    if (!extension_loaded($extension)) {
        $missing[] = $extension;
    }
}
if ($missing) {
    fwrite(STDERR, "[openm3-provision] ERROR: PHP " . PHP_VERSION . " missing extension(s): " . implode(", ", $missing) . PHP_EOL);
    exit(1);
}
fwrite(STDOUT, "[openm3-provision] PHP runtime ok: " . PHP_VERSION . PHP_EOL);
'

if [ ! -f "$OMI_SOURCE/src/init.php" ]; then
  echo "[openm3-provision] ERROR: Omi source missing src/init.php: $OMI_SOURCE" >&2
  exit 1
fi

mkdir -p "$REMOTE_ROOT/runtime" "$REMOTE_ROOT/apps/$APP_NAME/config" "$REMOTE_ROOT/apps/$APP_NAME/logs" "$REMOTE_ROOT/apps/$APP_NAME/temp"
rsync -a --delete \
  --exclude '.git/' \
  --exclude 'temp/' \
  --exclude 'tmp/' \
  "$OMI_SOURCE/" "$OMI_TARGET/"

test -f "$OMI_TARGET/src/init.php"
printf '[openm3-provision] omi-frame ready at %s\n' "$OMI_TARGET"

mariadb -u"$DB_USER" <<SQL
CREATE DATABASE IF NOT EXISTS \`$DB_NAME\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE \`$DB_NAME\`;
CREATE TABLE IF NOT EXISTS Invoices (
  Id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  Number VARCHAR(255) NOT NULL,
  CustomerName VARCHAR(255) NOT NULL,
  IssueDate DATE NULL,
  DueDate DATE NULL,
  TaxRate DOUBLE NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
CREATE TABLE IF NOT EXISTS InvoiceItems (
  Id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  InvoiceId INT NOT NULL,
  Description VARCHAR(255) NOT NULL,
  Quantity DOUBLE NULL,
  UnitPrice DOUBLE NULL,
  INDEX idx_invoice_items_invoice_id (InvoiceId),
  CONSTRAINT fk_invoice_items_invoice FOREIGN KEY (InvoiceId) REFERENCES Invoices(Id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
SQL

if [ "$SEED" = "1" ]; then
  mariadb -u"$DB_USER" "$DB_NAME" <<'SQL'
DELETE FROM InvoiceItems;
DELETE FROM Invoices;
INSERT INTO Invoices (Id, Number, CustomerName, IssueDate, DueDate, TaxRate)
VALUES (1, 'INV-2026-0001', 'Acme Travel SRL', '2026-06-29', '2026-07-29', 0.19);
INSERT INTO InvoiceItems (InvoiceId, Description, Quantity, UnitPrice)
VALUES
  (1, 'Discovery workshop', 2, 150),
  (1, 'Implementation support', 5, 95),
  (1, 'PWA deployment', 1, 250);
SQL
fi

if [ -d "$PWA_ROOT" ]; then
  cat > "$PWA_ROOT/.htaccess" <<HTACCESS
SetEnv OPENM3_OMI_FRAME_ROOT $OMI_TARGET
SetEnv OPENM3_APP_ROOT $PWA_ROOT
SetEnv OPENM3_DB_NAME $DB_NAME
SetEnv OPENM3_DB_USER $DB_USER
SetEnv OPENM3_DB_HOST localhost
SetEnv OPENM3_DB_SOCKET /var/run/mysqld/mysqld.sock

<IfModule mod_rewrite.c>
  RewriteEngine On

  RewriteRule ^api/?$ api/index.php [QSA,L]
  RewriteRule ^api/(.*)$ api/index.php?openm3_route=\$1 [QSA,L]

  RewriteCond %{REQUEST_FILENAME} -f [OR]
  RewriteCond %{REQUEST_FILENAME} -d
  RewriteRule ^ - [L]

  RewriteRule ^ index.html [L]
</IfModule>
HTACCESS
  printf '[openm3-provision] wrote %s/.htaccess\n' "$PWA_ROOT"
else
  printf '[openm3-provision] PWA root not deployed yet, skipped .htaccess: %s\n' "$PWA_ROOT"
fi

mariadb -u"$DB_USER" "$DB_NAME" -e "SELECT COUNT(*) AS invoices FROM Invoices; SELECT COUNT(*) AS items FROM InvoiceItems;"
REMOTE_SCRIPT
