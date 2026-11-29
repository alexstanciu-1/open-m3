export function createRuntime(options = {}) {
  const adapter = options.adapter ?? createNoopAdapter();
  const diagnosticsEnabled = options.diagnostics === true;
  const diagnostics = [];
  const bindings = new Map();
  const listBindings = new Map();
  const baseState = normalizeInitialState(options.state ?? options.initialState);
  let rootNode = null;
  let state = structuredCloneSafe(baseState);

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

  function mount(domNode, uiIr) {
    if (!domNode) {
      throw new Error('runtime.mount requires a DOM node.');
    }
    if (!uiIr || typeof uiIr !== 'object' || !uiIr.root) {
      throw new Error('runtime.mount requires a UI IR with a root node.');
    }

    unmount();
    state = hydrateState(uiIr);
    rootNode = domNode;
    rootNode.replaceChildren(renderNode(uiIr.root));
    if (diagnosticsEnabled) {
      rootNode.firstElementChild.appendChild(renderDiagnosticsPanel());
    }
    updateBindings();
    record('info', 'Mounted UI', { ui: uiIr.ui, adapter: adapter.kind, bindings: bindings.size, lists: listBindings.size });
  }

  function unmount() {
    bindings.clear();
    listBindings.clear();
    if (rootNode) {
      rootNode.replaceChildren();
    }
  }

  async function dispatch(actionName, payload = {}) {
    record('info', 'Dispatch action', { action: actionName, payload });
    const response = await adapter.invoke(actionName, payload, { getState, setState });
    state = deepMerge(state, {
      lastAction: response,
      viewModel: {
        status: response.message ?? `Action ${actionName} completed.`
      }
    });
    state = deepMerge(state, response.statePatch ?? response.state ?? {});
    updateBindings();
    record('info', 'Action completed', response);
    return response;
  }

  function getState() {
    return structuredCloneSafe(state);
  }

  function setState(patch) {
    state = deepMerge(state, patch ?? {});
    updateBindings();
    record('info', 'State updated', patch ?? {});
  }

  function getDiagnostics() {
    return diagnostics.slice();
  }

  function hydrateState(uiIr) {
    return deepMerge(structuredCloneSafe(baseState), {
      viewModel: structuredCloneSafe(uiIr.viewModel ?? uiIr.model ?? {})
    });
  }

  function renderNode(node, scope = null) {
    if (!node || typeof node !== 'object') {
      throw new Error('Invalid UI node.');
    }

    if (node.type === 'view') {
      const element = document.createElement('section');
      element.className = `dp-view dp-layout-${node.layout ?? 'stack'}`;
      setNodeId(element, node);
      for (const child of node.children ?? []) {
        element.appendChild(renderNode(child, scope));
      }
      return element;
    }

    if (node.type === 'text') {
      const element = document.createElement(node.variant === 'title' ? 'h1' : 'p');
      element.className = node.variant === 'title' ? 'dp-text dp-text-title' : 'dp-text';
      setNodeId(element, node);
      if (node.bind) {
        element.classList.add('dp-bound-text');
        if (scope) {
          element.textContent = readScopedPath(state, node.bind, scope) ?? node.placeholder ?? '';
        } else {
          bindings.set(node.id ?? `binding:${bindings.size + 1}`, { element, path: node.bind, placeholder: node.placeholder ?? '' });
        }
      }
      if (!node.bind) {
        element.textContent = node.value ?? node.placeholder ?? '';
      }
      return element;
    }

    if (node.type === 'button') {
      const element = document.createElement('button');
      element.type = 'button';
      element.className = 'dp-button';
      setNodeId(element, node);
      element.textContent = node.label ?? node.action ?? 'Action';
      element.addEventListener('click', () => dispatch(node.action, { source: node.id }));
      return element;
    }

    if (node.type === 'list') {
      const element = document.createElement('div');
      element.className = 'dp-list';
      setNodeId(element, node);
      listBindings.set(node.id ?? `list:${listBindings.size + 1}`, {
        element,
        path: node.bind,
        itemName: node.itemName ?? 'item',
        children: node.children ?? [],
        empty: node.empty ?? 'No items.'
      });
      return element;
    }

    throw new Error(`Unsupported UI node type: ${node.type}`);
  }

  function setNodeId(element, node) {
    if (node.id) {
      element.dataset.dpId = node.id;
    }
  }

  function updateBindings() {
    updateLists();
    for (const binding of bindings.values()) {
      const value = readPath(state, binding.path);
      binding.element.textContent = value ?? binding.placeholder;
    }
  }

  function updateLists() {
    for (const binding of listBindings.values()) {
      const items = readPath(state, binding.path);
      binding.element.replaceChildren();
      if (!Array.isArray(items) || items.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'dp-text dp-list-empty';
        empty.textContent = binding.empty;
        binding.element.appendChild(empty);
        continue;
      }
      for (const item of items) {
        const row = document.createElement('div');
        row.className = 'dp-list-item';
        const scope = { [binding.itemName]: item };
        for (const child of binding.children) {
          row.appendChild(renderNode(child, scope));
        }
        binding.element.appendChild(row);
      }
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
    if (!rootNode) {
      return;
    }
    const pre = rootNode.querySelector('[data-dp-diagnostics="log"]');
    if (pre) {
      pre.textContent = JSON.stringify(diagnostics, null, 2);
    }
  }

  return {
    mount,
    unmount,
    dispatch,
    getState,
    setState,
    getDiagnostics
  };
}

export function createProcessEngine(options = {}) {
  const definitions = normalizeProcessDefinitions(options.definitions ?? options.manifest?.processes ?? {});
  const runtime = options.runtime ?? null;
  const adapter = options.adapter ?? runtime?.adapter ?? null;
  const store = options.store ?? createLocalProcessStore(options.storagePrefix ?? '@openm3.process');
  const log = options.log ?? ((level, message, data = null) => {
    if (adapter?.log) {
      adapter.log(level, message, data);
    }
  });

  function has(processId) {
    return Boolean(definitions[processId]);
  }

  async function start(processId, input = {}, options = {}) {
    const definition = requireProcess(processId);
    const id = String(options.instanceId ?? deriveProcessId(definition, input));
    const key = `${processId}?${id}`;
    const existing = options.fresh ? null : store.load(key);
    const instance = existing ?? {
      id,
      key,
      process: processId,
      status: 'created',
      data: structuredCloneSafe(definition.data ?? {}),
      input: structuredCloneSafe(input),
      return: structuredCloneSafe(definition.return ?? {}),
      steps: {}
    };
    if (options.resumeAt) {
      return runLoop(instance, options.resumeAt, input, { triggerKey: options.triggerKey ?? null });
    }
    return runLoop(instance, existing?.path ?? '', input, { triggerKey: null });
  }

  async function resume(resumeKey, input = {}) {
    const wait = store.loadWait(resumeKey);
    if (wait) {
      return start(wait.process, input, {
        instanceId: wait.instanceId,
        resumeAt: wait.step,
        triggerKey: resumeKey
      });
    }
    const schedule = store.loadSchedule(resumeKey);
    if (schedule) {
      return start(schedule.process, input, {
        instanceId: schedule.instanceId,
        resumeAt: schedule.step,
        triggerKey: resumeKey,
        scheduleKey: resumeKey
      });
    }
    throw new Error(`Unknown process resume key: ${resumeKey}`);
  }

  function waits() {
    return store.listWaits();
  }

  function schedules() {
    return store.listSchedules();
  }

  function dueSchedules(now = new Date()) {
    const timestamp = toTimestamp(now);
    return schedules().filter((entry) => {
      const runAt = Date.parse(entry.value?.runAt ?? '');
      return Number.isFinite(runAt) && runAt <= timestamp;
    });
  }

  function remove(processId, instanceId) {
    store.remove(`${processId}?${instanceId}`);
  }

  async function runLoop(instance, startPath = '', input = {}, context = {}) {
    const processDefinition = requireProcess(instance.process);
    let currentPath = startPath ?? '';
    let action = 'run';
    const initialPath = currentPath;
    instance.status = 'running';

    while (action) {
      const stepDefinition = getStepDefinition(processDefinition, currentPath);
      if (!stepDefinition) {
        throw new Error(`Unable to resolve process step: ${instance.process}:${currentPath}`);
      }
      const step = ensureStep(instance, currentPath);
      step.input = structuredCloneSafe(input ?? {});

      if (action === 'run') {
        if (!testStep(stepDefinition, instance, step)) {
          action = 'finish-no-run';
          continue;
        }

        instance.path = currentPath;
        store.save(instance);

        if (stepDefinition.wait && (!context.triggerKey || initialPath !== currentPath)) {
          const waitKey = store.saveWait(instance, currentPath, stepDefinition.wait);
          instance.status = 'waiting';
          instance.wait = { key: waitKey, step: currentPath, definition: stepDefinition.wait };
          store.save(instance);
          log('info', 'Process waiting', { process: instance.process, key: instance.key, step: currentPath, waitKey });
          return structuredCloneSafe(instance);
        }

        if (stepDefinition.schedule && (!context.triggerKey || initialPath !== currentPath)) {
          const schedule = normalizeSchedule(stepDefinition.schedule);
          const scheduleKey = store.saveSchedule(instance, currentPath, schedule);
          instance.status = 'scheduled';
          instance.schedule = { key: scheduleKey, step: currentPath, definition: schedule, runAt: schedule.runAt };
          store.save(instance);
          log('info', 'Process scheduled', { process: instance.process, key: instance.key, step: currentPath, scheduleKey, runAt: schedule.runAt });
          return structuredCloneSafe(instance);
        }

        if (stepDefinition.run) {
          await executeRun(stepDefinition.run, instance, step, currentPath);
          if (context.triggerKey && initialPath === currentPath) {
            store.removeWait(context.triggerKey);
            store.removeSchedule(context.triggerKey);
          }
        }

        if (stepDefinition.goto) {
          currentPath = siblingPath(currentPath, stepDefinition.goto);
          action = 'run';
          continue;
        }

        const firstChild = firstStepName(stepDefinition.steps);
        if (firstChild) {
          currentPath = currentPath ? `${currentPath}.${firstChild}` : firstChild;
          action = 'run';
        } else {
          action = 'finish';
        }
        continue;
      }

      if (action === 'finish' || action === 'finish-no-run') {
        if (action === 'finish' && stepDefinition.finish) {
          await executeRun(stepDefinition.finish, instance, step, currentPath);
        }
        const next = nextSiblingPath(processDefinition, currentPath);
        if (next) {
          currentPath = next;
          action = 'run';
          continue;
        }
        const parent = parentPath(currentPath);
        if (parent !== null) {
          currentPath = parent;
          action = 'finish';
          continue;
        }
        instance.status = 'finished';
        instance.path = currentPath;
        store.save(instance);
        log('info', 'Process finished', { process: instance.process, key: instance.key });
        return structuredCloneSafe(instance);
      }
    }
    return structuredCloneSafe(instance);
  }

  async function executeRun(runDefinition, instance, step, path) {
    if (typeof runDefinition === 'string') {
      runDefinition = { action: runDefinition };
    }
    if (!runDefinition || typeof runDefinition !== 'object') {
      return null;
    }
    if (runDefinition.action) {
      if (!runtime?.dispatch) {
        throw new Error(`Process step ${path} requires runtime.dispatch for action ${runDefinition.action}.`);
      }
      const payload = deepMerge(structuredCloneSafe(runDefinition.payload ?? {}), {
        process: { id: instance.process, instanceId: instance.id, key: instance.key, step: path },
        input: structuredCloneSafe(step.input ?? {})
      });
      return runtime.dispatch(runDefinition.action, payload);
    }
    if (runDefinition.statePatch && runtime?.setState) {
      runtime.setState(runDefinition.statePatch);
    }
    return null;
  }

  function requireProcess(processId) {
    const definition = definitions[processId];
    if (!definition) {
      throw new Error(`Unknown process: ${processId}`);
    }
    return definition;
  }

  return { has, start, resume, waits, schedules, dueSchedules, remove };
}

export function createLocalProcessStore(prefix = '@openm3.process') {
  const memory = new Map();
  const storage = globalThis.localStorage ?? null;

  function get(key) {
    if (storage) {
      const raw = storage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    }
    return memory.has(key) ? structuredCloneSafe(memory.get(key)) : null;
  }

  function set(key, value) {
    if (storage) {
      storage.setItem(key, JSON.stringify(value));
      return;
    }
    memory.set(key, structuredCloneSafe(value));
  }

  function del(key) {
    if (storage) {
      storage.removeItem(key);
      return;
    }
    memory.delete(key);
  }

  return {
    save(instance) {
      set(`${prefix}:${instance.key}`, instance);
    },
    load(key) {
      return get(`${prefix}:${key}`);
    },
    remove(key) {
      del(`${prefix}:${key}`);
    },
    saveWait(instance, step, waitDefinition) {
      const waitKey = `${prefix}.wait:${instance.key}/${step}`;
      set(waitKey, { process: instance.process, instanceId: instance.id, key: instance.key, step, wait: waitDefinition });
      return waitKey;
    },
    loadWait(waitKey) {
      return get(waitKey);
    },
    removeWait(waitKey) {
      del(waitKey);
    },
    saveSchedule(instance, step, scheduleDefinition) {
      const scheduleKey = `${prefix}.schedule:${instance.key}/${step}`;
      set(scheduleKey, { process: instance.process, instanceId: instance.id, key: instance.key, step, schedule: scheduleDefinition, runAt: scheduleDefinition.runAt });
      return scheduleKey;
    },
    loadSchedule(scheduleKey) {
      return get(scheduleKey);
    },
    removeSchedule(scheduleKey) {
      del(scheduleKey);
    },
    listSchedules() {
      const schedules = [];
      if (!storage) {
        for (const [key, value] of memory.entries()) {
          if (key.startsWith(`${prefix}.schedule:`)) {
            schedules.push({ key, value: structuredCloneSafe(value) });
          }
        }
        return schedules;
      }
      for (let index = 0; index < storage.length; index++) {
        const key = storage.key(index);
        if (key && key.startsWith(`${prefix}.schedule:`)) {
          schedules.push({ key, value: get(key) });
        }
      }
      return schedules;
    },
    listWaits() {
      const waits = [];
      if (!storage) {
        for (const [key, value] of memory.entries()) {
          if (key.startsWith(`${prefix}.wait:`)) {
            waits.push({ key, value: structuredCloneSafe(value) });
          }
        }
        return waits;
      }
      for (let index = 0; index < storage.length; index++) {
        const key = storage.key(index);
        if (key && key.startsWith(`${prefix}.wait:`)) {
          waits.push({ key, value: get(key) });
        }
      }
      return waits;
    }
  };
}

function normalizeSchedule(scheduleDefinition) {
  const schedule = typeof scheduleDefinition === 'string' ? { runAt: scheduleDefinition } : { ...(scheduleDefinition ?? {}) };
  if (!schedule.runAt) {
    if (schedule.delaySeconds !== undefined) {
      schedule.runAt = new Date(Date.now() + Number(schedule.delaySeconds) * 1000).toISOString();
    } else if (schedule.delayMs !== undefined) {
      schedule.runAt = new Date(Date.now() + Number(schedule.delayMs)).toISOString();
    } else {
      throw new Error('Process schedule requires runAt, delaySeconds, or delayMs.');
    }
  }
  const timestamp = Date.parse(schedule.runAt);
  if (!Number.isFinite(timestamp)) {
    throw new Error(`Invalid process schedule runAt: ${schedule.runAt}`);
  }
  schedule.runAt = new Date(timestamp).toISOString();
  return schedule;
}

function toTimestamp(value) {
  if (value instanceof Date) {
    return value.getTime();
  }
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? timestamp : Date.now();
}

function normalizeProcessDefinitions(processes) {
  const normalized = {};
  for (const [key, definition] of Object.entries(processes ?? {})) {
    const processId = definition.process ?? key;
    normalized[processId] = definition;
  }
  return normalized;
}

function deriveProcessId(definition, input) {
  const identity = definition.identity ?? {};
  if (identity.from) {
    const value = readPath({ input }, identity.from);
    if (value !== null && value !== undefined && value !== '') {
      return value;
    }
  }
  if (identity.strategy === 'singleton') {
    return 'singleton';
  }
  return JSON.stringify(input ?? {});
}

function getStepDefinition(processDefinition, path) {
  if (!path) {
    return processDefinition;
  }
  const parts = String(path).split('.').filter(Boolean);
  let current = processDefinition;
  for (const part of parts) {
    current = current?.steps?.[part];
  }
  return current ?? null;
}

function ensureStep(instance, path) {
  if (!path) {
    return instance;
  }
  const parts = String(path).split('.').filter(Boolean);
  let current = instance;
  for (const part of parts) {
    current.steps = current.steps ?? {};
    current.steps[part] = current.steps[part] ?? { tag: part, data: {}, input: {}, return: {}, steps: {} };
    current = current.steps[part];
  }
  return current;
}

function testStep(stepDefinition, instance, step) {
  const test = stepDefinition.test ?? stepDefinition.when;
  if (!test) {
    return true;
  }
  if (test.path) {
    const value = readPath({ instance, step, input: step.input, data: step.data }, test.path);
    if (Object.hasOwn(test, 'equals')) {
      return value === test.equals;
    }
    if (Object.hasOwn(test, 'notEquals')) {
      return value !== test.notEquals;
    }
    return Boolean(value);
  }
  return true;
}

function firstStepName(steps) {
  if (!steps || typeof steps !== 'object') {
    return null;
  }
  return Object.keys(steps)[0] ?? null;
}

function nextSiblingPath(processDefinition, path) {
  const parent = parentPath(path);
  const tag = path ? String(path).split('.').filter(Boolean).at(-1) : null;
  if (!tag) {
    return null;
  }
  const parentDefinition = getStepDefinition(processDefinition, parent ?? '');
  const names = Object.keys(parentDefinition?.steps ?? {});
  const index = names.indexOf(tag);
  if (index < 0 || index + 1 >= names.length) {
    return null;
  }
  return parent ? `${parent}.${names[index + 1]}` : names[index + 1];
}

function siblingPath(path, sibling) {
  const parent = parentPath(path);
  return parent ? `${parent}.${sibling}` : sibling;
}

function parentPath(path) {
  if (!path) {
    return null;
  }
  const parts = String(path).split('.').filter(Boolean);
  parts.pop();
  return parts.length ? parts.join('.') : '';
}

function createNoopAdapter() {
  return {
    kind: 'noop',
    getCapabilities: () => ({}),
    invoke: async (actionName, payload) => ({ ok: true, action: actionName, payload }),
    log: () => {}
  };
}

function normalizeInitialState(initialState) {
  return deepMerge({ viewModel: {}, lastAction: null }, initialState ?? {});
}

function readScopedPath(state, path, scope) {
  const first = String(path ?? '').split('.')[0];
  if (scope && Object.hasOwn(scope, first)) {
    return readPath(scope, path);
  }
  return readPath(state, path);
}

function readPath(source, path) {
  const parts = String(path ?? '').split('.').filter(Boolean);
  let value = source;
  for (const part of parts) {
    if (value == null) {
      return null;
    }
    value = value[part];
  }
  return value;
}

function deepMerge(base, patch) {
  const result = Array.isArray(base) ? base.slice() : { ...base };
  for (const [key, value] of Object.entries(patch)) {
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      result[key] = deepMerge(result[key] ?? {}, value);
    } else {
      result[key] = value;
    }
  }
  return result;
}

function structuredCloneSafe(value) {
  if (typeof structuredClone === 'function') {
    return structuredClone(value);
  }
  return JSON.parse(JSON.stringify(value));
}
