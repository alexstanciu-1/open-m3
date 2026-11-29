#!/usr/bin/env bash
set -euo pipefail

APP_ROOT="samples/invoice_project"
REMOTE="alex-ai@dev002.travelfuse.ro"
REMOTE_ROOT="/home/alex-ai/openm3"
PUBLIC_BASE_URL="https://alex-ai.dev002.travelfuse.ro/openm3"
MATERIALIZE=0
MATERIALIZE_ALL=0
DELETE_PUBLIC=1
DRY_RUN=0
SYNC_MATERIALIZED=1
TARGETS=()
ARTIFACT_DIRS=()

usage() {
  cat <<'USAGE'
Usage: scripts/deploy_openm3_test_hub.sh [options]

Deploy an Open M3 app to the alex-ai dev002 test hub.
Development remains local; this script only materializes optionally and syncs generated artifacts.

Options:
  --app <path>             App root. Default: samples/invoice_project
  --remote <ssh>           SSH destination. Default: alex-ai@dev002.travelfuse.ro
  --remote-root <path>     Remote Open M3 root. Default: /home/alex-ai/openm3
  --public-base-url <url>  Public base URL. Default: https://alex-ai.dev002.travelfuse.ro/openm3
  --materialize            Run materializer before syncing.
  --all-targets            With --materialize, materialize all targets.
  --target <target>        Add a target to deploy/materialize. Can be repeated.
                           Default deploy target is pwa plus any existing generated targets.
  --artifact-dir <path>    Extra local directory containing installers/binaries to publish.
                           Can be repeated.
  --no-delete              Do not delete stale public files during rsync.
  --no-materialized-sync   Do not sync full non-PWA materialized target folders privately.
  --dry-run                Print and dry-run rsync/ssh actions where possible.
  -h, --help               Show this help.

Remote layout:
  <remote-root>/public_html/apps/<app>/pwa/          public PWA/app backend UI files
  <remote-root>/public_html/apps/<app>/backend/      public bridge path, direct HTTP denied
  <remote-root>/public_html/apps/<app>/builds/       public installers/binaries
  <remote-root>/public_html/apps/<app>/screenshots/  public screenshots
  <remote-root>/apps/<app>/backend/pwa/              private backend copy
  <remote-root>/apps/<app>/materialized/<target>/    private full generated target copy
USAGE
}

log() {
  printf '[openm3-deploy] %s\n' "$*" >&2
}

fail() {
  printf '[openm3-deploy] ERROR: %s\n' "$*" >&2
  exit 1
}

run() {
  log "+ $*"
  if [[ "$DRY_RUN" -eq 0 ]]; then
    "$@"
  fi
}

run_rsync() {
  log "+ rsync $*"
  if [[ "$DRY_RUN" -eq 0 ]]; then
    rsync "$@"
  fi
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || fail "Missing required command: $1"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --app)
      APP_ROOT="${2:?--app requires a path}"; shift 2 ;;
    --remote)
      REMOTE="${2:?--remote requires ssh destination}"; shift 2 ;;
    --remote-root)
      REMOTE_ROOT="${2:?--remote-root requires a path}"; shift 2 ;;
    --public-base-url)
      PUBLIC_BASE_URL="${2:?--public-base-url requires a URL}"; shift 2 ;;
    --materialize)
      MATERIALIZE=1; shift ;;
    --all-targets)
      MATERIALIZE_ALL=1; shift ;;
    --target)
      TARGETS+=("${2:?--target requires a target}"); shift 2 ;;
    --artifact-dir)
      ARTIFACT_DIRS+=("${2:?--artifact-dir requires a path}"); shift 2 ;;
    --no-delete)
      DELETE_PUBLIC=0; shift ;;
    --no-materialized-sync)
      SYNC_MATERIALIZED=0; shift ;;
    --dry-run)
      DRY_RUN=1; shift ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      fail "Unknown option: $1" ;;
  esac
done

require_cmd php
require_cmd ssh
require_cmd rsync
require_cmd find
require_cmd sort

[[ -d "$APP_ROOT" ]] || fail "App root does not exist: $APP_ROOT"
[[ -f "$APP_ROOT/app.dp.json" ]] || fail "Missing app descriptor: $APP_ROOT/app.dp.json"

APP_NAME="$(php -r '$p=$argv[1]; $j=json_decode(file_get_contents($p), true); if (!$j || empty($j["name"])) { fwrite(STDERR, "Invalid app name\n"); exit(2); } echo $j["name"];' "$APP_ROOT/app.dp.json")"
BUILD_ROOT="$APP_ROOT/.generated/build"
DIAG_ROOT="$APP_ROOT/.generated/diagnostics"
DEPLOY_STATE_ROOT="$APP_ROOT/.generated/deploy"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
GIT_SHA="$(git rev-parse --short HEAD 2>/dev/null || printf unknown)"

if [[ "$MATERIALIZE" -eq 1 ]]; then
  if [[ "$MATERIALIZE_ALL" -eq 1 ]]; then
    run php materializers/materialize.php --app "$APP_ROOT" --all
  elif [[ "${#TARGETS[@]}" -gt 0 ]]; then
    for target in "${TARGETS[@]}"; do
      run php materializers/materialize.php --app "$APP_ROOT" --target "$target"
    done
  else
    run php materializers/materialize.php --app "$APP_ROOT" --target pwa
  fi
fi

[[ -d "$BUILD_ROOT/pwa/app" ]] || fail "Missing generated PWA app. Run: php materializers/materialize.php --app $APP_ROOT --target pwa"
[[ -d "$BUILD_ROOT/pwa/backend" ]] || fail "Missing generated PWA backend. Run: php materializers/materialize.php --app $APP_ROOT --target pwa"

if [[ "${#TARGETS[@]}" -eq 0 ]]; then
  mapfile -t TARGETS < <(find "$BUILD_ROOT" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort)
fi

REMOTE_PUBLIC_APP="$REMOTE_ROOT/public_html/apps/$APP_NAME"
REMOTE_PRIVATE_APP="$REMOTE_ROOT/apps/$APP_NAME"
PUBLIC_URL="$PUBLIC_BASE_URL/apps/$APP_NAME"

SSH_MKDIR=(
  "$REMOTE_PUBLIC_APP/pwa"
  "$REMOTE_PUBLIC_APP/backend"
  "$REMOTE_PUBLIC_APP/builds"
  "$REMOTE_PUBLIC_APP/screenshots"
  "$REMOTE_PRIVATE_APP/backend/pwa"
  "$REMOTE_PRIVATE_APP/materialized"
  "$REMOTE_PRIVATE_APP/releases"
  "$REMOTE_PRIVATE_APP/logs"
  "$REMOTE_PRIVATE_APP/temp"
)

mkdir_cmd='set -euo pipefail'
for dir in "${SSH_MKDIR[@]}"; do
  mkdir_cmd+="; mkdir -p $(printf '%q' "$dir")"
done
run ssh "$REMOTE" "$mkdir_cmd"

RSYNC_COMMON=(-az --human-readable)
RSYNC_PUBLIC=(-az --human-readable)
if [[ "$DELETE_PUBLIC" -eq 1 ]]; then
  RSYNC_PUBLIC+=(--delete)
fi
if [[ "$DRY_RUN" -eq 1 ]]; then
  RSYNC_COMMON+=(--dry-run)
  RSYNC_PUBLIC+=(--dry-run)
fi

log "Syncing PWA public app -> $REMOTE:$REMOTE_PUBLIC_APP/pwa/"
run_rsync "${RSYNC_PUBLIC[@]}" \
  --exclude '/temp/' \
  --exclude '/temp_log_dev_mode.txt' \
  --exclude '/.htaccess' \
  "$BUILD_ROOT/pwa/app/" "$REMOTE:$REMOTE_PUBLIC_APP/pwa/"

if [[ "$DRY_RUN" -eq 0 ]]; then
  ssh "$REMOTE" "cat > $(printf '%q' "$REMOTE_PUBLIC_APP/pwa/index.php") <<'PHP'
<?php
header('Content-Type: text/html; charset=utf-8');
readfile(__DIR__ . '/index.html');
PHP"
else
  log "DRY-RUN: would write $REMOTE_PUBLIC_APP/pwa/index.php wrapper for Apache DirectoryIndex"
fi

log "Syncing backend bridge path -> $REMOTE:$REMOTE_PUBLIC_APP/backend/"
run_rsync "${RSYNC_PUBLIC[@]}" "$BUILD_ROOT/pwa/backend/" "$REMOTE:$REMOTE_PUBLIC_APP/backend/"

if [[ "$DRY_RUN" -eq 0 ]]; then
  ssh "$REMOTE" "cat > $(printf '%q' "$REMOTE_PUBLIC_APP/backend/.htaccess") <<'HTACCESS'
Require all denied
HTACCESS"
else
  log "DRY-RUN: would write $REMOTE_PUBLIC_APP/backend/.htaccess with 'Require all denied'"
fi

log "Syncing private backend copy -> $REMOTE:$REMOTE_PRIVATE_APP/backend/pwa/"
run_rsync "${RSYNC_COMMON[@]}" --delete "$BUILD_ROOT/pwa/backend/" "$REMOTE:$REMOTE_PRIVATE_APP/backend/pwa/"

if [[ "$SYNC_MATERIALIZED" -eq 1 ]]; then
  for target in "${TARGETS[@]}"; do
    [[ -d "$BUILD_ROOT/$target" ]] || continue
    log "Syncing private materialized target $target -> $REMOTE:$REMOTE_PRIVATE_APP/materialized/$target/"
    run ssh "$REMOTE" "mkdir -p $(printf '%q' "$REMOTE_PRIVATE_APP/materialized/$target")"
    run_rsync "${RSYNC_COMMON[@]}" --delete "$BUILD_ROOT/$target/" "$REMOTE:$REMOTE_PRIVATE_APP/materialized/$target/"
  done
fi

if [[ -d "$DIAG_ROOT" ]]; then
  log "Syncing screenshots/diagnostics images -> $REMOTE:$REMOTE_PUBLIC_APP/screenshots/"
  tmp_screens="$DEPLOY_STATE_ROOT/screenshots-$TIMESTAMP"
  rm -rf "$tmp_screens"
  mkdir -p "$tmp_screens"
  while IFS= read -r -d '' image; do
    rel="${image#$DIAG_ROOT/}"
    mkdir -p "$tmp_screens/$(dirname "$rel")"
    cp "$image" "$tmp_screens/$rel"
  done < <(find "$DIAG_ROOT" -type f \( -name '*.png' -o -name '*.jpg' -o -name '*.jpeg' -o -name '*.webp' \) -print0)
  run_rsync "${RSYNC_PUBLIC[@]}" "$tmp_screens/" "$REMOTE:$REMOTE_PUBLIC_APP/screenshots/"
fi

artifact_tmp="$DEPLOY_STATE_ROOT/artifacts-$TIMESTAMP"
rm -rf "$artifact_tmp"
mkdir -p "$artifact_tmp"

artifact_expr=( -name '*.apk' -o -name '*.aab' -o -name '*.ipa' -o -name '*.app.zip' -o -name '*.dmg' -o -name '*.pkg' -o -name '*.exe' -o -name '*.msi' -o -name '*.AppImage' -o -name '*.deb' -o -name '*.rpm' -o -name '*.tar.gz' -o -name '*.zip' )

for target in "${TARGETS[@]}"; do
  [[ "$target" != "pwa" ]] || continue
  target_dir="$BUILD_ROOT/$target"
  [[ -d "$target_dir" ]] || continue
  while IFS= read -r -d '' artifact; do
    mkdir -p "$artifact_tmp/$target"
    cp "$artifact" "$artifact_tmp/$target/$(basename "$artifact")"
  done < <(find "$target_dir" -type f \( "${artifact_expr[@]}" \) -print0)
done

for extra_dir in "${ARTIFACT_DIRS[@]}"; do
  [[ -d "$extra_dir" ]] || fail "Artifact directory does not exist: $extra_dir"
  while IFS= read -r -d '' artifact; do
    mkdir -p "$artifact_tmp/external"
    cp "$artifact" "$artifact_tmp/external/$(basename "$artifact")"
  done < <(find "$extra_dir" -type f \( "${artifact_expr[@]}" \) -print0)
done

if find "$artifact_tmp" -type f | grep -q .; then
  log "Syncing installers/binaries -> $REMOTE:$REMOTE_PUBLIC_APP/builds/"
  run_rsync "${RSYNC_PUBLIC[@]}" "$artifact_tmp/" "$REMOTE:$REMOTE_PUBLIC_APP/builds/"
else
  log "No installer/binary artifacts found to publish yet. Public builds directory remains available."
fi

mkdir -p "$DEPLOY_STATE_ROOT"
release_json="$DEPLOY_STATE_ROOT/release-$TIMESTAMP.json"
php -r '
$appName = $argv[1];
$gitSha = $argv[2];
$timestamp = $argv[3];
$publicUrl = rtrim($argv[4], "/");
$targets = array_values(array_filter(explode(",", $argv[5])));
$payload = [
  "kind" => "openm3-test-hub-release",
  "version" => 1,
  "app" => $appName,
  "git" => ["sha" => $gitSha],
  "deployedAt" => $timestamp,
  "publicUrl" => $publicUrl,
  "pwaUrl" => $publicUrl . "/pwa/",
  "buildsUrl" => $publicUrl . "/builds/",
  "screenshotsUrl" => $publicUrl . "/screenshots/",
  "targets" => $targets,
];
echo json_encode($payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . "\n";
' "$APP_NAME" "$GIT_SHA" "$TIMESTAMP" "$PUBLIC_URL" "$(IFS=,; echo "${TARGETS[*]}")" > "$release_json"

log "Publishing release manifest"
run_rsync "${RSYNC_PUBLIC[@]}" "$release_json" "$REMOTE:$REMOTE_PUBLIC_APP/release.json"
run_rsync "${RSYNC_COMMON[@]}" "$release_json" "$REMOTE:$REMOTE_PRIVATE_APP/releases/$(basename "$release_json")"

log "Deploy complete"
log "PWA:       $PUBLIC_URL/pwa/"
log "Builds:    $PUBLIC_URL/builds/"
log "Screens:   $PUBLIC_URL/screenshots/"
log "Manifest:  $PUBLIC_URL/release.json"
