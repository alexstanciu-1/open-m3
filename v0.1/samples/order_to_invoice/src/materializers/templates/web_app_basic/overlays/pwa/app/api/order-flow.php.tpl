<?php

declare(strict_types=1);

header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

require_once __DIR__ . '/../../backend/processes/process_runtime.php';
require_once __DIR__ . '/../../backend/omi-frame/openm3_omi_adapter.php';

function respond(int $status, array $payload): void
{
    http_response_code($status);
    echo json_encode($payload, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE) . "\n";
    exit;
}

function input_json(): array
{
    $raw = file_get_contents('php://input') ?: '{}';
    $data = json_decode($raw, true);
    if (!is_array($data)) {
        respond(400, ['ok' => false, 'message' => 'Invalid JSON request body.', 'diagnostic' => json_last_error_msg()]);
    }
    return $data;
}

function money(float $value): string
{
    return '$' . number_format($value, 2, '.', ',');
}

function order_total(array $order): float
{
    $sum = 0.0;
    foreach (($order['items'] ?? []) as $item) {
        $quantity = (float)preg_replace('/[^0-9.]/', '', (string)($item['qtyText'] ?? '0'));
        $unit = (float)preg_replace('/[^0-9.]/', '', (string)($item['unitPriceText'] ?? '0'));
        $sum += $quantity * $unit;
    }
    return $sum;
}

function omi_model(string $className, array $values): object
{
    $model = class_exists($className) ? new $className() : (object)['_ty' => $className];
    foreach ($values as $property => $value) {
        $setter = 'set' . $property;
        if (method_exists($model, $setter)) {
            $model->{$setter}($value);
        } else {
            $model->{$property} = $value;
        }
    }
    return $model;
}

function action_handler(string $action, array $payload, array $instance, array $step): array
{
    openm3_omi_boot(false);
    $order = $instance['input']['order'] ?? $payload['input']['order'] ?? [];
    if (!is_array($order)) {
        $order = [];
    }

    $orderNumber = (string)($order['number'] ?? $instance['input']['orderId'] ?? 'ORD-1001');
    $customerName = (string)($order['customerName'] ?? 'Sample Customer');
    $total = order_total($order);
    $now = date('Y-m-d H:i:s');

    if ($action === 'order.place') {
        $model = omi_model('Omi\\OpenM3\\OrderToInvoice\\Order', [
            'Number' => $orderNumber,
            'CustomerName' => $customerName,
            'Status' => 'placed',
            'PlacedAt' => $now,
        ]);
        openm3_omi_merge('Orders', $model, 'Number');
        return [
            'ok' => true,
            'action' => $action,
            'statePatch' => ['viewModel' => ['status' => 'Order placed through PHP/Omi.', 'order' => ['status' => 'placed']]],
        ];
    }

    if ($action === 'order.confirm') {
        $model = omi_model('Omi\\OpenM3\\OrderToInvoice\\Order', [
            'Number' => $orderNumber,
            'CustomerName' => $customerName,
            'Status' => 'confirmed',
            'ConfirmedAt' => $now,
        ]);
        openm3_omi_merge('Orders', $model, 'Number');
        return [
            'ok' => true,
            'action' => $action,
            'statePatch' => ['viewModel' => ['status' => 'Order confirmed through PHP/Omi.', 'order' => ['status' => 'confirmed']]],
        ];
    }

    if ($action === 'invoice.issue') {
        $invoiceNumber = 'INV-' . preg_replace('/^ORD-/', '', $orderNumber);
        $model = omi_model('Omi\\OpenM3\\OrderToInvoice\\Invoice', [
            'Number' => $invoiceNumber,
            'OrderNumber' => $orderNumber,
            'CustomerName' => $customerName,
            'Status' => 'issued',
            'IssuedAt' => $now,
            'Total' => $total,
        ]);
        openm3_omi_merge('Invoices', $model, 'Number');
        return [
            'ok' => true,
            'action' => $action,
            'statePatch' => [
                'viewModel' => [
                    'status' => 'Invoice issued through PHP/Omi.',
                    'invoice' => ['number' => $invoiceNumber, 'status' => 'issued', 'totalText' => money($total)],
                ],
            ],
        ];
    }

    if ($action === 'invoice.followup') {
        $invoiceNumber = (string)($instance['input']['invoiceNumber'] ?? $payload['input']['invoiceNumber'] ?? 'INV-1001');
        $model = omi_model('Omi\\OpenM3\\OrderToInvoice\\Invoice', [
            'Number' => $invoiceNumber,
            'OrderNumber' => $orderNumber,
            'CustomerName' => $customerName,
            'Status' => 'followup-checked',
            'IssuedAt' => $now,
            'Total' => $total,
        ]);
        openm3_omi_merge('Invoices', $model, 'Number');
        return ['ok' => true, 'action' => $action, 'message' => 'Invoice follow-up checked through PHP/Omi.'];
    }

    throw new RuntimeException('Unsupported process action: ' . $action);
}

try {
    $request = input_json();
    $stateDir = __DIR__ . '/../../run/processes';
    if (!is_dir($stateDir) && !mkdir($stateDir, 0775, true) && !is_dir($stateDir)) {
        throw new RuntimeException('Unable to create process state directory.');
    }

    $runtime = OpenM3ProcessRuntime::fromManifestFile(
        __DIR__ . '/../../backend/processes/process.manifest.json',
        'action_handler',
        $stateDir
    );

    $command = (string)($request['command'] ?? '');
    if ($command === 'start') {
        $order = is_array($request['order'] ?? null) ? $request['order'] : [];
        $orderId = (string)($order['number'] ?? $request['orderId'] ?? 'ORD-1001');
        $instance = $runtime->start('commerce.order_to_invoice', ['orderId' => $orderId, 'order' => $order], ['instanceId' => $orderId, 'fresh' => true]);
        respond(200, ['ok' => true, 'mode' => 'backend-php-omi', 'instance' => $instance]);
    }

    if ($command === 'startFollowup') {
        $invoiceNumber = (string)($request['invoiceNumber'] ?? 'INV-1001');
        $instance = $runtime->start('commerce.invoice_followup', ['invoiceNumber' => $invoiceNumber], ['instanceId' => $invoiceNumber, 'fresh' => true]);
        respond(200, ['ok' => true, 'mode' => 'backend-php-omi', 'instance' => $instance]);
    }

    if ($command === 'schedules') {
        $now = isset($request['now']) ? (string)$request['now'] : null;
        respond(200, ['ok' => true, 'mode' => 'backend-php-omi', 'schedules' => $runtime->schedules(), 'due' => $runtime->dueSchedules($now)]);
    }

    if ($command === 'resume') {
        $resumeKey = (string)($request['resumeKey'] ?? $request['waitKey'] ?? $request['scheduleKey'] ?? '');
        if ($resumeKey === '') {
            respond(400, ['ok' => false, 'message' => 'resume requires resumeKey, waitKey, or scheduleKey.']);
        }
        $input = is_array($request['input'] ?? null) ? $request['input'] : [];
        $instance = $runtime->resume($resumeKey, $input);
        respond(200, ['ok' => true, 'mode' => 'backend-php-omi', 'instance' => $instance]);
    }

    respond(400, ['ok' => false, 'message' => 'Unknown command. Expected start, startFollowup, schedules, or resume.']);
} catch (Throwable $error) {
    respond(500, [
        'ok' => false,
        'message' => 'Order-to-invoice backend process failed.',
        'diagnostic' => $error->getMessage(),
    ]);
}
