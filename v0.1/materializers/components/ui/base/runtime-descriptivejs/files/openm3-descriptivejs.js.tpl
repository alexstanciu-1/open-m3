import { DNode } from './core/dnode.js';
import { DLib } from './core/main.js';

export function createDescriptiveJsRuntime(options = {}) {
  const adapter = options.adapter ?? createNoopAdapter();
  const diagnosticsEnabled = options.diagnostics === true;
  const diagnostics = [];
  let rootNode = null;
  let rootContext = null;
  let urlRuntime = null;
  let mountedUiIr = null;
  let currentPageId = null;
  let currentPageContext = null;
  const pageTemplateCache = new Map();
  let state = structuredCloneSafe(options.state ?? options.initialState ?? {});

  async function dispatch(actionName, payload = {}) {
    state = deepMerge(state, readProxyState());
    if (actionName === 'openm3.navigate') {
      const response = navigate(payload?.state ?? payload?.route ?? payload?.id, payload ?? {});
      record(response.ok ? 'info' : 'warn', 'Navigation action completed', response);
      return response;
    }
    record('info', 'Dispatch action', { action: actionName, payload });
    const response = await adapter.invoke(actionName, payload, { getState, setState });
    const statusPatch = {
      lastAction: response,
      viewModel: {
        status: response.message ?? `Action ${actionName} completed.`
      }
    };
    state = deepMerge(state, statusPatch);
    state = deepMerge(state, response.statePatch ?? response.state ?? {});
    syncState();
    record('info', 'Action completed', response);
    return response;
  }

  function mount(domNode, uiIr) {
    if (!domNode) {
      throw new Error('createDescriptiveJsRuntime.mount requires a DOM node.');
    }
    if (!uiIr || typeof uiIr !== 'object' || !uiIr.root) {
      throw new Error('createDescriptiveJsRuntime.mount requires a UI IR with a root node.');
    }

    unmount();
    rootNode = domNode;
    mountedUiIr = uiIr;
    state = deepMerge(state, {
      viewModel: structuredCloneSafe(uiIr.viewModel ?? uiIr.model ?? {})
    });
    resetDescriptiveJsRoot();
    rootNode.replaceChildren(renderNode(uiIr.root, dispatch, uiIr.components ?? {}, {}));
    urlRuntime = createOpenM3UrlRuntime({
      urlDef: options.urlDef ?? uiIr.urlDef ?? { states: uiIr.uiStates ?? {} },
      getState,
      applyState: applyUrlState,
      record
    });
    urlRuntime.start();
    if (diagnosticsEnabled && rootNode.firstElementChild) {
      rootNode.firstElementChild.appendChild(renderDiagnosticsPanel());
    }
    rootContext = new DNode();
    rootContext.init(rootNode.firstElementChild, undefined, undefined, true, rootContext);
    syncState();
    void ensureCurrentPageTemplate();
    record('info', 'Mounted UI with DescriptiveJS MVVM', { ui: uiIr.ui, adapter: adapter.kind });
  }

  function unmount() {
    if (rootNode) {
      rootNode.replaceChildren();
    }
    rootNode = null;
    rootContext = null;
    mountedUiIr = null;
    currentPageId = null;
    currentPageContext = null;
    if (urlRuntime) {
      urlRuntime.stop();
      urlRuntime = null;
    }
  }

  function navigate(stateId, options = {}) {
    if (!urlRuntime) {
      return { ok: false, action: 'openm3.navigate', message: 'URL runtime is not mounted.' };
    }
    return urlRuntime.navigate(stateId, options);
  }

  function applyUrlState(routeState) {
    state = deepMerge(state, {
      route: routeState,
      viewModel: {
        currentPage: routeState.id,
        currentPageTitle: routeState.title ?? routeState.id,
        currentPath: routeState.path ?? '',
        currentParams: routeState.params ?? {}
      }
    });
    if (routeState.title) {
      document.title = routeState.title;
    }
    syncState();
    syncNavigationState(routeState.id);
    void ensureCurrentPageTemplate();
  }

  async function ensureCurrentPageTemplate() {
    if (!rootNode || !rootContext || !mountedUiIr?.pageTemplates) {
      return;
    }
    const pageId = state?.viewModel?.currentPage ?? state?.route?.id;
    const templateInfo = pageId ? mountedUiIr.pageTemplates[pageId] : null;
    const outlet = rootNode.querySelector('[data-openm3-page-outlet]');
    if (!outlet || !templateInfo?.src) {
      return;
    }
    if (currentPageId === pageId && outlet.childElementCount > 0) {
      return;
    }

    currentPageId = pageId;
    currentPageContext = null;
    outlet.replaceChildren(renderPageLoading(pageId));
    try {
      let pageTemplate = pageTemplateCache.get(pageId);
      if (!pageTemplate) {
        const templateUrl = new URL(templateInfo.src, document.baseURI).href;
        const imported = await import(templateUrl);
        pageTemplate = imported.default ?? imported;
        pageTemplateCache.set(pageId, pageTemplate);
        record('info', 'Loaded UI page template on demand', { page: pageId, src: templateInfo.src, url: templateUrl });
      }
      if (currentPageId !== pageId) {
        return;
      }
      const root = pageTemplate.root ?? pageTemplate;
      outlet.replaceChildren(renderNode(root, dispatch, mountedUiIr.components ?? {}, {}));
      if (outlet.firstElementChild) {
        currentPageContext = new DNode();
        currentPageContext.init(outlet.firstElementChild, undefined, undefined, true, rootContext);
        syncState();
      }
    } catch (error) {
      outlet.replaceChildren(renderPageError(pageId, error));
      record('error', 'Failed to load UI page template', { page: pageId, src: templateInfo.src, message: error?.message ?? String(error) });
    }
  }

  function syncNavigationState(activeStateId) {
    if (!rootNode || !activeStateId) {
      return;
    }
    for (const link of rootNode.querySelectorAll('.dp-link[data-dp-id^="nav_"]')) {
      const linkState = link.getAttribute('data-openm3-state') || link.dataset.dpId?.replace(/^nav_/, '');
      const active = linkState === activeStateId;
      link.classList.toggle('is-active', active);
      link.setAttribute('aria-current', active ? 'page' : 'false');
    }
  }

  function getState() {
    state = deepMerge(state, readProxyState());
    return structuredCloneSafe(state);
  }

  function setState(patch) {
    state = deepMerge(state, patch ?? {});
    syncState();
    record('info', 'State updated', patch ?? {});
  }

  function getDiagnostics() {
    return diagnostics.slice();
  }

  function syncState() {
    if (!rootContext) {
      return;
    }
    rootContext.setData({
      ...state,
      $openm3Dispatch: dispatch
    });
    renderDiagnostics();
  }

  function readProxyState() {
    if (!rootContext) {
      return {};
    }
    return plainProxyValue(rootContext.getData());
  }

  function record(level, message, data = null) {
    const entry = {
      level,
      message,
      data,
      time: new Date().toISOString()
    };
    diagnostics.push(entry);
    if (adapter.log) {
      adapter.log(level, message, data);
    }
    renderDiagnostics();
  }

  return {
    adapter,
    mount,
    unmount,
    dispatch,
    getState,
    setState,
    getDiagnostics,
    navigate
  };
}

function resetDescriptiveJsRoot() {
  DLib._id = 0;
  DLib.nodes = {};
  DLib.functions = {};
  DLib.exprs = {};
  DLib.$root = null;
  DLib.dom_listners = {};
  for (const eventName of DLib.listen_for) {
    DLib.dom_listners[eventName] = [];
    document.addEventListener(eventName, DLib.dom_event);
  }
}

function renderNode(node, dispatch, components = {}, scope = {}) {
  if (!node || typeof node !== 'object') {
    throw new Error('Invalid UI node.');
  }

  if (node.if) {
    const template = document.createElement('template');
    template.setAttribute('q-if', normalizeExpression(node.if, scope));
    const childNode = { ...node };
    delete childNode.if;
    template.content.appendChild(renderNode(childNode, dispatch, components, scope));
    return template;
  }

  if (node.type === 'include') {
    const componentName = node.component ?? node.name;
    const component = components[componentName];
    if (!component) {
      throw new Error(`Unknown UI component: ${componentName}`);
    }
    const componentRoot = component.root ?? component;
    const componentScope = { ...scope };
    for (const [name, value] of Object.entries(node.props ?? {})) {
      componentScope[name] = normalizeExpression(value, scope);
    }
    return renderNode(componentRoot, dispatch, components, componentScope);
  }

  if (node.type === 'branch') {
    const fragment = document.createDocumentFragment();
    const previousConditions = [];
    for (const branchCase of node.cases ?? []) {
      const wrapper = document.createElement('div');
      wrapper.className = 'dp-branch-case';
      const condition = branchCondition(branchCase, previousConditions, scope);
      wrapper.setAttribute('q-show', condition);
      const branchNode = branchCase.node ?? branchCase.root;
      if (branchNode) {
        wrapper.appendChild(renderNode(branchNode, dispatch, components, scope));
      }
      fragment.appendChild(wrapper);
      const ownCondition = branchCase.if ?? branchCase.elseIf ?? null;
      if (ownCondition) {
        previousConditions.push(normalizeExpression(ownCondition, scope));
      }
    }
    return fragment;
  }

  if (node.type === 'raw' || node.type === 'htmlFragment') {
    const template = document.createElement('template');
    template.innerHTML = String(node.html ?? node.markup ?? '');
    return template.content.cloneNode(true);
  }


  if (node.type === 'pageOutlet') {
    const element = document.createElement('section');
    element.className = 'dp-page-outlet';
    element.setAttribute('data-openm3-page-outlet', '');
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);
    element.textContent = node.placeholder ?? 'Loading page...';
    return element;
  }

  if (node.type === 'view') {
    const element = document.createElement('section');
    element.className = `dp-view dp-layout-${node.layout ?? 'stack'}`;
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);
    for (const child of node.children ?? []) {
      element.appendChild(renderNode(child, dispatch, components, scope));
    }
    return element;
  }

  if (node.type === 'text') {
    const element = document.createElement(node.variant === 'title' ? 'h1' : 'p');
    element.className = node.variant === 'title' ? 'dp-text dp-text-title' : 'dp-text';
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);
    const textExpression = bindingExpression(node.text, scope) ?? normalizeOptionalExpression(node.bind, scope);
    const htmlExpression = bindingExpression(node.html, scope);
    if (htmlExpression) {
      element.setAttribute('q-html', htmlExpression);
      element.textContent = node.placeholder ?? '';
    } else if (textExpression) {
      element.setAttribute('q-text', textExpression);
      element.textContent = node.placeholder ?? '';
    } else {
      element.textContent = staticValue(node.text) ?? node.value ?? node.placeholder ?? '';
    }
    return element;
  }

  if (node.type === 'input') {
    const element = document.createElement(node.multiline ? 'textarea' : 'input');
    if (!node.multiline) {
      element.type = node.inputType ?? 'text';
    }
    element.className = 'dp-input';
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);
    if (node.placeholder) {
      element.setAttribute('placeholder', node.placeholder);
    }
    if (node.label) {
      element.setAttribute('aria-label', node.label);
    }
    return element;
  }

  if (node.type === 'link') {
    const element = document.createElement('a');
    element.className = 'dp-link';
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);
    const targetState = node.state ?? node.route ?? node.to ?? node.href ?? '';
    const path = node.path ?? (targetState ? `./${targetState}` : '#');
    if (targetState) {
      element.setAttribute('data-openm3-state', targetState);
    }
    element.setAttribute('href', path === '' ? './' : path);
    const labelExpression = bindingExpression(node.label, scope) ?? bindingExpression(node.text, scope);
    if (labelExpression) {
      element.setAttribute('q-text', labelExpression);
      element.textContent = node.placeholder ?? '';
    } else {
      element.textContent = staticValue(node.label) ?? staticValue(node.text) ?? targetState ?? 'Link';
    }
    element.addEventListener('click', (event) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
        return;
      }
      if (targetState) {
        event.preventDefault();
        dispatch('openm3.navigate', { state: targetState, source: node.id ?? '', push: true });
      }
    });
    return element;
  }

  if (node.type === 'button') {
    const element = document.createElement('button');
    element.type = 'button';
    element.className = 'dp-button';
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);
    element.textContent = node.label ?? node.action ?? 'Action';
    return element;
  }

  if (node.type === 'list') {
    const element = document.createElement('div');
    element.className = 'dp-list';
    setNodeId(element, node);
    applyDeclarations(element, node, dispatch, scope);

    const template = document.createElement('template');
    const each = normalizeEach(node, scope);
    template.setAttribute('q-each', each.expression);
    const row = document.createElement('div');
    row.className = 'dp-list-item';
    for (const child of node.children ?? []) {
      row.appendChild(renderNode(child, dispatch, components, scope));
    }
    template.content.appendChild(row);
    element.appendChild(template);
    return element;
  }

  throw new Error(`Unsupported UI node type: ${node.type}`);
}


function renderPageLoading(pageId) {
  const element = document.createElement('p');
  element.className = 'dp-text dp-page-loading';
  element.textContent = `Loading ${pageId ?? 'page'}...`;
  return element;
}

function renderPageError(pageId, error) {
  const element = document.createElement('p');
  element.className = 'dp-text dp-page-error';
  element.textContent = `Unable to load ${pageId ?? 'page'}: ${error?.message ?? String(error)}`;
  return element;
}

function applyDeclarations(element, node, dispatch, scope = {}) {
  applyAttrs(element, node.attrs, scope);
  if (node.show) {
    element.setAttribute('q-show', normalizeExpression(node.show, scope));
  }
  if (node.if) {
    element.setAttribute('q-if', normalizeExpression(node.if, scope));
  }
  if (node.model) {
    element.setAttribute('q-model', normalizeExpression(node.model, scope));
  }
  const classExpression = classObjectExpression(node, scope);
  if (classExpression) {
    element.setAttribute(':class', classExpression);
  }
  if (node.style && typeof node.style === 'object' && !Array.isArray(node.style)) {
    element.setAttribute(':style', objectExpression(node.style, scope));
  }
  bindActions(element, node, dispatch);
}

function bindActions(element, node, dispatch) {
  const click = normalizeAction(node.on?.click ?? node.events?.click ?? node.action, node);
  if (!click) {
    return;
  }
  element.setAttribute('@click', `$openm3Dispatch(${JSON.stringify(click.action)}, ${JSON.stringify(click.payload)})`);
  element.addEventListener('click', () => dispatch(click.action, click.payload));
}

function normalizeAction(declaration, node) {
  if (!declaration) {
    return null;
  }
  if (typeof declaration === 'string') {
    return { action: declaration, payload: { source: node.id ?? '' } };
  }
  if (typeof declaration === 'object' && typeof declaration.action === 'string') {
    return {
      action: declaration.action,
      payload: declaration.payload ?? { source: node.id ?? '' }
    };
  }
  return null;
}

function normalizeEach(node, scope = {}) {
  const declaration = node.each ?? null;
  if (typeof declaration === 'string') {
    return { expression: normalizeExpression(declaration, scope) };
  }
  if (declaration && typeof declaration === 'object') {
    const item = declaration.item ?? declaration.as ?? 'item';
    const index = declaration.index ? `, ${declaration.index}` : '';
    return { expression: `${index ? `(${item}${index})` : item} in ${normalizeExpression(declaration.items, scope)}` };
  }
  return { expression: `${node.itemName ?? 'item'} in ${normalizeExpression(node.bind, scope)}` };
}

function bindingExpression(value, scope = {}) {
  if (typeof value === 'string') {
    return null;
  }
  if (value && typeof value === 'object' && typeof value.bind === 'string') {
    return normalizeExpression(value.bind, scope);
  }
  return null;
}

function staticValue(value) {
  return typeof value === 'string' ? value : null;
}

function normalizeOptionalExpression(value, scope = {}) {
  return value === undefined || value === null ? null : normalizeExpression(value, scope);
}

function normalizeExpression(value, scope = {}) {
  let expression;
  if (typeof value === 'string') {
    expression = value;
  } else if (value && typeof value === 'object' && typeof value.bind === 'string') {
    expression = value.bind;
  } else if (value && typeof value === 'object' && typeof value.expr === 'string') {
    expression = value.expr;
  } else {
    expression = String(value ?? '');
  }
  return applyExpressionScope(expression, scope);
}

function applyExpressionScope(expression, scope = {}) {
  let normalized = String(expression ?? '');
  for (const [name, scopedExpression] of Object.entries(scope)) {
    normalized = replaceScopedIdentifier(normalized, name, scopedExpression);
  }
  return normalized;
}

function replaceScopedIdentifier(expression, name, replacement) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  return expression.replace(new RegExp(`(^|[^\\w$.])${escaped}(?=$|[^\\w$])`, 'g'), (_match, prefix) => `${prefix}(${replacement})`);
}

function objectExpression(value, scope = {}) {
  const entries = Object.entries(value).map(([key, expression]) => `${JSON.stringify(key)}: (${normalizeExpression(expression, scope)})`);
  return `({${entries.join(', ')}})`;
}

function classObjectExpression(node, scope = {}) {
  const entries = [];
  if (node.class && typeof node.class === 'object' && !Array.isArray(node.class)) {
    for (const [key, expression] of Object.entries(node.class)) {
      entries.push([key, normalizeExpression(expression, scope)]);
    }
  }
  const className = node.className ?? node.classes;
  if (typeof className === 'string') {
    for (const classToken of className.split(/\s+/).filter(Boolean)) {
      entries.push([classToken, 'true']);
    }
  } else if (className) {
    entries.push([String(nextNumericClassKey(entries)), normalizeExpression(className, scope)]);
  }
  if (entries.length === 0) {
    return null;
  }
  return `({${entries.map(([key, expression]) => `${JSON.stringify(key)}: (${expression})`).join(', ')}})`;
}

function nextNumericClassKey(entries) {
  let key = 0;
  const used = new Set(entries.map(([entryKey]) => String(entryKey)));
  while (used.has(String(key))) {
    key += 1;
  }
  return key;
}

function applyAttrs(element, attrs, scope = {}) {
  if (!attrs || typeof attrs !== 'object' || Array.isArray(attrs)) {
    return;
  }
  for (const [name, value] of Object.entries(attrs)) {
    if (value && typeof value === 'object' && (typeof value.bind === 'string' || typeof value.expr === 'string')) {
      element.setAttribute(`:${name}`, normalizeExpression(value, scope));
    } else if (value === false || value === null || value === undefined) {
      continue;
    } else if (value === true) {
      element.setAttribute(name, '');
    } else {
      element.setAttribute(name, String(value));
    }
  }
}

function branchCondition(branchCase, previousConditions, scope = {}) {
  const own = branchCase.if ?? branchCase.elseIf ?? (branchCase.else ? 'true' : 'false');
  const guards = previousConditions.map((condition) => `!(${condition})`);
  guards.push(`(${normalizeExpression(own, scope)})`);
  return guards.join(' && ');
}

function setNodeId(element, node) {
  if (node.id) {
    element.dataset.dpId = node.id;
  }
}

function renderDiagnosticsPanel() {
  const details = document.createElement('details');
  details.className = 'dp-diagnostics';
  const summary = document.createElement('summary');
  summary.textContent = 'Runtime diagnostics';
  const pre = document.createElement('pre');
  pre.dataset.dpDiagnostics = 'log';
  details.append(summary, pre);
  return details;
}

function renderDiagnostics() {
  const pre = typeof document === 'undefined' ? null : document.querySelector('[data-dp-diagnostics="log"]');
  if (pre) {
    const runtime = globalThis.openm3Runtime ?? null;
    pre.textContent = JSON.stringify(runtime?.getDiagnostics ? runtime.getDiagnostics() : [], null, 2);
  }
}

function plainProxyValue(value, seen = new WeakSet()) {
  if (value === null || value === undefined) {
    return value;
  }
  if (typeof value === 'function') {
    return undefined;
  }
  if (typeof value !== 'object') {
    return value;
  }
  if (seen.has(value)) {
    return undefined;
  }
  seen.add(value);
  if (Array.isArray(value)) {
    return value.map((item) => plainProxyValue(item, seen));
  }
  const result = {};
  for (const [key, childValue] of Object.entries(value)) {
    if (key.startsWith('$')) {
      continue;
    }
    const plain = plainProxyValue(childValue, seen);
    if (plain !== undefined) {
      result[key] = plain;
    }
  }
  return result;
}


function createOpenM3UrlRuntime({ urlDef, getState, applyState, record }) {
  const states = normalizeUiStates(urlDef?.states ?? urlDef ?? {});
  let current = null;
  let listening = false;

  function start() {
    if (!states.length) {
      return;
    }
    if (!listening && typeof window !== 'undefined') {
      window.addEventListener('popstate', handlePopState);
      listening = true;
    }
    const initial = matchPath(currentRelativePath()) ?? defaultState();
    activate(initial.id, { replace: true, source: 'startup-url' });
  }

  function stop() {
    if (listening && typeof window !== 'undefined') {
      window.removeEventListener('popstate', handlePopState);
      listening = false;
    }
  }

  function navigate(stateId, options = {}) {
    return activate(stateId, options);
  }

  function activate(stateId, options = {}) {
    const found = findState(stateId) ?? matchPath(String(stateId ?? '')) ?? defaultState();
    if (!found) {
      return { ok: false, action: 'openm3.navigate', message: `Unknown UI state: ${stateId}` };
    }
    const params = { ...(found.params ?? {}), ...(options.params ?? {}) };
    const path = buildStatePath(found, params);
    const routeState = {
      id: found.id,
      path,
      title: found.title ?? found.id,
      view: found.view ?? found.id,
      params
    };
    current = routeState;
    applyState(routeState);
    if (typeof history !== 'undefined' && options.history !== false) {
      const url = path === '' ? './' : path;
      if (options.replace) {
        history.replaceState({ openm3State: routeState }, '', url);
      } else if (options.push !== false) {
        history.pushState({ openm3State: routeState }, '', url);
      }
    }
    return {
      ok: true,
      action: 'openm3.navigate',
      message: `Opened ${routeState.title}.`,
      route: routeState,
      statePatch: {
        route: routeState,
        viewModel: {
          currentPage: routeState.id,
          currentPageTitle: routeState.title,
          currentPath: routeState.path,
          currentParams: routeState.params
        }
      }
    };
  }

  function handlePopState() {
    const matched = matchPath(currentRelativePath()) ?? defaultState();
    if (matched) {
      activate(matched.id, { replace: true, history: false, source: 'popstate' });
    }
  }

  function findState(stateId) {
    return states.find((state) => state.id === stateId || state.name === stateId) ?? null;
  }

  function defaultState() {
    const snapshot = typeof getState === 'function' ? getState() : {};
    const preferred = snapshot?.viewModel?.currentPage;
    return findState(preferred) ?? states.find((state) => state.default === true) ?? states[0] ?? null;
  }

  function matchPath(path) {
    const normalized = normalizePath(path);
    for (const state of states) {
      const match = matchStatePath(state.path ?? state.id, normalized);
      if (match.ok) {
        return { ...state, params: match.params };
      }
    }
    return null;
  }

  return {
    start,
    stop,
    navigate,
    getCurrent: () => current ? structuredCloneSafe(current) : null
  };
}

function normalizeUiStates(value) {
  const entries = Array.isArray(value)
    ? value.map((state, index) => [state.id ?? state.name ?? `state_${index + 1}`, state])
    : Object.entries(value ?? {});
  return entries.map(([id, state]) => ({
    ...(state && typeof state === 'object' ? state : {}),
    id,
    path: normalizePath((state && typeof state === 'object' ? state.path : id) ?? id)
  }));
}

function currentRelativePath() {
  if (typeof location === 'undefined') {
    return '';
  }
  const base = new URL(document.baseURI);
  const currentUrl = new URL(location.href);
  let path = currentUrl.pathname;
  if (path.startsWith(base.pathname)) {
    path = path.slice(base.pathname.length);
  }
  return normalizePath(path + currentUrl.search);
}

function normalizePath(path) {
  return String(path ?? '')
    .replace(/^https?:\/\/[^/]+/i, '')
    .replace(/^\.\//, '')
    .replace(/^\//, '')
    .replace(/\/$/, '')
    .split('?')[0];
}

function matchStatePath(pattern, path) {
  const patternParts = normalizePath(pattern).split('/').filter(Boolean);
  const pathParts = normalizePath(path).split('/').filter(Boolean);
  if (patternParts.length !== pathParts.length) {
    return { ok: false, params: {} };
  }
  const params = {};
  for (let index = 0; index < patternParts.length; index += 1) {
    const patternPart = patternParts[index];
    const pathPart = pathParts[index];
    if (patternPart.startsWith(':')) {
      params[patternPart.slice(1)] = decodeURIComponent(pathPart);
      continue;
    }
    if (patternPart !== pathPart) {
      return { ok: false, params: {} };
    }
  }
  return { ok: true, params };
}

function buildStatePath(state, params = {}) {
  const path = normalizePath(state.path ?? state.id);
  return path.replace(/:([A-Za-z_][A-Za-z0-9_]*)/g, (_match, name) => encodeURIComponent(params[name] ?? ''));
}

function createNoopAdapter() {
  return {
    kind: 'noop',
    async invoke(actionName) {
      return {
        ok: true,
        action: actionName,
        message: `No adapter handled ${actionName}.`
      };
    }
  };
}

function deepMerge(base, patch) {
  if (!patch || typeof patch !== 'object' || Array.isArray(patch)) {
    return structuredCloneSafe(patch);
  }
  const result = structuredCloneSafe(base ?? {});
  for (const [key, value] of Object.entries(patch)) {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      result[key] = deepMerge(result[key] ?? {}, value);
    } else {
      result[key] = structuredCloneSafe(value);
    }
  }
  return result;
}

function structuredCloneSafe(value) {
  if (value === undefined) {
    return undefined;
  }
  if (typeof structuredClone === 'function') {
    try {
      return structuredClone(value);
    } catch (_error) {
      return JSON.parse(JSON.stringify(value));
    }
  }
  return JSON.parse(JSON.stringify(value));
}
