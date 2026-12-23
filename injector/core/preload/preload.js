// Copyright (C) 2026 Matheus Alves
// SPDX-License-Identifier: GPL-3.0-only
// draftsage injetor - preload do renderer (RF-22, C-09, C-17, spec 06).
// Roda via cef_v8context::eval sincrono no frame principal, antes dos scripts
// do client. Expoe window.__draftsageHost, carrega o painel como modulo ESM e,
// depois dele, os plugins da comunidade habilitados no painel.
// Sem emojis, sem dependencias. A versao e trocada no build; o nonce de sessao,
// a lista de plugins e o DataStore sao trocados pelo renderer antes do eval.
//
// Camada de compatibilidade com plugins do Pengu Loader 1.1.6 (MIT,
// Copyright (c) 2024 Pengu Loader, ver THIRD_PARTY_NOTICES.md): rcp, socket,
// loader, load-hooks e as funcoes de api/index.ts foram copiados de
// plugins/src/preload/ (tag v1.1.6) e convertidos de TypeScript para JS.
(function () {
  if (window.__draftsageHost) return;

  var VERSION = '@DRAFTSAGE_VERSION@';
  var NONCE = '@DRAFTSAGE_NONCE@';
  var PLUGINS = /*@DRAFTSAGE_PLUGINS@*/[];
  var DATASTORE_RAW = '@DRAFTSAGE_DATASTORE@';
  var INIT_CAP_MS = 15000;
  var TAG = 'background: #183461; color: #fff';

  // Capturados antes de qualquer plugin: trocar window.fetch/WebSocket depois nao ve
  // o nonce nem a URL autenticada do WAMP da UX.
  var nativeFetch = window.fetch.bind(window);
  var NativeWebSocket = window.WebSocket;

  // ---------------------------------------------------------------------------
  // Storage do painel (localStorage, prefixo draftsage:). Separado do DataStore.
  var mem = {};

  function sget(k) {
    try {
      var v = localStorage.getItem('draftsage:' + k);
      return v == null ? undefined : JSON.parse(v);
    } catch (e) {
      return mem[k];
    }
  }
  function sset(k, v) {
    try {
      localStorage.setItem('draftsage:' + k, JSON.stringify(v));
    } catch (e) {
      mem[k] = v;
    }
  }
  function sremove(k) {
    try {
      localStorage.removeItem('draftsage:' + k);
    } catch (e) {}
    delete mem[k];
  }

  // Token so por capacidade: getBridgeConfig vai no contexto do init do painel,
  // nunca no window. O nonce fica neste escopo (spec 06, secao 5).
  async function getBridgeConfig() {
    var r = await nativeFetch('https://draftsage/_bridge/config', {
      method: 'POST',
      body: NONCE,
      cache: 'no-store',
    });
    if (!r.ok) throw new Error('bridge ' + r.status);
    var j = await r.json();
    return { baseUrl: j.base_url, token: j.token };
  }

  // API de host do injetor (00-visao-geral secao 6), sem o token.
  var host = Object.freeze({
    kind: 'draftsage',
    version: VERSION,
    hostApi: 1,
    storage: Object.freeze({ get: sget, set: sset, remove: sremove }),
  });
  Object.defineProperty(window, '__draftsageHost', {
    value: host,
    writable: false,
    configurable: false,
    enumerable: false,
  });

  // ---------------------------------------------------------------------------
  // DataStore dos plugins: arquivo plugins-datastore.json (lido pelo renderer e
  // gravado pelo core via POST), porque o localStorage muda com a porta da UX.
  var dsData = new Map();
  try {
    if (DATASTORE_RAW) dsData = new Map(Object.entries(JSON.parse(DATASTORE_RAW)));
  } catch (e) {
    console.warn('[draftsage] DataStore invalido, comecando vazio', e);
  }
  var dsTimer = 0;
  function dsFlush(keepalive) {
    clearTimeout(dsTimer);
    dsTimer = 0;
    return nativeFetch('https://draftsage/_plugins/datastore', {
      method: 'POST',
      body: JSON.stringify(Object.fromEntries(dsData)),
      keepalive: !!keepalive,
    }).catch(function (e) {
      console.warn('[draftsage] falha ao gravar o DataStore', e);
    });
  }
  function dsCommit() {
    if (!dsTimer) dsTimer = setTimeout(dsFlush, 250);
  }
  window.addEventListener('beforeunload', function () {
    if (dsTimer) dsFlush(true);
  });

  window.DataStore = {
    has: function (key) {
      return dsData.has(String(key));
    },
    get: function (key, fallback) {
      if (typeof key !== 'string') return undefined;
      if (dsData.has(key)) return dsData.get(key);
      return fallback;
    },
    set: function (key, value) {
      if (typeof key !== 'string') return false;
      dsData.set(key, value);
      dsCommit();
      return true;
    },
    remove: function (key) {
      var result = dsData.delete(String(key));
      dsCommit();
      return result;
    },
    flush: function () {
      return dsFlush(false);
    },
  };

  var compat = PLUGINS.length > 0 ? installCompat() : null;

  // ---------------------------------------------------------------------------
  // Painel primeiro (C-17): ele captura fetch e WebSocket nativos no topo do
  // modulo antes de qualquer plugin rodar.
  var context = {
    rcp: compat ? compat.rcp : undefined,
    socket: compat ? compat.socket : undefined,
    meta: { name: 'draftsage', version: VERSION },
    draftsageHost: Object.freeze({ getBridgeConfig: getBridgeConfig }),
  };

  var panelReady = import('https://draftsage/panel/index.js')
    .then(function (mod) {
      try {
        if (typeof mod.init === 'function') mod.init(context);
      } catch (e) {
        console.error('[draftsage] init', e);
      }
      var fire = function () {
        try {
          if (typeof mod.load === 'function') mod.load();
          else if (typeof mod.default === 'function') mod.default();
        } catch (e) {
          console.error('[draftsage] load', e);
        }
      };
      if (document.readyState === 'complete') fire();
      else window.addEventListener('load', fire);
    })
    .catch(function (e) {
      console.error('[draftsage] falha ao importar o painel', e);
    });

  // Status da sessao (runtime\plugins-status.json): o daemon mostra no painel o que
  // carregou e se falta reiniciar a UX. Sem plugins, grava a lista vazia.
  function reportStatus(loaded, failed) {
    return nativeFetch('https://draftsage/_plugins/status', {
      method: 'POST',
      body: JSON.stringify({
        schema: 1,
        ts: new Date().toISOString(),
        plugins: PLUGINS,
        loaded: loaded,
        failed: failed,
      }),
    }).catch(function () {});
  }

  if (compat) compat.start(panelReady);
  else panelReady.then(function () {
    return reportStatus([], []);
  });

  // ---------------------------------------------------------------------------
  // Camada Pengu 1.1.6. So instalada com ao menos um plugin habilitado.
  function installCompat() {
    // load-hooks.ts: listeners tardios de load/DOMContentLoaded disparam mesmo assim.
    var windowLoaded = false;
    window.addEventListener('load', function () {
      windowLoaded = true;
    });
    var windowAddEventListener = window.addEventListener;
    var documentAddEventListener = document.addEventListener;
    window.addEventListener = function (type, listener, options) {
      if (type === 'load' && windowLoaded) {
        setTimeout(listener, 1);
      } else if (type === 'DOMContentLoaded' && document.readyState === 'complete') {
        setTimeout(listener, 1);
      } else {
        windowAddEventListener.call(this, type, listener, options);
      }
    };
    document.addEventListener = function (type, listener, options) {
      if (type === 'DOMContentLoaded' &&
          (document.readyState === 'interactive' || document.readyState === 'complete')) {
        setTimeout(listener, 1);
      } else {
        documentAddEventListener.call(this, type, listener, options);
      }
    };

    var rcp = createRcp();
    var socket = createSocket(rcp);

    window.Pengu = Object.freeze({
      version: '1.1.6',
      superPotato: false,
      isMac: false,
      useTransparency: false,
      autoUpdateCheck: false,
      plugins: PLUGINS.slice(),
      host: 'draftsage',
    });

    var nt = /Windows NT (\d+\.\d+)/.exec(navigator.userAgent);
    Object.defineProperty(window, 'os', {
      value: Object.freeze({ name: 'win', version: nt ? nt[1] : '10.0', build: '' }),
      writable: false,
      configurable: false,
      enumerable: true,
    });

    // api/index.ts. DevTools, pasta de plugins e efeitos de janela sao nativos
    // no Pengu e ficam fora do injetor (spec 06): no-op com aviso.
    window.openDevTools = function () {
      console.warn('[draftsage] openDevTools nao existe no injetor draftsage');
    };
    window.openPluginsFolder = function () {
      console.warn('[draftsage] openPluginsFolder nao existe no injetor draftsage');
      return false;
    };
    window.reloadClient = function () {
      location.reload();
    };
    window.restartClient = function () {
      fetch('/riotclient/kill-and-restart-ux', { method: 'POST' });
    };
    window.getScriptPath = function () {
      var stack = new Error().stack;
      var m = stack && stack.match(/(?:http|https):\/\/[^\s]+\.js/g);
      return m ? m[0] : undefined;
    };
    window.Effect = {
      get current() {
        return null;
      },
      apply: function (name) {
        console.warn('[draftsage] Effect.apply("' + name + '") nao suportado; ignorado');
        return false;
      },
      clear: function () {},
      setTheme: function () {},
    };
    window.Toast = createToast();
    window.CommandBar = createCommandBar();

    console.info('%c draftsage ', TAG, 'Compatibilidade Pengu 1.1.6 ativa, ' + PLUGINS.length + ' plugin(s)');

    return {
      rcp: rcp,
      socket: socket,
      start: function (after) {
        var loaded = [];
        var failed = [];
        var waitable = after
          .then(function () {
            return Promise.all(PLUGINS.map(function (entry) {
              return loadPlugin(entry, rcp, socket, loaded, failed);
            }));
          })
          .then(function () {
            return reportStatus(loaded, failed);
          });
        // loader.ts: o client so continua depois dos init dos plugins, com teto (Pengu 1.2).
        rcp.preInit('rcp-fe-common-libs', function () {
          return Promise.race([
            waitable,
            new Promise(function (res) {
              setTimeout(res, INIT_CAP_MS);
            }),
          ]);
        });
      },
    };
  }

  // loader.ts (loadPlugin), com meta.name corrigido como no Pengu 1.2.
  async function loadPlugin(entry, rcp, socket, loaded, failed) {
    var stage = 'load';
    try {
      var plugin = await import('https://plugins/' + entry);
      if (typeof plugin.init === 'function') {
        stage = 'initialize';
        var initContext = { rcp: rcp, socket: socket };
        var slash = entry.lastIndexOf('/');
        if (slash > 0) initContext.meta = { name: entry.substring(0, slash) };
        await plugin.init(initContext);
      }
      if (typeof plugin.load === 'function') {
        window.addEventListener('load', plugin.load);
      } else if (typeof plugin.default === 'function') {
        window.addEventListener('load', plugin.default);
      }
      loaded.push(entry);
      console.info('%c draftsage ', TAG, 'Loaded plugin "' + entry + '".');
    } catch (err) {
      failed.push({ entry: entry, stage: stage, error: String((err && err.message) || err) });
      console.error('%c draftsage ', TAG, 'Failed to ' + stage + ' plugin "' + entry + '".\n', err);
    }
  }

  // rcp/hooks.ts: intercepta riotPlugin.announce:* e envolve o registrationHandler.
  function createRcp() {
    var PREF = 'riotPlugin.announce:';
    var pluginRegistry = new Map();
    var callbacks = new Map();

    function invokeCallbacks(type, name, done, arg) {
      var container = callbacks.get(name);
      if (container == undefined) return Promise.resolve(done());
      var list = container[type];
      if (list == undefined) return Promise.resolve(done());
      return (async function () {
        while (list.length > 0) {
          container.length -= list.length;
          await Promise.allSettled(list.splice(0).map(function (cb) {
            return cb(arg);
          }));
        }
        if (container.length == 0) callbacks.delete(name);
        done();
      })();
    }

    function addCallback(type, name, cb) {
      var container = callbacks.get(name);
      if (container == undefined) {
        container = { length: 0 };
        callbacks.set(name, container);
      }
      var arr = container[type] || (container[type] = []);
      container.length++;
      arr.push(cb);
    }

    function onPluginAnnounce(event) {
      var name = event.type.substring(PREF.length);
      var registrationHandler = event.registrationHandler;
      function registrationHandlerWrap(registrar) {
        return registrationHandler.call(this, async function (provider) {
          var container = { impl: null, state: 'preInit' };
          pluginRegistry.set(name, container);
          await invokeCallbacks('before', name, function () {
            container.state = 'init';
          }, provider);
          var api = (container.impl = await registrar(provider));
          container.state = 'postInit';
          await invokeCallbacks('after', name, function () {
            container.state = 'fulfilled';
          }, api);
          return api;
        });
      }
      Object.defineProperty(event, 'registrationHandler', { value: registrationHandlerWrap });
    }

    var dispatchEvent = document.dispatchEvent;
    Object.defineProperty(document, 'dispatchEvent', {
      value: function (event) {
        if (event && typeof event.type === 'string' && event.type.indexOf(PREF) === 0)
          onPluginAnnounce(event);
        return dispatchEvent.call(this, event);
      },
    });

    var api = {
      preInit: function (name, callback) {
        name = String(name);
        if (typeof callback !== 'function') throw new TypeError(callback + ' is not a function');
        var plugin = pluginRegistry.get(name);
        if (plugin == undefined || plugin.state == 'preInit') {
          addCallback('before', name, callback);
          return true;
        }
        return false;
      },
      postInit: function (name, callback, blocking) {
        name = String(name);
        if (typeof callback !== 'function') throw new TypeError(callback + ' is not a function');
        var plugin = pluginRegistry.get(name);
        if (plugin !== undefined && plugin.state === 'fulfilled') return false;
        addCallback('after', name, blocking ? callback : function (a) {
          void callback(a);
        });
        return true;
      },
      whenReady: function (param) {
        function one(name) {
          return new Promise(function (resolve) {
            if (!api.postInit(name, resolve)) resolve(pluginRegistry.get(name).impl);
          });
        }
        if (typeof param == 'string') return one(param);
        if (Array.isArray(param)) return Promise.all(param.map(function (n) {
          return one(String(n));
        }));
        throw new TypeError('unexpected argument ' + param);
      },
      get: function (name) {
        name = String(name).toLowerCase();
        if (name.indexOf('rcp-') !== 0) name = 'rcp-' + name;
        var p = pluginRegistry.get(name);
        return p ? p.impl : undefined;
      },
    };
    Object.defineProperty(window, 'rcp', {
      value: api,
      enumerable: false,
      configurable: false,
      writable: false,
    });
    return api;
  }

  // rcp/socket.ts: WAMP da propria UX, aberto no preInit de rcp-fe-common-libs.
  function createSocket(rcp) {
    var ws = null;
    var eventQueue = [];
    var listenersMap = new Map();

    rcp.preInit('rcp-fe-common-libs', async function (provider) {
      var endpoint = provider.context.socket._endpoint;
      ws = new NativeWebSocket(endpoint, 'wamp');
      ws.addEventListener('open', function () {
        eventQueue.splice(0, eventQueue.length).forEach(function (e) {
          ws.send(JSON.stringify([5, e]));
        });
      });
      ws.addEventListener('message', handleMessage);
      window.addEventListener('beforeunload', function () {
        ws.close();
      });
    });

    function handleMessage(e) {
      var msg = JSON.parse(e.data);
      var type = msg[0];
      var endpoint = msg[1];
      var data = msg[2];
      if (type === 8 && listenersMap.has(endpoint)) {
        listenersMap.get(endpoint).forEach(function (cb) {
          setTimeout(function () {
            cb(data);
          }, 0);
        });
      }
    }

    function buildApi(api) {
      if (api === 'all') return 'OnJsonApiEvent';
      api = api.toLowerCase().replace(/^\/+|\/+$/g, '');
      return 'OnJsonApiEvent_' + api.replace(/\//g, '_');
    }

    function observe(api, listener) {
      if (typeof api !== 'string' || api === '' || typeof listener !== 'function') return false;
      var endpoint = buildApi(api);
      if (listenersMap.has(endpoint)) listenersMap.get(endpoint).push(listener);
      else listenersMap.set(endpoint, [listener]);
      if (ws && ws.readyState === 1) ws.send(JSON.stringify([5, endpoint]));
      else eventQueue.push(endpoint);
      return {
        disconnect: function () {
          return disconnect(api, listener);
        },
      };
    }

    function disconnect(api, listener) {
      var endpoint = buildApi(api);
      if (!listenersMap.has(endpoint)) return false;
      var arr = listenersMap.get(endpoint).filter(function (x) {
        return x !== listener;
      });
      if (arr.length === 0) {
        if (ws && ws.readyState === 1) ws.send(JSON.stringify([6, endpoint]));
        listenersMap.delete(endpoint);
      } else {
        listenersMap.set(endpoint, arr);
      }
      return true;
    }

    return { observe: observe, disconnect: disconnect };
  }

  // ---------------------------------------------------------------------------
  // UI leve propria (sem SolidJS): Toast e CommandBar com a API do Pengu.
  function overlayRoot(id) {
    var el = document.getElementById(id);
    if (el) return el.shadowRoot;
    el = document.createElement('div');
    el.id = id;
    el.style.cssText = 'position:fixed;z-index:2147483000;inset:0;pointer-events:none';
    var root = el.attachShadow({ mode: 'open' });
    (document.body || document.documentElement).appendChild(el);
    return root;
  }

  function fillContent(node, content) {
    if (content instanceof Node) node.appendChild(content);
    else node.textContent = content == null ? '' : String(content);
  }

  function createToast() {
    var seq = 0;
    var COLORS = { success: '#0acf83', error: '#e84057', info: '#0ac8b9', warning: '#c8aa6e', loading: '#a09b8c' };

    function list() {
      var root = overlayRoot('draftsage-compat-toasts');
      var box = root.getElementById('box');
      if (!box) {
        box = document.createElement('div');
        box.id = 'box';
        box.style.cssText =
          'position:absolute;bottom:24px;left:50%;transform:translateX(-50%);display:flex;' +
          'flex-direction:column;gap:6px;align-items:center;font:13px sans-serif';
        root.appendChild(box);
      }
      return box;
    }

    function show(kind, content, opts) {
      var id = (opts && opts.id) || 'ds-toast-' + ++seq;
      var box = list();
      var item = box.querySelector('[data-id="' + id + '"]');
      if (!item) {
        item = document.createElement('div');
        item.setAttribute('data-id', id);
        box.appendChild(item);
      }
      item.textContent = '';
      item.style.cssText =
        'pointer-events:auto;background:#010a13;color:#f0e6d2;padding:8px 14px;border-radius:4px;' +
        'border-left:3px solid ' + (COLORS[kind] || COLORS.info) + ';max-width:420px';
      fillContent(item, content);
      clearTimeout(item._t);
      var ms = opts && typeof opts.duration === 'number' ? opts.duration : kind === 'error' ? 4000 : 2500;
      if (kind !== 'loading' && ms !== Infinity) item._t = setTimeout(function () {
        item.remove();
      }, ms);
      return id;
    }

    function dismiss(id) {
      var root = overlayRoot('draftsage-compat-toasts');
      if (id === undefined) {
        var box = root.getElementById('box');
        if (box) box.textContent = '';
        return;
      }
      var item = root.querySelector('[data-id="' + id + '"]');
      if (item) item.remove();
    }

    function msg(m, v) {
      return typeof m === 'function' ? m(v) : m;
    }

    return {
      success: function (c, o) { return show('success', c, o); },
      error: function (c, o) { return show('error', c, o); },
      info: function (c, o) { return show('info', c, o); },
      warning: function (c, o) { return show('warning', c, o); },
      loading: function (c, o) { return show('loading', c, o); },
      custom: function (c, o) { return show('info', c, o); },
      dismiss: dismiss,
      update: function (id, o) {
        if (o) show(o.type || 'info', o.message, { id: id, duration: o.duration });
      },
      promise: function (p, msgs, o) {
        var id = show('loading', msgs && msgs.loading, o);
        Promise.resolve(p).then(
          function (v) { show('success', msg(msgs && msgs.success, v), { id: id }); },
          function (e) { show('error', msg(msgs && msgs.error, e), { id: id }); });
        return p;
      },
    };
  }

  function createCommandBar() {
    var actions = [];
    var root = null;

    var open = false;

    function close() {
      if (root) root.textContent = '';
      var el = document.getElementById('draftsage-compat-commandbar');
      if (el) el.style.pointerEvents = 'none';
      open = false;
    }

    function render(filter) {
      var list = root.getElementById('list');
      list.textContent = '';
      var q = (filter || '').toLowerCase();
      actions
        .filter(function (a) {
          if (a.hidden) return false;
          var text = [a.name, a.legend, a.group].concat(a.tags || []).join(' ').toLowerCase();
          return !q || text.indexOf(q) >= 0;
        })
        .forEach(function (a) {
          var item = document.createElement('button');
          item.type = 'button';
          item.style.cssText =
            'display:block;width:100%;text-align:left;background:none;border:0;color:#f0e6d2;' +
            'padding:6px 10px;cursor:pointer;font:13px sans-serif';
          fillContent(item, a.name);
          if (a.legend) {
            var legend = document.createElement('span');
            legend.style.cssText = 'color:#a09b8c;margin-left:8px';
            legend.textContent = String(a.legend);
            item.appendChild(legend);
          }
          item.addEventListener('click', function () {
            close();
            if (typeof a.perform === 'function') a.perform(a.id);
          });
          list.appendChild(item);
        });
    }

    function show() {
      root = overlayRoot('draftsage-compat-commandbar');
      document.getElementById('draftsage-compat-commandbar').style.pointerEvents = 'auto';
      root.textContent = '';
      var back = document.createElement('div');
      back.style.cssText = 'position:absolute;inset:0;background:rgba(0,0,0,.4)';
      back.addEventListener('click', close);
      var panel = document.createElement('div');
      panel.style.cssText =
        'position:absolute;top:15%;left:50%;transform:translateX(-50%);width:480px;max-height:60%;' +
        'overflow:auto;background:#010a13;border:1px solid #785a28;border-radius:4px';
      var input = document.createElement('input');
      input.placeholder = 'Buscar acao';
      input.style.cssText =
        'width:100%;box-sizing:border-box;padding:8px 10px;background:#1e2328;color:#f0e6d2;border:0';
      input.addEventListener('input', function () {
        render(input.value);
      });
      input.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') close();
        if (e.key === 'Enter') {
          var first = root.getElementById('list').firstChild;
          if (first) first.click();
        }
      });
      var list = document.createElement('div');
      list.id = 'list';
      panel.appendChild(input);
      panel.appendChild(list);
      root.appendChild(back);
      root.appendChild(panel);
      open = true;
      render('');
      input.focus();
    }

    window.addEventListener('keydown', function (e) {
      if (e.ctrlKey && !e.shiftKey && !e.altKey && (e.key === 'k' || e.key === 'K')) {
        e.preventDefault();
        if (open) close();
        else show();
      }
    }, true);

    return {
      addAction: function (action) {
        if (action && typeof action === 'object') actions.push(action);
      },
      show: show,
      update: function () {
        if (open) render(root.querySelector('input').value);
      },
    };
  }
})();
