#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ROOT="$ROOT/samples/invoice_project/.generated/build/pwa/app"
RUN_ROOT="$ROOT/.generated/run/apache/invoice-pwa-php85"
CONF="$RUN_ROOT/apache.conf"
PID_FILE="$RUN_ROOT/apache.pid"
PHP_FPM_SOCKET="${OPENM3_PHP85_FPM_SOCKET:-/run/php/php8.5-fpm-scpp.sock}"
PHP_CLI_BIN="${OPENM3_PHP_CLI:-php8.5}"
HOST="${OPENM3_PWA_HOST:-127.0.0.1}"
PORT="${OPENM3_PWA_PORT:-4183}"
OMI_FRAME_ROOT="${OPENM3_OMI_FRAME_ROOT:-$ROOT/deps/omi-frame}"
OPENM3_DB_NAME="${OPENM3_DB_NAME:-openm3_invoice_project}"
OPENM3_DB_USER="${OPENM3_DB_USER:-alexv}"
OPENM3_DB_PASSWORD="${OPENM3_DB_PASSWORD:-}"
OPENM3_DB_HOST="${OPENM3_DB_HOST:-localhost}"
OPENM3_DB_SOCKET="${OPENM3_DB_SOCKET:-/run/mysqld/mysqld.sock}"

"$PHP_CLI_BIN" -r '
if (PHP_VERSION_ID < 80300) {
    fwrite(STDERR, "Open M3 invoice PWA requires PHP 8.3+ for Omi ORM runtime; current runtime is " . PHP_VERSION . PHP_EOL);
    exit(1);
}
$required = ["ctype", "date", "json", "mbstring", "mysqli", "pcre", "reflection", "spl", "tokenizer"];
$missing = [];
foreach ($required as $extension) {
    if (!extension_loaded($extension)) {
        $missing[] = $extension;
    }
}
if ($missing) {
    fwrite(STDERR, "Open M3 invoice PWA missing PHP extension(s): " . implode(", ", $missing) . PHP_EOL);
    exit(1);
}
'

if [[ ! -d "$APP_ROOT" ]]; then
  "$PHP_CLI_BIN" "$ROOT/materializers/materialize.php" --app "$ROOT/samples/invoice_project" --target pwa
fi

if [[ ! -S "$PHP_FPM_SOCKET" ]]; then
  echo "Missing PHP 8.5 FPM socket: $PHP_FPM_SOCKET" >&2
  echo "Install/enable php8.5-fpm or set OPENM3_PHP85_FPM_SOCKET." >&2
  exit 1
fi

if [[ ! -f "$OMI_FRAME_ROOT/src/init.php" ]]; then
  echo "Missing Omi Frame root: $OMI_FRAME_ROOT" >&2
  echo "Set OPENM3_OMI_FRAME_ROOT to the local Omi Frame checkout." >&2
  exit 1
fi

mkdir -p "$RUN_ROOT/logs"

if [[ -f "$PID_FILE" ]] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Apache already running at http://$HOST:$PORT/ (pid $(cat "$PID_FILE"))"
  exit 0
fi

cat > "$CONF" <<APACHE
ServerRoot "/etc/apache2"
PidFile "$PID_FILE"
ServerName openm3-invoice-pwa.local
Listen $HOST:$PORT

LoadModule mpm_event_module /usr/lib/apache2/modules/mod_mpm_event.so
LoadModule authz_core_module /usr/lib/apache2/modules/mod_authz_core.so
LoadModule authz_host_module /usr/lib/apache2/modules/mod_authz_host.so
LoadModule dir_module /usr/lib/apache2/modules/mod_dir.so
LoadModule env_module /usr/lib/apache2/modules/mod_env.so
LoadModule headers_module /usr/lib/apache2/modules/mod_headers.so
LoadModule mime_module /usr/lib/apache2/modules/mod_mime.so
LoadModule proxy_module /usr/lib/apache2/modules/mod_proxy.so
LoadModule proxy_fcgi_module /usr/lib/apache2/modules/mod_proxy_fcgi.so
LoadModule rewrite_module /usr/lib/apache2/modules/mod_rewrite.so
LoadModule setenvif_module /usr/lib/apache2/modules/mod_setenvif.so

TypesConfig /etc/mime.types
DirectoryIndex index.php index.html
ErrorLog "$RUN_ROOT/logs/error.log"
CustomLog "$RUN_ROOT/logs/access.log" combined

DocumentRoot "$APP_ROOT"

<Directory "$APP_ROOT">
    Options FollowSymLinks
    AllowOverride All
    Require all granted
    DirectoryIndex index.php index.html
</Directory>

<FilesMatch "\\.php$">
    SetEnv OPENM3_OMI_FRAME_ROOT "$OMI_FRAME_ROOT"
    SetEnv OPENM3_DB_NAME "$OPENM3_DB_NAME"
    SetEnv OPENM3_DB_USER "$OPENM3_DB_USER"
    SetEnv OPENM3_DB_PASSWORD "$OPENM3_DB_PASSWORD"
    SetEnv OPENM3_DB_HOST "$OPENM3_DB_HOST"
    SetEnv OPENM3_DB_SOCKET "$OPENM3_DB_SOCKET"
    SetHandler "proxy:unix:$PHP_FPM_SOCKET|fcgi://localhost"
</FilesMatch>

<IfModule mod_headers.c>
    Header always set X-OpenM3-App-Backend "apache-php85"
</IfModule>
APACHE

apache2 -t -f "$CONF"
apache2 -f "$CONF" -k start

echo "Open M3 invoice PWA: http://$HOST:$PORT/"
echo "Apache config: $CONF"
echo "Logs: $RUN_ROOT/logs"
