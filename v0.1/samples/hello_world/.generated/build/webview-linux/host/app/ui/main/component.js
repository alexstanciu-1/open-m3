import { createProcessEngine, createRuntime } from '../../runtime/descriptivejs/runtime.js';
import { createAdapter } from '../../runtime/adapters/simplecpp-webview.js';
import ui from './ui.ir.js';
import processManifest from '../../processes/process.manifest.js';

async function loadGreeting() {
  const response = await fetch('./api/greeting.php', {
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
      message: 'pong from the simplecpp-webview adapter'
    }),
    'hello.loadGreeting': loadGreeting
  }
});

const runtime = createRuntime({ adapter, diagnostics: true });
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
