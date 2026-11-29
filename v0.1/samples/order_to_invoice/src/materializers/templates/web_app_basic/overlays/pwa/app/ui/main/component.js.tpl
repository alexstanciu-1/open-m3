import { createProcessEngine, createRuntime } from '../../runtime/descriptivejs/runtime.js';
import { createAdapter } from '../../runtime/adapters/{{ adapter_file }}';
import ui from './ui.ir.js';
import processManifest from '../../processes/process.manifest.js';

let processEngine;
let currentOrderId = 'ORD-1001';
let backendWaitKey = null;
let lastBackendDiagnostic = null;

function money(value) {
  return `$${value.toFixed(2)}`;
}

function orderTotal(order) {
  const items = Array.isArray(order.items) ? order.items : [];
  return items.reduce((sum, item) => {
    const quantity = Number(String(item.qtyText ?? '').replace(/[^0-9.]/g, '')) || 0;
    const unit = Number(String(item.unitPriceText ?? '').replace(/[^0-9.]/g, '')) || 0;
    return sum + quantity * unit;
  }, 0);
}

async function callBackend(command, body = {}) {
  const response = await fetch('./api/order-flow.php', {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json'
    },
    cache: 'no-store',
    body: JSON.stringify({ command, ...body })
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok || !data.ok) {
    const message = data.diagnostic || data.message || `Backend process failed with HTTP ${response.status}`;
    throw new Error(message);
  }
  return data;
}

function backendStartPatch(instance) {
  backendWaitKey = instance.wait?.key ?? null;
  return {
    viewModel: {
      status: 'Order placed through PHP backend. Confirmation is required before invoicing.',
      processStatus: `${instance.process} / ${instance.status} / wait: ${instance.wait?.step ?? 'none'}`,
      order: { status: 'placed' }
    }
  };
}

function backendResumePatch(instance, order) {
  const total = orderTotal(order);
  const invoice = {
    number: `INV-${String(order.number ?? currentOrderId).replace(/^ORD-/, '')}`,
    status: 'issued',
    totalText: money(total)
  };
  backendWaitKey = null;
  return {
    viewModel: {
      status: 'Order confirmed and invoice issued through PHP backend.',
      processStatus: `${instance.process} / ${instance.status} / path: ${instance.path || 'root'}`,
      order: { status: 'confirmed' },
      invoice
    }
  };
}

async function startOrderFlow(_payload, runtime) {
  const state = runtime.getState();
  const order = state.viewModel.order ?? {};
  currentOrderId = order.number ?? currentOrderId;

  try {
    const data = await callBackend('start', { orderId: currentOrderId, order });
    return {
      ok: true,
      action: 'flow.startOrder',
      message: `Backend order flow is ${data.instance.status} at ${data.instance.path || 'root'}.`,
      statePatch: backendStartPatch(data.instance)
    };
  } catch (error) {
    lastBackendDiagnostic = error.message;
  }

  const instance = await processEngine.start('commerce.order_to_invoice', { orderId: currentOrderId }, { instanceId: currentOrderId, fresh: true });
  return {
    ok: true,
    action: 'flow.startOrder',
    message: `Local order flow is ${instance.status} at ${instance.path || 'root'}.`,
    statePatch: {
      viewModel: {
        processStatus: `${instance.process} / ${instance.status} / wait: ${instance.wait?.step ?? 'none'}`,
        status: `Order placed locally. Backend unavailable: ${lastBackendDiagnostic}`
      }
    }
  };
}

async function confirmOrderFlow(_payload, runtime) {
  const state = runtime.getState();
  const order = state.viewModel.order ?? {};

  if (backendWaitKey) {
    try {
      const data = await callBackend('resume', { waitKey: backendWaitKey, input: { confirmedBy: 'sample-user' } });
      return {
        ok: true,
        action: 'flow.confirmOrder',
        message: `Backend order confirmed and invoice flow ${data.instance.status}.`,
        statePatch: backendResumePatch(data.instance, order)
      };
    } catch (error) {
      lastBackendDiagnostic = error.message;
    }
  }

  const waits = processEngine.waits().filter((entry) => entry.value?.process === 'commerce.order_to_invoice');
  if (!waits.length) {
    return {
      ok: false,
      action: 'flow.confirmOrder',
      message: `No order confirmation wait is active. Backend diagnostic: ${lastBackendDiagnostic ?? 'none'}`
    };
  }
  const instance = await processEngine.resume(waits[0].key, { confirmedBy: 'sample-user' });
  return {
    ok: true,
    action: 'flow.confirmOrder',
    message: `Local order confirmed and invoice flow ${instance.status}.`,
    statePatch: {
      viewModel: {
        processStatus: `${instance.process} / ${instance.status} / path: ${instance.path || 'root'}`
      }
    }
  };
}

function placeOrder(_payload, runtime) {
  const state = runtime.getState();
  const order = state.viewModel.order ?? {};
  return {
    ok: true,
    action: 'order.place',
    message: `${order.number ?? currentOrderId} placed. Waiting for confirmation.`,
    statePatch: {
      viewModel: {
        status: 'Order placed. Confirmation is required before invoicing.',
        order: { ...order, status: 'placed' }
      }
    }
  };
}

function confirmOrder(_payload, runtime) {
  const state = runtime.getState();
  const order = state.viewModel.order ?? {};
  return {
    ok: true,
    action: 'order.confirm',
    message: `${order.number ?? currentOrderId} confirmed.`,
    statePatch: {
      viewModel: {
        status: 'Order confirmed. Invoice can be issued.',
        order: { ...order, status: 'confirmed' }
      }
    }
  };
}

function issueInvoice(_payload, runtime) {
  const state = runtime.getState();
  const order = state.viewModel.order ?? {};
  const total = orderTotal(order);
  const invoice = {
    number: `INV-${String(order.number ?? currentOrderId).replace(/^ORD-/, '')}`,
    status: 'issued',
    totalText: money(total)
  };
  return {
    ok: true,
    action: 'invoice.issue',
    message: `${invoice.number} issued for ${order.number ?? currentOrderId}.`,
    statePatch: {
      viewModel: {
        status: 'Invoice issued. Flow complete.',
        invoice
      }
    }
  };
}

const adapter = createAdapter({
  actions: {
    'flow.startOrder': startOrderFlow,
    'flow.confirmOrder': confirmOrderFlow,
    'order.place': placeOrder,
    'order.confirm': confirmOrder,
    'invoice.issue': issueInvoice
  }
});

const runtime = createRuntime({ adapter, diagnostics: true });
processEngine = createProcessEngine({ runtime, manifest: processManifest });

const appNode = document.getElementById('app');
runtime.mount(appNode, ui);
appNode.dataset.dpSmoke = 'ok';
document.documentElement.dataset.dpSmoke = 'ok';

globalThis.openm3OrderToInvoice = { runtime, processEngine };
globalThis.descriptiveHelloWorld = runtime;
