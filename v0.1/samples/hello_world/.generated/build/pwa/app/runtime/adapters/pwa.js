const DEFAULT_BACKEND_BASE_URL = "./api";
const DEFAULT_BACKEND_CONFIG = {
    "kind": "remote-php",
    "orm": {
        "adapter": "omi-frame",
        "mode": "temporary-compatibility",
        "database": "openm3_hello_world"
    }
}
;

export function createAdapter(options = {}) {
  const actions = options.actions ?? {};
  const backendConfig = normalizeBackendConfig(options.backend ?? DEFAULT_BACKEND_CONFIG);
  const backendBaseUrl = normalizeBackendBaseUrl(
    options.backendBaseUrl
      ?? globalThis.OPENM3_BACKEND_BASE_URL
      ?? readBackendBaseUrlOverride()
      ?? backendConfig.baseUrl
      ?? DEFAULT_BACKEND_BASE_URL
  );
  backendConfig.baseUrl = backendBaseUrl;

  return {
    kind: 'pwa',
    backendBaseUrl,

    backendUrl(path = '') {
      return joinUrl(backendBaseUrl, path);
    },

    getCapabilities() {
      return {
        target: 'pwa',
        engine: { mode: 'none', required: false },
        backend: backendConfig,
        diagnostics: ['console', 'runtime-panel']
      };
    },

    async invoke(actionName, payload = {}, context = {}) {
      if (actions[actionName]) {
        return actions[actionName](payload, context);
      }

      return {
        ok: false,
        action: actionName,
        payload,
        message: `No PWA action handler registered for ${actionName}`
      };
    },

    log(level, message, data = null) {
      const method = level === 'error' ? 'error' : level === 'warn' ? 'warn' : 'log';
      console[method]('[descriptivejs:pwa]', message, data ?? '');
    }
  };
}

function normalizeBackendConfig(config) {
  const backend = (config && typeof config === 'object' && !Array.isArray(config)) ? { ...config } : {};
  backend.kind = backend.kind ?? 'remote-php';
  backend.mode = 'remote-backend';
  backend.uiBoundary = 'app-backend';
  backend.remoteBackendAccess = 'via-app-backend';
  backend.access = 'remote-only';
  backend.apiRouting = normalizeApiRouting(backend.apiRouting);
  if (backend.orm && typeof backend.orm === 'object' && !Array.isArray(backend.orm)) {
    backend.orm = {
      ...backend.orm,
      access: 'remote-only',
      remoteOnly: true
    };
  }
  return backend;
}

function normalizeApiRouting(apiRouting) {
  const routing = (apiRouting && typeof apiRouting === 'object' && !Array.isArray(apiRouting)) ? { ...apiRouting } : {};
  routing.uiBoundary = 'app-backend';
  routing.defaultTarget = routing.defaultTarget ?? 'app-backend';
  routing.remoteBackendAccess = 'via-app-backend';
  routing.routes = (routing.routes && typeof routing.routes === 'object' && !Array.isArray(routing.routes)) ? routing.routes : {};
  return routing;
}

function readBackendBaseUrlOverride() {
  try {
    const url = new URL(globalThis.location?.href ?? 'http://localhost/');
    return url.searchParams.get('openm3Backend')
      ?? globalThis.localStorage?.getItem?.('openm3.backendBaseUrl')
      ?? null;
  } catch (_error) {
    return null;
  }
}

function normalizeBackendBaseUrl(value) {
  const text = String(value ?? '').trim();
  return text === '' ? './api' : text.replace(/\/+$/, '');
}

function joinUrl(baseUrl, path) {
  const cleanPath = String(path ?? '').replace(/^\/+/, '');
  if (cleanPath === '') {
    return baseUrl;
  }
  return `${baseUrl}/${cleanPath}`;
}
