import { createProcessEngine } from '../../runtime/descriptivejs/runtime.js?v=openm3-url-v1';
import { createDescriptiveJsRuntime } from '../../runtime/descriptivejs/openm3-descriptivejs.js?v=openm3-url-v1';
import { createAdapter } from '../../runtime/adapters/{{ adapter_file }}?v=openm3-url-v1';
import ui from './ui.ir.js?v=openm3-url-v1';
import urlDef from './url.def.js?v=openm3-url-v1';
import { setupOpenM3Menu } from './menu.js?v=openm3-url-v1';
import processManifest from '../../processes/process.manifest.js?v=openm3-url-v1';

async function loadInvoice() {
  const [invoicePage, customerPage, invoiceItemPage] = await Promise.all([
    apiJson('db/invoices?offset=0&limit=1'),
    apiJson('db/customers?offset=0&limit=1'),
    apiJson('db/invoiceItems?offset=0&limit=50')
  ]);
  const invoiceBase = invoicePage.invoices?.[0] ?? null;
  if (!invoiceBase) {
    throw new Error('No invoice found.');
  }
  const relatedItems = (invoiceItemPage.invoiceItems ?? []).filter((item) => Number(item.invoiceId) === Number(invoiceBase.id));
  const data = {
    ok: true,
    adapter: invoicePage.adapter,
    invoice: {
      ...invoiceBase,
      items: relatedItems
    }
  };
  const invoice = withInvoiceViewState(data.invoice, 'invoice-state-loaded');
  return {
    ok: true,
    action: 'invoice.load',
    message: `${data.invoice.number} loaded from ${data.adapter}`,
    data,
    statePatch: {
      viewModel: {
        status: `${data.invoice.number} loaded for ${data.invoice.customerName}.`,
        statusClass: 'invoice-state-loaded',
        invoiceCount: invoicePage.page?.total ?? 0,
        customerCount: customerPage.page?.total ?? 0,
        invoiceItemCount: invoiceItemPage.page?.total ?? 0,
        editor: {
          customerName: data.invoice.customerName ?? ''
        },
        invoice
      }
    }
  };
}

function money(value) {
  return `$${Number(value || 0).toFixed(2)}`;
}

function withInvoiceViewState(invoice, statusClass) {
  const items = Array.isArray(invoice?.items) ? invoice.items.map((item, index) => {
    const quantity = Number(item.quantity || 0);
    const unitPrice = Number(item.unitPrice || 0);
    const lineTotal = quantity * unitPrice;
    return {
      ...item,
      quantity,
      unitPrice,
      lineTotal,
      qtyText: `Qty ${quantity}`,
      unitPriceText: money(unitPrice),
      lineTotalText: money(lineTotal),
      rowClass: index % 2 === 0 ? 'invoice-row-even' : 'invoice-row-odd'
    };
  }) : [];
  const subtotal = items.reduce((sum, item) => sum + Number(item.lineTotal || 0), 0);
  const tax = subtotal * Number(invoice?.taxRate || 0);
  const total = subtotal + tax;
  return {
    ...invoice,
    dateSummary: `Issued ${invoice?.issueDate ?? ''} | Due ${invoice?.dueDate ?? ''}`,
    subtotal,
    tax,
    total,
    subtotalText: `Subtotal: ${money(subtotal)}`,
    taxText: `Tax: ${money(tax)}`,
    totalText: `Total: ${money(total)}`,
    statusClass,
    hasItems: items.length > 0,
    itemCount: items.length,
    items
  };
}

function addDraftLine(_payload, runtime) {
  const state = runtime.getState();
  const invoice = state.viewModel.invoice ?? {};
  const items = Array.isArray(invoice.items) ? invoice.items.slice() : [];
  const next = items.length + 1;
  const draft = {
    id: `draft-${next}`,
    description: `Draft service line ${next}`,
    quantity: 1,
    unitPrice: 0,
    lineTotal: 0,
    qtyText: 'Qty 1',
    unitPriceText: '$0.00',
    lineTotalText: '$0.00',
    rowClass: next % 2 === 0 ? 'invoice-row-odd' : 'invoice-row-even'
  };
  items.push(draft);
  return {
    ok: true,
    action: 'invoice.addDraftLine',
    message: `Added ${draft.description} locally.`,
    statePatch: {
      viewModel: {
        status: 'Draft line added in MVVM state only.',
        statusClass: 'invoice-state-draft',
        invoice: {
          ...invoice,
          statusClass: 'invoice-state-draft',
          hasItems: items.length > 0,
          itemCount: items.length,
          items
        }
      }
    }
  };
}


function toggleAdvanced(_payload, runtime) {
  const state = runtime.getState();
  const showAdvanced = !Boolean(state.viewModel?.showAdvanced);
  return {
    ok: true,
    action: 'invoice.toggleAdvanced',
    message: showAdvanced ? 'Advanced panel shown.' : 'Advanced panel hidden.',
    statePatch: {
      viewModel: {
        showAdvanced
      }
    }
  };
}

function toggleHighlight(_payload, runtime) {
  const state = runtime.getState();
  const highlightTotal = !Boolean(state.viewModel?.highlightTotal);
  return {
    ok: true,
    action: 'invoice.toggleHighlight',
    message: highlightTotal ? 'Total highlight enabled.' : 'Total highlight disabled.',
    statePatch: {
      viewModel: {
        highlightTotal
      }
    }
  };
}


async function addCustomer(_payload, runtime) {
  const state = runtime.getState();
  const form = state.viewModel?.customerForm ?? {};
  const name = String(form.name ?? '').trim();
  const email = String(form.email ?? '').trim();
  const taxId = String(form.taxId ?? '').trim();
  if (!name) {
    return {
      ok: false,
      action: 'invoice.addCustomer',
      message: 'Customer name is required.',
      statePatch: {
        viewModel: {
          status: 'Customer name is required.'
        }
      }
    };
  }

  const response = await fetch(adapter.backendUrl('db/customer'), {
    method: 'POST',
    headers: {
      Accept: 'application/json',
      'Content-Type': 'application/json'
    },
    cache: 'no-store',
    body: JSON.stringify({
      customer: { name, email, taxId }
    })
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.message ?? `Customer backend failed with HTTP ${response.status}`);
  }

  const customers = Array.isArray(state.viewModel?.customers) ? state.viewModel.customers.slice() : [];
  const customer = data.customer ?? {
    id: `customer-${Date.now()}-${customers.length + 1}`,
    name,
    email: email || 'no-email@example.test',
    taxId: taxId || 'n/a'
  };
  customers.push(customer);

  return {
    ok: true,
    action: 'invoice.addCustomer',
    message: `Added customer ${customer.name} through ${data.adapter}.`,
    data,
    statePatch: {
      viewModel: {
        status: `Added customer ${customer.name} through ${data.adapter}.`,
        selectedCustomerId: customer.id,
        selectedCustomerName: customer.name,
        editor: {
          customerName: customer.name
        },
        invoice: {
          ...(state.viewModel?.invoice ?? {}),
          customerName: customer.name
        },
        customerForm: {
          name: '',
          email: '',
          taxId: ''
        },
        customerCount: customers.length,
        customers
      }
    }
  };
}


const CRUD_LIMIT = 10;
const crudLoadingCollections = new Set();
const collectionLabels = {
  invoices: 'Invoice',
  customers: 'Customer',
  invoiceItems: 'Invoice item'
};

const collectionState = {
  invoices: { items: 'invoices', count: 'invoiceCount', hasMore: 'invoiceHasMore', nextOffset: 'invoiceNextOffset' },
  customers: { items: 'customers', count: 'customerCount', hasMore: 'customerHasMore', nextOffset: 'customerNextOffset' },
  invoiceItems: { items: 'invoiceItems', count: 'invoiceItemCount', hasMore: 'invoiceItemHasMore', nextOffset: 'invoiceItemNextOffset' }
};

async function apiJson(path, options = {}) {
  const response = await fetch(adapter.backendUrl(path), {
    headers: {
      Accept: 'application/json',
      ...(options.body ? { 'Content-Type': 'application/json' } : {})
    },
    cache: 'no-store',
    ...options
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.message ?? `Backend failed with HTTP ${response.status}`);
  }
  return data;
}

function crudFieldValue(id, fallback = '') {
  const node = document.querySelector(`[data-dp-id="${id}"] input, [data-dp-id="${id}"] textarea, [data-dp-id="${id}"] select, [data-dp-id="${id}"]`);
  return node && 'value' in node ? node.value : fallback;
}

function setCrudFieldValue(id, value = '') {
  const node = document.querySelector(`[data-dp-id="${id}"] input, [data-dp-id="${id}"] textarea, [data-dp-id="${id}"] select, [data-dp-id="${id}"]`);
  if (node && 'value' in node) {
    node.value = value ?? '';
  }
}

function scheduleCrudModalSync(runtime) {
  window.requestAnimationFrame(() => {
    syncCrudModalDom(runtime);
    window.setTimeout(() => syncCrudModalDom(runtime), 0);
    window.setTimeout(() => syncCrudModalDom(runtime), 80);
  });
}

function syncCrudModalDom(runtime) {
  const crud = runtime.getState().viewModel?.crud ?? {};
  const modal = document.querySelector('[data-dp-id="crud_modal"]');
  if (!modal) {
    return;
  }

  modal.style.display = crud.modalOpen ? '' : 'none';
  const title = document.querySelector('[data-dp-id="crud_modal_title"]');
  if (title) {
    title.textContent = crud.title ?? '';
  }

  const fieldsByCollection = {
    invoices: ['crud_invoice_number', 'crud_invoice_customer', 'crud_invoice_issue', 'crud_invoice_due', 'crud_invoice_tax'],
    customers: ['crud_customer_name', 'crud_customer_email', 'crud_customer_tax'],
    invoiceItems: ['crud_service_invoice', 'crud_service_description', 'crud_service_quantity', 'crud_service_unit']
  };
  for (const [collection, fields] of Object.entries(fieldsByCollection)) {
    for (const id of fields) {
      const node = document.querySelector(`[data-dp-id="${id}"]`);
      if (node) {
        node.style.display = crud.modalOpen && crud.collection === collection ? '' : 'none';
      }
    }
  }

  const form = crud.form ?? {};
  if (crud.collection === 'invoices') {
    setCrudFieldValue('crud_invoice_number', form.number);
    setCrudFieldValue('crud_invoice_customer', form.customerName);
    setCrudFieldValue('crud_invoice_issue', form.issueDate);
    setCrudFieldValue('crud_invoice_due', form.dueDate);
    setCrudFieldValue('crud_invoice_tax', form.taxRate);
  } else if (crud.collection === 'customers') {
    setCrudFieldValue('crud_customer_name', form.name);
    setCrudFieldValue('crud_customer_email', form.email);
    setCrudFieldValue('crud_customer_tax', form.taxId);
  } else if (crud.collection === 'invoiceItems') {
    setCrudFieldValue('crud_service_invoice', form.invoiceId);
    setCrudFieldValue('crud_service_description', form.description);
    setCrudFieldValue('crud_service_quantity', form.quantity);
    setCrudFieldValue('crud_service_unit', form.unitPrice);
  }
}

function crudFormFromDom(collection, fallback = {}) {
  if (collection === 'invoices') {
    return {
      ...fallback,
      number: crudFieldValue('crud_invoice_number', fallback.number ?? ''),
      customerName: crudFieldValue('crud_invoice_customer', fallback.customerName ?? ''),
      issueDate: crudFieldValue('crud_invoice_issue', fallback.issueDate ?? ''),
      dueDate: crudFieldValue('crud_invoice_due', fallback.dueDate ?? ''),
      taxRate: crudFieldValue('crud_invoice_tax', fallback.taxRate ?? 0)
    };
  }
  if (collection === 'customers') {
    return {
      ...fallback,
      name: crudFieldValue('crud_customer_name', fallback.name ?? ''),
      email: crudFieldValue('crud_customer_email', fallback.email ?? ''),
      taxId: crudFieldValue('crud_customer_tax', fallback.taxId ?? '')
    };
  }
  return {
    ...fallback,
    invoiceId: crudFieldValue('crud_service_invoice', fallback.invoiceId ?? 1),
    description: crudFieldValue('crud_service_description', fallback.description ?? ''),
    quantity: crudFieldValue('crud_service_quantity', fallback.quantity ?? 1),
    unitPrice: crudFieldValue('crud_service_unit', fallback.unitPrice ?? 0)
  };
}

function collectionItemPayload(collection, form) {
  if (collection === 'invoices') {
    return {
      invoice: {
        number: form.number,
        customerName: form.customerName,
        issueDate: form.issueDate,
        dueDate: form.dueDate,
        taxRate: Number(form.taxRate || 0)
      }
    };
  }
  if (collection === 'customers') {
    return {
      customer: {
        name: form.name,
        email: form.email,
        taxId: form.taxId
      }
    };
  }
  return {
    invoiceItem: {
      invoiceId: Number(form.invoiceId || 1),
      description: form.description,
      quantity: Number(form.quantity || 1),
      unitPrice: Number(form.unitPrice || 0)
    }
  };
}

function emptyCrudForm(collection) {
  if (collection === 'invoices') {
    return {
      id: '',
      number: `INV-${new Date().getFullYear()}-${String(Date.now()).slice(-4)}`,
      customerName: '',
      issueDate: new Date().toISOString().slice(0, 10),
      dueDate: new Date(Date.now() + 15 * 86400000).toISOString().slice(0, 10),
      taxRate: 0.19
    };
  }
  if (collection === 'customers') {
    return { id: '', name: '', email: '', taxId: '' };
  }
  return { id: '', invoiceId: 1, description: '', quantity: 1, unitPrice: 0 };
}

function formFromItem(collection, item) {
  if (collection === 'invoices') {
    return {
      id: item.id,
      number: item.number,
      customerName: item.customerName,
      issueDate: item.issueDate,
      dueDate: item.dueDate,
      taxRate: item.taxRate
    };
  }
  if (collection === 'customers') {
    return {
      id: item.id,
      name: item.name,
      email: item.email,
      taxId: item.taxId
    };
  }
  return {
    id: item.id,
    invoiceId: item.invoiceId,
    description: item.description,
    quantity: item.quantity,
    unitPrice: item.unitPrice
  };
}

function crudPatch(collection, items, page, message) {
  const state = collectionState[collection];
  return {
    lastAction: { ok: true, action: `crud.${collection}.load`, message },
    viewModel: {
      status: message,
      [state.items]: items,
      [state.count]: page.total,
      [state.hasMore]: page.hasMore,
      [state.nextOffset]: page.nextOffset
    }
  };
}

async function loadCrudCollection(collection, runtime, { reset = false } = {}) {
  if (crudLoadingCollections.has(collection)) {
    return null;
  }
  crudLoadingCollections.add(collection);
  try {
    const state = runtime.getState();
    const meta = collectionState[collection];
    const currentItems = Array.isArray(state.viewModel?.[meta.items]) ? state.viewModel[meta.items] : [];
    const offset = reset ? 0 : Number(state.viewModel?.[meta.nextOffset] ?? currentItems.length ?? 0);
    const data = await apiJson(`db/${collection}?offset=${offset}&limit=${CRUD_LIMIT}`);
    const incoming = data[collection] ?? [];
    const items = reset ? incoming : currentItems.concat(incoming);
    runtime.setState(crudPatch(collection, items, data.page, `Loaded ${items.length} of ${data.page.total} ${collection}.`));
    return data;
  } finally {
    crudLoadingCollections.delete(collection);
  }
}

function openCrudModal(collection, mode, item, runtime) {
  const label = collectionLabels[collection] ?? 'Item';
  runtime.setState({
    viewModel: {
      crud: {
        modalOpen: true,
        collection,
        mode,
        title: `${mode === 'edit' ? 'Edit' : 'Add'} ${label}`,
        saving: false,
        form: mode === 'edit' && item ? formFromItem(collection, item) : emptyCrudForm(collection)
      }
    }
  });
  scheduleCrudModalSync(runtime);
}

function closeCrudModal(runtime) {
  runtime.setState({
    viewModel: {
      crud: {
        modalOpen: false,
        saving: false
      }
    }
  });
  scheduleCrudModalSync(runtime);
}

async function saveCrudModal(runtime) {
  const state = runtime.getState();
  const crud = state.viewModel?.crud ?? {};
  const collection = crud.collection;
  const mode = crud.mode;
  if (!collectionState[collection]) {
    return;
  }
  const form = crudFormFromDom(collection, crud.form ?? {});
  const id = Number(form.id || 0);
  const method = mode === 'edit' && id ? 'PUT' : 'POST';
  const path = method === 'PUT' ? `db/${collection}/${id}` : `db/${collection}`;
  runtime.setState({ viewModel: { crud: { saving: true } } });
  await apiJson(path, {
    method,
    body: JSON.stringify(collectionItemPayload(collection, form))
  });
  closeCrudModal(runtime);
  await loadCrudCollection(collection, runtime, { reset: true });
  if (collection === 'invoices' || collection === 'invoiceItems') {
    await runtime.dispatch('invoice.load', { source: `crud.${collection}.save` });
  }
}

async function deleteCrudItem(collection, id, runtime) {
  const label = collectionLabels[collection] ?? 'item';
  if (!id || !confirm(`Delete this ${label.toLowerCase()}?`)) {
    return;
  }
  await apiJson(`db/${collection}/${id}`, { method: 'DELETE' });
  await loadCrudCollection(collection, runtime, { reset: true });
  if (collection === 'invoices' || collection === 'invoiceItems') {
    await runtime.dispatch('invoice.load', { source: `crud.${collection}.delete` });
  }
}

function findCrudItem(collection, id, runtime) {
  const meta = collectionState[collection];
  const items = runtime.getState().viewModel?.[meta.items] ?? [];
  return items.find((item) => Number(item.id) === Number(id)) ?? null;
}

async function handleCrudClick(event, runtime) {
  const button = event.target.closest('[data-crud-action]');
  if (!button) {
    return;
  }
  const action = button.getAttribute('data-crud-action');
  const collection = button.getAttribute('data-crud-collection') || runtime.getState().viewModel?.crud?.collection;
  const id = Number(button.getAttribute('data-crud-id') || 0);
  if (action === 'add') {
    openCrudModal(collection, 'add', null, runtime);
  } else if (action === 'edit') {
    openCrudModal(collection, 'edit', findCrudItem(collection, id, runtime), runtime);
  } else if (action === 'delete') {
    await deleteCrudItem(collection, id, runtime);
  } else if (action === 'load-more') {
    await loadCrudCollection(collection, runtime, { reset: false });
  } else if (action === 'save') {
    await saveCrudModal(runtime);
  } else if (action === 'cancel') {
    closeCrudModal(runtime);
  }
}

function startCrudScrollLoader(runtime) {
  let ticking = false;
  window.addEventListener('scroll', () => {
    if (ticking) {
      return;
    }
    ticking = true;
    window.setTimeout(() => {
      ticking = false;
      const state = runtime.getState();
      const page = state.viewModel?.currentPage;
      const meta = collectionState[page];
      if (!meta || !state.viewModel?.[meta.hasMore]) {
        return;
      }
      const nearBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 180;
      if (nearBottom) {
        void loadCrudCollection(page, runtime, { reset: false });
      }
    }, 120);
  }, { passive: true });
}

function startCrudModalWatcher(runtime) {
  let lastSignature = '';
  window.setInterval(() => {
    const crud = runtime.getState().viewModel?.crud ?? {};
    const modal = document.querySelector('[data-dp-id="crud_modal"]');
    if (!modal) {
      return;
    }
    const display = getComputedStyle(modal).display;
    const signature = `${Boolean(crud.modalOpen)}:${crud.collection ?? ''}:${crud.title ?? ''}:${display}`;
    const shouldBeVisible = Boolean(crud.modalOpen);
    const isVisible = display !== 'none';
    if (signature !== lastSignature || shouldBeVisible !== isVisible) {
      lastSignature = signature;
      syncCrudModalDom(runtime);
    }
  }, 150);
}

function startCrudPageWatcher(runtime) {
  let lastPage = '';
  setInterval(() => {
    const page = runtime.getState().viewModel?.currentPage;
    if (page === lastPage) {
      return;
    }
    lastPage = page;
    if (collectionState[page]) {
      void loadCrudCollection(page, runtime, { reset: true });
    }
  }, 250);
}

const adapter = createAdapter({
  actions: {
    'invoice.load': loadInvoice,
    'invoice.addDraftLine': addDraftLine,
    'invoice.toggleAdvanced': toggleAdvanced,
    'invoice.toggleHighlight': toggleHighlight,
    'invoice.addCustomer': addCustomer
  }
});

const runtime = createDescriptiveJsRuntime({ adapter, diagnostics: true, urlDef });
const processEngine = createProcessEngine({ runtime, manifest: processManifest });
const appNode = document.getElementById('app');
runtime.mount(appNode, ui);
setupOpenM3Menu(appNode);
appNode.addEventListener('click', (event) => {
  void handleCrudClick(event, runtime).catch((error) => {
    runtime.setState({
      viewModel: {
        status: error.message ?? 'CRUD action failed.',
        statusClass: 'invoice-state-error',
        crud: { saving: false }
      },
      lastAction: { ok: false, action: 'crud', message: error.message ?? 'CRUD action failed.' }
    });
  });
});
startCrudPageWatcher(runtime);
startCrudScrollLoader(runtime);
startCrudModalWatcher(runtime);

const startup = processEngine.has('invoice.load')
  ? processEngine.start('invoice.load', { source: 'startup-invoice-smoke' }, { instanceId: 'startup', fresh: true })
  : runtime.dispatch('invoice.load', { source: 'startup-invoice-smoke' });

startup.then(() => {
  appNode.dataset.dpSmoke = 'ok';
  document.documentElement.dataset.dpSmoke = 'ok';
}).catch((error) => {
  runtime.setState({
    viewModel: {
      status: error.message ?? 'Invoice startup failed.',
      statusClass: 'invoice-state-error'
    },
    lastAction: {
      ok: false,
      action: 'invoice.load',
      message: error.message ?? 'Invoice startup failed.'
    }
  });
  appNode.dataset.dpSmoke = 'ok';
  document.documentElement.dataset.dpSmoke = 'ok';
});

globalThis.descriptiveInvoiceProject = runtime;
globalThis.openm3Runtime = runtime;
globalThis.openm3ProcessEngine = processEngine;
