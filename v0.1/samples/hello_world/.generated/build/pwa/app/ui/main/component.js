import { createProcessEngine } from '../../runtime/descriptivejs/runtime.js?v=openm3-url-v1';
import { createDescriptiveJsRuntime } from '../../runtime/descriptivejs/openm3-descriptivejs.js?v=openm3-url-v1';
import { createAdapter } from '../../runtime/adapters/pwa.js?v=openm3-url-v1';
import ui from './ui.ir.js?v=openm3-url-v1';
import urlDef from './url.def.js?v=openm3-url-v1';
import processManifest from '../../processes/process.manifest.js?v=openm3-url-v1';

async function loadGreeting() {
  const response = await fetch(adapter.backendUrl('db/greeting'), {
    headers: {
      Accept: 'application/json'
    },
    cache: 'no-store'
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.message ?? `Greeting backend failed with HTTP ${response.status}`);
  }
  const greeting = data.greeting ?? {};
  return {
    ok: true,
    action: 'hello.loadGreeting',
    message: greeting.message ?? 'Greeting loaded from database.',
    data,
    statePatch: {
      viewModel: {
        greetingMessage: greeting.message ?? 'Greeting loaded from database.',
        greetingSource: `Source: ${greeting.source ?? data.adapter ?? 'backend'} | Id: ${greeting.id ?? 'n/a'}`
      }
    }
  };
}

const adapter = createAdapter({
  actions: {
    'hello.ping': async () => ({
      ok: true,
      action: 'hello.ping',
      message: 'pong from the pwa adapter'
    }),
    'hello.loadGreeting': loadGreeting
  }
});

const runtime = createDescriptiveJsRuntime({ adapter, diagnostics: true, urlDef });
const processEngine = createProcessEngine({ runtime, manifest: processManifest });

const appNode = document.getElementById('app');
runtime.mount(appNode, ui);

const startup = processEngine.has('hello.greeting.load')
  ? processEngine.start('hello.greeting.load', { source: 'startup-db-smoke' }, { instanceId: 'startup', fresh: true })
  : runtime.dispatch('hello.loadGreeting', { source: 'startup-db-smoke' });

startup.then(() => {
  appNode.dataset.dpSmoke = 'ok';
  document.documentElement.dataset.dpSmoke = 'ok';
});

globalThis.descriptiveHelloWorld = runtime;
globalThis.openm3ProcessEngine = processEngine;
