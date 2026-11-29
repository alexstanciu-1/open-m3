<?php

declare(strict_types=1);

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

require_once __DIR__ . '/../../backend/omi-frame/openm3_omi_adapter.php';

function respond(int $status, array $payload): void
{
    http_response_code($status);
    echo json_encode($payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n";
    exit;
}

function route_path(): string
{
    $route = trim((string)($_GET['openm3_route'] ?? ''), '/');
    if ($route !== '') {
        return $route;
    }
    $scriptName = (string)($_SERVER['SCRIPT_NAME'] ?? '');
    $requestPath = parse_url((string)($_SERVER['REQUEST_URI'] ?? ''), PHP_URL_PATH) ?: '';
    $apiBase = preg_replace('#/index\.php$#', '', $scriptName) ?: '/api';
    if (str_starts_with($requestPath, $apiBase)) {
        return trim(substr($requestPath, strlen($apiBase)), '/');
    }
    return '';
}

try {
    $route = route_path();
    if ($route === '' || $route === 'health') {
        respond(200, [
            'ok' => true,
            'adapter' => 'openm3-pwa-api',
            'route' => $route === '' ? 'health' : $route,
        ]);
    }

    if ($route === 'schema/sync') {
        respond(200, openm3_omi_schema_sync());
    }

    respond(404, ['ok' => false, 'message' => 'Unknown Open M3 API route.', 'route' => $route]);
} catch (Throwable $error) {
    respond(500, [
        'ok' => false,
        'message' => 'Open M3 API route failed.',
        'route' => route_path(),
        'diagnostic' => $error->getMessage(),
    ]);
}
