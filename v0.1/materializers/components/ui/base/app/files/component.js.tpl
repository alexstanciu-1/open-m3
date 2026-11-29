import { createProcessEngine } from '../../runtime/descriptivejs/runtime.js?v=openm3-url-v1';
import { createDescriptiveJsRuntime } from '../../runtime/descriptivejs/openm3-descriptivejs.js?v=openm3-url-v1';
import { createAdapter } from '../../runtime/adapters/{{ adapter_file }}?v=openm3-url-v1';
import ui from './ui.ir.js?v=openm3-url-v1';
import urlDef from './url.def.js?v=openm3-url-v1';
import { setupOpenM3Menu } from './menu.js?v=openm3-url-v1';
import processManifest from '../../processes/process.manifest.js?v=openm3-url-v1';

const adapter = createAdapter({
  actions: {
    'openm3.bootstrap': async () => ({
      ok: true,
      action: 'openm3.bootstrap',
      message: 'Open M3 app bootstrapped with the {{ adapter_kind }} adapter.'
    })
  }
});

const runtime = createDescriptiveJsRuntime({ adapter, diagnostics: true, urlDef });
const processEngine = createProcessEngine({ runtime, manifest: processManifest });

const appNode = document.getElementById('app');
runtime.mount(appNode, ui);
setupOpenM3Menu(appNode);

const startup = processEngine.has('openm3.bootstrap')
  ? processEngine.start('openm3.bootstrap', { source: 'startup' }, { instanceId: 'startup', fresh: true })
  : runtime.dispatch('openm3.bootstrap', { source: 'startup' });

startup.then(() => {
  appNode.dataset.dpSmoke = 'ok';
  document.documentElement.dataset.dpSmoke = 'ok';
});

globalThis.openm3Runtime = runtime;
globalThis.openm3ProcessEngine = processEngine;
