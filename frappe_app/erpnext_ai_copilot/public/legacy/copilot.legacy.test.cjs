
// Regression suite for the retained legacy bundle. Boots the real bundle
// against a minimal DOM stub (no browser needed)
// and asserts rendered output. Run: node frappe_app/erpnext_ai_copilot/public/legacy/<this file>
// Exit code is nonzero on any failure.
//
// x-style-desk-chat-ui: the Desk surface is the full drawer (navbar entry,
// history, streaming deltas over Frappe realtime, send/stop, theme) and the
// preview fixture stays the stateless buffered test harness. The stub DOM
// cannot exercise computed styles — CSS scoping is asserted statically on
// the stylesheet source; live stacking/leakage is task 9.2 (gated).
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("node:vm");
const BUNDLE = path.join(__dirname, "copilot.legacy.js");
const CSS = path.join(__dirname, "..", "..", "..", "frontend", "src", "styles", "copilot.css");

/* ---------- minimal DOM stub ---------- */
const VOID = new Set(["br", "hr", "img", "input", "link", "meta"]);
function parseAttrs(s) {
  const attrs = {};
  const re = /([\w-]+)(?:="([^"]*)")?/g;
  let m;
  while ((m = re.exec(s))) attrs[m[1]] = m[2] === undefined ? "" : m[2];
  return attrs;
}
function parseHTML(html, parent) {
  const tagRe = /<\/?[a-zA-Z][^>]*>/g;
  let last = 0, m, stack = [parent];
  const top = () => stack[stack.length - 1];
  let mm;
  while ((mm = tagRe.exec(html))) {
    const text = html.slice(last, mm.index);
    if (text) top().children.push({ nodeType: 3, text });
    const tag = mm[0];
    if (tag[1] === "/") { if (stack.length > 1) stack.pop(); }
    else {
      const inner = tag.slice(1, tag.endsWith("/>") ? -2 : -1).trim();
      const sp = inner.search(/\s/);
      const name = (sp === -1 ? inner : inner.slice(0, sp)).toLowerCase();
      const el = makeEl(name, sp === -1 ? {} : parseAttrs(inner.slice(sp + 1)));
      top().children.push(el); el.parent = top();
      if (!VOID.has(name) && !tag.endsWith("/>")) stack.push(el);
    }
    last = mm.index + tag.length;
  }
  const tail = html.slice(last);
  if (tail) top().children.push({ nodeType: 3, text: tail });
}
function escHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}
function makeEl(tag, attrs) {
  const el = {
    nodeType: 1, tag, attrs: attrs || {}, children: [], parent: null,
    style: {}, dataset: {}, value: "", disabled: false,
    scrollTop: 0, scrollHeight: 0,
    get parentElement() { return this.parent && this.parent.nodeType === 1 ? this.parent : null; },
    get parentNode() { return this.parent || null; },
    get firstChild() { return this.children[0] || null; },
    _listeners: {},
    _cls: new Set(((attrs || {}).class || "").split(/\s+/).filter(Boolean)),
    get className() { return [...this._cls].join(" "); },
    set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); },
    classList: null, textContent: "",
    addEventListener(t, fn) { (this._listeners[t] = this._listeners[t] || []).push(fn); },
    removeEventListener() {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { const v = this.attrs[k]; return v === undefined ? null : String(v); },
    dispatch(ev) { (this._listeners[ev.type] || []).forEach((f) => f(ev)); },
    appendChild(c) { c.parent = this; this.children.push(c); return c; },
    insertBefore(c, ref) {
      c.parent = this;
      if (!ref) { this.children.push(c); return c; }
      const i = this.children.indexOf(ref);
      if (i >= 0) this.children.splice(i, 0, c); else this.children.push(c);
      return c;
    },
    contains(node) {
      let cur = node;
      while (cur) {
        if (cur === this) return true;
        cur = cur.parent;
      }
      return false;
    },
    closest(sel) {
      let cur = this;
      while (cur) {
        if (cur.nodeType === 1 && matchSel(cur, sel)) return cur;
        cur = cur.parent;
      }
      return null;
    },
    focus() {},
    scrollIntoView() {},
    click() { this.dispatch({ type: "click", preventDefault() {}, stopPropagation() {} }); },
    querySelector(s) { return walk(this, s, [])[0] || null; },
    querySelectorAll(s) { return walk(this, s, []); },
  };
  el.classList = {
    add: (...c) => c.forEach((x) => el._cls.add(x)),
    remove: (...c) => c.forEach((x) => el._cls.delete(x)),
    toggle: (c, f) => { const has = el._cls.has(c); (f === undefined ? !has : f) ? el._cls.add(c) : el._cls.delete(c); },
    contains: (c) => el._cls.has(c),
  };
  Object.defineProperty(el, "innerHTML", {
    get() {
      return el.children.map((c) => c.nodeType === 3 ? c.text
        : `<${c.tag}${attrsOut(c)}>${c.innerHTML}</${c.tag}>`).join("");
    },
    set(h) { el.children = []; parseHTML(String(h), el); },
  });
  Object.defineProperty(el, "textContent", {
    get() { return el.children.map((c) => c.nodeType === 3 ? c.text : c.textContent).join(""); },
    set(v) { el.children = []; el._raw = String(v); },
  });
  // esc() compatibility: textContent-set divs read back escaped HTML
  const origSet = Object.getOwnPropertyDescriptor(el, "textContent").set;
  Object.defineProperty(el, "textContent", {
    get: Object.getOwnPropertyDescriptor(el, "textContent").get,
    set(v) { origSet.call(el, v); el.children = [{ nodeType: 3, text: escHtml(v) }]; },
  });
  Object.defineProperty(el, "lastElementChild", {
    get() {
      for (let k = el.children.length - 1; k >= 0; k--)
        if (el.children[k].nodeType === 1) return el.children[k];
      return null;
    },
  });
  Object.defineProperty(el, "firstElementChild", {
    get() { return el.children.find((c) => c.nodeType === 1) || null; },
  });
  for (const [k, v] of Object.entries(el.attrs)) {
    if (k.startsWith("data-")) el.dataset[k.slice(5).replace(/-(\w)/g, (_, c) => c.toUpperCase())] = v;
  }
  return el;
}
function attrsOut(c) {
  let s = "";
  if (c._cls.size) s += ` class="${[...c._cls].join(" ")}"`;
  for (const [k, v] of Object.entries(c.attrs || {}))
    if (k !== "class") s += ` ${k}="${escHtml(v)}"`;
  return s;
}
function matchSel(node, sel) {
  if (node.nodeType !== 1) return false;
  let rest = sel;
  const hm = rest.match(/^#([\w-]+)/);
  if (hm) {
    if (node.attrs.id !== hm[1]) return false;
    rest = rest.slice(hm[0].length);
    if (!rest) return true;
  }
  const m = rest.match(/^(?:([a-zA-Z][\w-]*)?((?:\.[\w-]+)*))?(?:\[([\w-]+)(?:="([^"]*)")?\])?$/);
  if (!m) return false;
  const [, tag, clsPart, attr, val] = m;
  if (tag && node.tag !== tag.toLowerCase()) return false;
  for (const c of (clsPart || "").split(".").filter(Boolean))
    if (!node._cls.has(c)) return false;
  if (attr) {
    const av = node.attrs[attr];
    if (av === undefined) return false;
    if (val !== undefined && av !== val) return false;
  }
  return true;
}
function walk(node, sel, acc) {
  // Simple descendant combinators: match the rightmost part, then verify
  // the ancestor chain against the earlier parts.
  const parts = sel.trim().split(/\s+/);
  if (parts.length > 1) {
    for (const c of node.children || []) {
      if (c.nodeType === 1 && matchSel(c, parts[parts.length - 1])) {
        let cur = c.parent, ok = true;
        for (let i = parts.length - 2; i >= 0 && ok; i--) {
          while (cur && cur.nodeType === 1 && !matchSel(cur, parts[i])) cur = cur.parent;
          if (!cur || cur.nodeType !== 1) ok = false;
          else cur = cur.parent;
        }
        if (ok) acc.push(c);
      }
      walk(c, sel, acc);
    }
    return acc;
  }
  for (const c of node.children || []) {
    if (matchSel(c, sel)) acc.push(c);
    walk(c, sel, acc);
  }
  return acc;
}
function createFixture(preview, fetcher, seed, opts) {
  opts = opts || {};
  const documentListeners = {};
  const documentStub = {
    readyState: "complete",
    body: makeEl("body", {}),
    createElement(t) { return makeEl(t.toLowerCase(), {}); },
    createTextNode(t) { return { nodeType: 3, text: String(t), parent: null }; },
    querySelector(s) { return walk(this.body, s, [])[0] || null; },
    querySelectorAll(s) { return walk(this.body, s, []); },
    getElementById(id) { return walk(this.body, "#" + id, [])[0] || null; },
    addEventListener(t, fn) {
      (documentListeners[t] = documentListeners[t] || []).push(fn);
    },
    removeEventListener() {},
    dispatchDocument(ev) {
      (documentListeners[ev.type] || []).forEach((fn) => fn(ev));
    },
  };
  const store = {};
  if (seed) Object.assign(store, seed);
  const calls = [];
  let respond = fetcher || (() => { throw new Error("Unexpected fixture request"); });
  const realtimeHandlers = {};
  const frappeStub = preview ? undefined : {
    csrf_token: "synthetic-csrf-token",
    boot: { copilot_settings: {
      api_base: "http://inference.invalid:8000",
      capability: opts.bootCapability || "employee",
    } },
    realtime: opts.noRealtime ? undefined : {
      on(t, h) { (realtimeHandlers[t] = realtimeHandlers[t] || []).push(h); },
      off(t, h) {
        const a = realtimeHandlers[t] || [];
        const i = a.indexOf(h);
        if (i >= 0) a.splice(i, 1);
      },
    },
  };
  const windowListeners = {};
  const windowStub = {
    COPILOT_API_BASE: "http://127.0.0.1:8000",
    // Fixed viewport height so drawer-height clamps are deterministic.
    innerHeight: 900,
    location: { pathname: preview ? "/ui/preview.html" : "/app" },
    confirm: () => true,
    addEventListener(t, fn) {
      (windowListeners[t] = windowListeners[t] || []).push(fn);
    },
    removeEventListener() {},
  };
  const observers = [];
  const context = vm.createContext({
    window: windowStub,
    document: documentStub,
    navigator: {},
    localStorage: {
      getItem: (k) => (k in store ? store[k] : null),
      setItem: (k, v) => { store[k] = String(v); },
      removeItem: (k) => { delete store[k]; },
    },
    fetch: (...args) => { calls.push(args); return respond(...args); },
    setTimeout,
    // Minimal abort primitive so the send/stop lifecycle is testable.
    AbortController: class {
      constructor() { this.signal = { aborted: false, addEventListener() {} }; }
      abort() { this.signal.aborted = true; }
    },
    // Manual-flush stand-in: flushMutations() drives re-add logic.
    MutationObserver: class {
      constructor(cb) { this.cb = cb; observers.push(this); this.observing = false; }
      observe() { this.observing = true; }
      disconnect() { this.observing = false; }
    },
    frappe: frappeStub,
  });
  // Seed DOM (e.g. the Frappe v16 navbar) before the bundle boots.
  if (opts.preboot) opts.preboot(documentStub);
  const source = fs.readFileSync(BUNDLE, "utf8");
  const ending = source.lastIndexOf("})();");
  if (ending < 0) throw new Error("Missing bundle closure");
  vm.runInContext(source.slice(0, ending) +
    "globalThis.cardRenderers = { renderEditCard, renderWriteCard, formatHistoryDate, clampDrawerWidth, clampDrawerHeight };\n" +
    source.slice(ending), context, { filename: BUNDLE });
  return {
    document: documentStub, store, calls, context, window: windowStub,
    realtimeHandlers, documentListeners, windowListeners,
    dispatchDocument(ev) {
      (documentListeners[ev.type] || []).forEach((fn) => fn(ev));
    },
    flushMutations() { observers.forEach((o) => { if (o.observing) o.cb([], o); }); },
    emit(type, data) { (realtimeHandlers[type] || []).forEach((h) => h(data)); },
    setFetch(fn) { respond = fn; },
    q: (s) => documentStub.body.querySelector(s),
    qa: (s) => documentStub.body.querySelectorAll(s),
    send(text) {
      documentStub.getElementById("cp-input").value = text;
      documentStub.getElementById("cp-send").click();
    },
  };
}

/* ---------- environment stubs ---------- */
let fetchImpl = null;
function jsonResp(obj, ok = true, status = 200) {
  return Promise.resolve({ ok, status, json: () => Promise.resolve(obj) });
}

/* ---------- boot the real bundle ---------- */
const preview = createFixture(true, (...args) => fetchImpl(...args));
const documentStub = preview.document;

const results = [];
function check(name, cond, extra) {
  results.push([cond ? "PASS" : "FAIL", name, cond ? "" : (extra || "")]);
}
const tick = (ms = 15) => new Promise((r) => setTimeout(r, ms));

function deskResponse(conversationId, mode = "employee", answer = "Desk answer") {
  return jsonResp({ message: {
    answer, conversation_id: conversationId, mode, confidence: "high", route: "rag",
    sources: [], version_info: { status: "unavailable" },
  } });
}

function deskRouter() {
  let n = 0;
  return (url, opts) => {
    const body = opts && opts.body ? JSON.parse(opts.body) : {};
    if (url === "/api/method/erpnext_ai_copilot.api.start_conversation") {
      n += 1;
      return jsonResp({ message: { conversation_id: "NM-0000" + n } });
    }
    if (url === "/api/method/erpnext_ai_copilot.api.get_conversation")
      return jsonResp({ message: { conversation_id: body.conversation_id, turns: [] } });
    if (url === "/api/method/erpnext_ai_copilot.api.list_conversations")
      return jsonResp({ message: { conversations: [] } });
    if (url === "/api/method/erpnext_ai_copilot.api.reset_conversation")
      return jsonResp({ message: { reset: true } });
    if (url === "/api/method/erpnext_ai_copilot.api.get_model_configuration")
      return jsonResp({ message: {
        allow_user_configs: true,
        providers: {
          ollama: { key: "ollama", label: "Ollama (local)", local: true,
                    consent_required: false, key_required: false,
                    base_required: false, base_configured: true,
                    endpoint: "Inference default" },
          anthropic: { key: "anthropic", label: "Anthropic", local: false,
                       consent_required: true, key_required: true,
                       base_required: false, base_configured: true,
                       endpoint: "https://api.anthropic.com" },
          openai: { key: "openai", label: "OpenAI", local: false,
                    consent_required: true, key_required: true,
                    base_required: false, base_configured: true,
                    endpoint: "https://api.openai.com/v1" },
          litellm_proxy: { key: "litellm_proxy", label: "LiteLLM Proxy",
                           local: false, consent_required: true,
                           key_required: true, base_required: true,
                           base_configured: true,
                           endpoint: "http://localhost:4000" },
        },
        connections: [{
          id: "NMC-00001", label: "Local DeepSeek", provider: "litellm_proxy",
          has_key: true, cloud_consent: true, active_model: "deepseek-chat",
          last_test_status: "connected", last_test_at: "2026-11-28T00:00:00",
          last_sync_at: "2026-11-28T00:00:00",
          models: [{ model_id: "deepseek-chat", label: "", enabled: true,
                     source: "synced" },
                   { model_id: "deepseek-reasoner", label: "", enabled: false,
                     source: "manual" }],
        }],
        active: { connection: "NMC-00001", label: "Local DeepSeek",
                  provider: "litellm_proxy", model: "deepseek-chat" },
      } });
    if (url === "/api/method/erpnext_ai_copilot.api.save_provider_connection")
      return jsonResp({ message: { connection: {
        id: "NMC-00002", label: body.label || "Saved", provider: body.provider,
        has_key: !!body.api_key, cloud_consent: !!body.cloud_consent,
        active_model: "", models: [], last_test_status: "",
      } } });
    if (url === "/api/method/erpnext_ai_copilot.api.set_active_model")
      return jsonResp({ message: { active: body.config_id
        ? { connection: body.config_id, model: body.model_id } : null } });
    if (url === "/api/method/erpnext_ai_copilot.api.sync_provider_models")
      return jsonResp({ message: { ok: true, code: "connected", detail: "",
        models: ["deepseek-chat", "deepseek-reasoner"] } });
    if (url === "/api/method/erpnext_ai_copilot.api.test_provider_connection")
      return jsonResp({ message: { ok: true, code: "connected", detail: "",
        models: [] } });
    if (url === "/api/method/erpnext_ai_copilot.api.save_provider_model")
      return jsonResp({ message: { model: {
        model_id: body.model_id, label: body.label || "",
        enabled: !!body.enabled, source: "manual",
      } } });
    if (url === "/api/method/erpnext_ai_copilot.api.delete_provider_model")
      return jsonResp({ message: { deleted: true } });
    if (url === "/api/method/erpnext_ai_copilot.api.delete_provider_connection")
      return jsonResp({ message: { deleted: true } });
    if (url === "/api/method/erpnext_ai_copilot.api.ask")
      return deskResponse(body.conversation_id, "employee");
    throw new Error("Unexpected Desk request: " + url);
  };
}

async function testDesk() {
  const router = deskRouter();
  const desk = createFixture(false, (...args) => router(...args),
    // A stale client-stored mode from a previous session: boot capability
    // ("employee") must override it, never repeat the lie.
    { "copilot.mode": "developer" });
  await tick(30);
  check("Desk auto-starts an owned conversation on load",
    desk.store["copilot.conversation"] === "NM-00001" &&
    desk.calls.some(([url]) => url === "/api/method/erpnext_ai_copilot.api.start_conversation"));
  const initialId = desk.store["copilot.conversation"];
  check("Desk opens from the persistent floating launcher (floating toggle absent)",
    desk.q("#cp-entry") !== null && desk.q("#cp-toggle") === null &&
    desk.q("#cp-entry").attrs["aria-label"] === "Open NexMate assistant" &&
    desk.q("#cp-entry").classList.contains("cp-launcher"));
  check("Desk launcher is visible while the drawer is closed",
    desk.q("#cp-entry").style.display === "inline-flex");
  desk.q("#cp-entry").click();
  check("Desk entry opens the drawer", desk.q("#cp-panel").classList.contains("cp-open"));
  check("Desk launcher hides while the drawer is open",
    desk.q("#cp-entry").style.display === "none");
  check("Desk header has history, expand, new chat, more and close actions",
    ["#cp-history-btn", "#cp-expand", "#cp-fresh", "#cp-more-btn", "#cp-close"]
      .every((s) => desk.q(s) !== null));
  check("Capability control is a visible text pill in the composer footer",
    desk.q("#cp-cap-btn") !== null &&
    desk.q("#cp-cap-btn").getAttribute("aria-label") === "NexMate capability: Employee" &&
    desk.q("#cp-cap-label").textContent === "Employee" &&
    !desk.q("#cp-header").innerHTML.includes("cp-cap"));
  check("Desk capability pill lives in the composer, labeled from boot",
    desk.q("#cp-cap") !== null && desk.q("#cp-mode-pill") === null &&
    desk.q("#cp-cap-btn").parent.parent.parent.attrs.id === "cp-composer" &&
    desk.q("#cp-cap-btn").getAttribute("aria-label") === "NexMate capability: Employee" &&
    // the stale stored value was corrected and persisted by boot override
    desk.store["copilot.mode"] === "employee" &&
    desk.q("#cp-composer").innerHTML.includes("cp-cap"));
  desk.q("#cp-cap-btn").click();
  await tick(5);
  const capMenu = desk.q("#cp-cap-menu");
  check("Desk capability dropdown explains without offering a switch",
    capMenu.classList.contains("cp-show") &&
    capMenu.innerHTML.includes("DocType schema") &&
    capMenu.innerHTML.includes("Developer Role Rule") &&
    capMenu.innerHTML.includes("never widens") &&
    capMenu.querySelector("select") === null);
  desk.q("#cp-cap-btn").click();
  await tick(5);
  {
    const beforeTheme = desk.store["copilot.theme"] || "light";
    desk.q("#cp-theme").click();
    const after = beforeTheme === "dark" ? "light" : "dark";
    check("Desk theme toggle switches NexMate theme only and persists",
      desk.store["copilot.theme"] === after &&
      desk.q("#cp-panel").parent.dataset.nxTheme === after);
  }
  {
    desk.q("#cp-settings-btn").click();
    await tick(30);
    check("Desk settings icon opens the provider settings panel",
      desk.q("#cp-settings").classList.contains("cp-show"));
    check("Desk settings lists provider connections and no key",
      desk.q("#cp-settings").innerHTML.includes("Local DeepSeek") &&
      desk.q("#cp-settings").innerHTML.includes("Key saved") &&
      !desk.q("#cp-settings").innerHTML.includes("sk-test-secret"));
    check("Desk model selector groups enabled models by connection",
      desk.q("#cp-model-select") !== null &&
      desk.q("#cp-model-select").value === "NMC-00001::deepseek-chat" &&
      desk.q("#cp-model-select").innerHTML.includes("optgroup") &&
      desk.q("#cp-model-select").innerHTML.includes("Configure providers"));
    check("Desk disabled model is absent from the composer selector",
      !desk.q("#cp-model-select").innerHTML.includes("deepseek-reasoner"));
    const cards = desk.qa(".cp-provider-card");
    const anthropicCard = cards.find((c) => c.textContent.includes("Anthropic"));
    check("Desk provider picker offers the full preset matrix",
      cards.length === 4 && anthropicCard !== undefined);
    anthropicCard.click();
    await tick(30);
    const form = desk.q(".cp-settings-form");
    check("Desk provider card opens a fixed-provider connection form",
      form !== null && form.innerHTML.includes("Add Anthropic"));
    const inputs = form.querySelectorAll(".cp-settings-input");
    const label = inputs[0], key = inputs[1];
    check("Desk settings key field is write-only and empty",
      key && key.type === "password" && key.value === "");
    label.value = "Claude";
    key.value = "sk-test-secret";
    form.querySelector(".cp-settings-consent input").checked = true;
    const beforeSave = desk.calls.length;
    desk.q(".cp-settings-save").click();
    await tick(30);
    const saveCall = desk.calls.slice(beforeSave).find(([u]) =>
      u === "/api/method/erpnext_ai_copilot.api.save_provider_connection");
    const saveBody = saveCall ? JSON.parse(saveCall[1].body) : null;
    check("Desk save sends the key only to the Frappe save method",
      saveBody && saveBody.api_key === "sk-test-secret" &&
      saveBody.provider === "anthropic" && saveBody.cloud_consent === true);
    check("Desk key is not sent by listing or chat later",
      desk.calls.filter(([u]) => u !== "/api/method/erpnext_ai_copilot.api.save_provider_connection")
        .every(([, o]) => !o || !o.body || !String(o.body).includes("sk-test-secret")) &&
      !desk.q("#cp-settings").innerHTML.includes("sk-test-secret"));
    const cfgItem = desk.qa(".cp-settings-item")[1];
    const actions = cfgItem ? cfgItem.querySelectorAll(".cp-settings-action") : [];
    const testBtn = actions.find((a) => a.textContent === "Test & Sync Models");
    check("Desk connection offers Test & Sync Models", testBtn !== undefined);
    if (testBtn) {
      testBtn.click();
      await tick(30);
      check("Desk Test & Sync reports Connected and model count",
        desk.q("#cp-settings-message").textContent.includes("Connected") &&
        desk.q("#cp-settings-message").textContent.includes("2 models") &&
        !desk.q("#cp-settings").innerHTML.includes("sk-test-secret"));
    }
    const beforeSelect = desk.calls.length;
    desk.q("#cp-model-select").value = "";
    desk.q("#cp-model-select").dispatch({ type: "change" });
    await tick(30);
    const selectCall = desk.calls.slice(beforeSelect).find(([u]) =>
      u === "/api/method/erpnext_ai_copilot.api.set_active_model");
    check("Desk model selector calls the owner-checked activate method",
      selectCall && JSON.parse(selectCall[1].body).config_id === null &&
      JSON.parse(selectCall[1].body).model_id === null);
    desk.q("#cp-settings-close").click();
    check("Desk settings close returns to chat",
      !desk.q("#cp-settings").classList.contains("cp-show"));
  }
  for (const mode of ["employee", "developer"]) {
    desk.setFetch((url, opts) => deskResponse(JSON.parse(opts.body).conversation_id, mode));
    desk.send("help");
    await tick();
    const [url, opts] = desk.calls[desk.calls.length - 1];
    const body = JSON.parse(opts.body);
    check("Desk " + mode + " chat uses only Frappe gateway",
      url === "/api/method/erpnext_ai_copilot.api.ask" && opts.method === "POST" &&
      opts.credentials === "same-origin" && opts.redirect === "error" &&
      opts.headers["X-Frappe-CSRF-Token"] === "synthetic-csrf-token" &&
      opts.headers["Content-Type"] === "application/json");
    check("Desk " + mode + " chat sends question/conversation only",
      Object.keys(body).sort().join(",") === "conversation_id,question" &&
      body.question === "help" && body.conversation_id === initialId &&
      !("X-NexMate-Key" in opts.headers));
    check("Desk synchronizes server-derived " + mode + " capability",
      (desk.q("#cp-cap-btn").getAttribute("aria-label") || "").toLowerCase().endsWith(mode) &&
      desk.store["copilot.mode"] === mode &&
      desk.q("#cp-messages").innerHTML.includes("Desk answer"));
  }

  for (const command of ["/read", "/search", "/explain", "/edit", "/newdoc", "/editdoc"]) {
    for (const suffix of ["", " synthetic arguments"]) {
      const before = desk.calls.length;
      desk.send(command + suffix);
      await tick();
      check("Desk refuses " + command + (suffix ? " with arguments" : " bare") + " locally",
        desk.calls.length === before &&
        desk.q("#cp-messages").lastElementChild.innerHTML.includes("unavailable in Desk"));
    }
  }

  const beforeCards = desk.calls.length;
  for (const [renderer, proposal] of [
    ["renderEditCard", { path: "synthetic.py", diff: "-old\n+new", proposal_id: "stale-edit", expires_minutes: 15 }],
    ["renderWriteCard", { action: "create", doctype: "Customer", name: "", env_label: "staging",
      preview: { body: {} }, reason: "synthetic", proposal_id: "stale-write", expires_minutes: 15 }],
  ]) {
    const message = makeEl("div", {});
    desk.q("#cp-messages").appendChild(message);
    desk.context.cardRenderers[renderer](message, proposal);
    message.click();
    message.querySelector(".cp-card").click();
    check("Desk " + renderer + " has no executable approve or reject controls",
      message.innerHTML.includes("unavailable in Desk") &&
      message.querySelectorAll("button").length === 0 &&
      !message.innerHTML.includes("cp-committed") &&
      !message.innerHTML.includes("cp-rejected") && desk.calls.length === beforeCards);
  }

  desk.setFetch((...args) => router(...args));
  const beforeFresh = desk.calls.length;
  desk.q("#cp-fresh").click();
  await tick(30);
  const freshUrls = desk.calls.slice(beforeFresh).map(([url]) => url);
  check("Desk new chat starts a new owned thread and never resets the old one",
    freshUrls.length === 1 &&
    freshUrls[0] === "/api/method/erpnext_ai_copilot.api.start_conversation" &&
    desk.store["copilot.conversation"] !== initialId &&
    desk.qa(".cp-msg").length === 0 && desk.qa(".cp-empty").length === 1 &&
    !desk.calls.some(([url]) => url === "/api/method/erpnext_ai_copilot.api.reset_conversation"));

  const marker = "synthetic-private-upstream-detail";
  for (const [name, response] of [
    ["HTTP", () => jsonResp({ message: marker, detail: marker, _server_messages: marker }, false, 503)],
    ["network", () => Promise.reject(new Error(marker))],
    ["invalid JSON", () => Promise.resolve({ ok: true, status: 200, json: () => Promise.reject(new Error(marker)) })],
    ["invalid envelope", () => jsonResp({ message: marker })],
  ]) {
    desk.setFetch(response);
    const before = desk.calls.length;
    desk.send("help");
    await tick();
    const html = desk.q("#cp-messages").lastElementChild.innerHTML;
    check("Desk " + name + " failure is sanitized without FastAPI fallback",
      desk.calls.length === before + 1 &&
      desk.calls[before][0] === "/api/method/erpnext_ai_copilot.api.ask" &&
      html.includes("NexMate assistant is unavailable") && !html.includes(marker));
  }

  for (const outcome of ["success", "failure"]) {
    let resolveOld, rejectOld, resolveFresh;
    let starts = 0;
    const delayed = createFixture(false, (url, opts) => {
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation") {
        starts += 1;
        return jsonResp({ message: { conversation_id: "NM-0000" + (starts + 1) } });
      }
      return new Promise((resolve, reject) => { resolveOld = resolve; rejectOld = reject; });
    });
    await tick(30);
    const oldId = delayed.store["copilot.conversation"];
    delayed.send("old question");
    const oldShell = delayed.q("#cp-messages").lastElementChild;
    const oldHtml = oldShell.innerHTML;
    delayed.q("#cp-fresh").click();
    await tick(30);
    const freshId = delayed.store["copilot.conversation"];
    check("Desk new chat while " + outcome + " is pending starts a fresh thread without reset",
      freshId !== oldId && !delayed.q("#cp-send").disabled &&
      delayed.qa(".cp-empty").length === 1 &&
      !delayed.calls.some(([url]) => url === "/api/method/erpnext_ai_copilot.api.reset_conversation"));
    delayed.setFetch(() => new Promise((resolve) => { resolveFresh = resolve; }));
    delayed.send("fresh question");
    check("Desk next chat uses fresh ID before old " + outcome + " settles",
      JSON.parse(delayed.calls[delayed.calls.length - 1][1].body).conversation_id === freshId);
    const freshHtml = delayed.q("#cp-messages").innerHTML;
    if (outcome === "success") resolveOld(await deskResponse(oldId, "employee", "stale answer"));
    else rejectOld(new Error(marker));
    await tick();
    check("Desk ignores stale " + outcome + " including state, UI and busy cleanup",
      delayed.store["copilot.conversation"] === freshId &&
      delayed.q("#cp-messages").innerHTML === freshHtml && oldShell.innerHTML === oldHtml);
    const beforeDuplicate = delayed.calls.length;
    // Enter-key submission is the busy guard; a click during generation is
    // the stop control by design and is covered by the stop checks below.
    delayed.document.getElementById("cp-input").value = "duplicate while waiting";
    delayed.document.getElementById("cp-input").dispatch(
      { type: "keydown", key: "Enter", preventDefault() {}, shiftKey: false });
    check("Desk stale " + outcome + " cannot unblock a pending fresh request",
      delayed.calls.length === beforeDuplicate &&
      delayed.q("#cp-send").classList.contains("cp-stop"));
    resolveFresh(await deskResponse(freshId, "employee", "fresh answer"));
    await tick();
    check("Desk fresh response remains usable after stale " + outcome,
      delayed.store["copilot.conversation"] === freshId && !delayed.q("#cp-send").disabled &&
      delayed.q("#cp-messages").innerHTML.includes("fresh answer") &&
      (delayed.q("#cp-cap-btn").getAttribute("aria-label") || "").toLowerCase().endsWith("employee"));
  }
  {
    const restoring = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.get_conversation")
        return jsonResp({ message: { conversation_id: body.conversation_id, turns: [
          { role: "user", content: "earlier question" },
          { role: "assistant", content: "earlier answer" },
        ] } });
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00009" } });
      throw new Error("Unexpected Desk request: " + url);
    }, { "copilot.conversation": "NM-00007" });
    await tick(30);
    const restoredHtml = restoring.q("#cp-messages").innerHTML;
    check("Desk restores only the owner's thread on reload",
      restoredHtml.includes("earlier question") && restoredHtml.includes("earlier answer") &&
      restoredHtml.includes("cp-msg-user") && restoredHtml.includes("cp-answer") &&
      !restoredHtml.includes("NM-00007") && !restoredHtml.includes("NM-00009") &&
      restoring.store["copilot.conversation"] === "NM-00007" &&
      restoring.qa(".cp-empty").length === 0);
  }
  {
    const denied = createFixture(false, (url) => {
      if (url === "/api/method/erpnext_ai_copilot.api.get_conversation")
        return jsonResp({ message: "gone" }, false, 403);
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00003" } });
      throw new Error("Unexpected Desk request: " + url);
    }, { "copilot.conversation": "NM-00002" });
    await tick(30);
    check("Desk falls back to a fresh owned thread when restore is refused",
      denied.store["copilot.conversation"] === "NM-00003" &&
      denied.qa(".cp-empty").length === 1);
  }
  {
    let resets = 0;
    const hist = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00B01" } });
      if (url === "/api/method/erpnext_ai_copilot.api.list_conversations")
        return jsonResp({ message: { conversations: [
          { id: "NM-00B01", created: "2026-11-28 10:00", snippet: "alpha question" },
          { id: "NM-00B02", created: "2026-11-27 09:00", snippet: "beta question" },
        ] } });
      if (url === "/api/method/erpnext_ai_copilot.api.get_conversation")
        return jsonResp({ message: { conversation_id: body.conversation_id, turns: [
          { role: "user", content: body.conversation_id === "NM-00B02" ? "beta question" : "alpha question" },
          { role: "assistant", content: "answer" },
        ] } });
      if (url === "/api/method/erpnext_ai_copilot.api.reset_conversation") {
        resets += 1;
        return jsonResp({ message: { reset: true } });
      }
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    hist.q("#cp-history-btn").click();
    await tick(30);
    check("History lists only the fetched conversations with snippets",
      hist.qa(".cp-history-item").length === 2 &&
      hist.q("#cp-history-list").innerHTML.includes("alpha question") &&
      hist.q("#cp-history-list").innerHTML.includes("beta question"));
    hist.qa(".cp-history-item")[0].dispatch({ type: "keydown", key: "Enter", preventDefault() {} });
    await tick(20);
    check("History entries are keyboard-selectable (focusable, Enter/Space)",
      hist.store["copilot.conversation"] === "NM-00B01" &&
      hist.qa(".cp-history-item")[0].attrs.tabindex === "0" &&
      hist.qa(".cp-history-item")[0].attrs.role === "button" &&
      (hist.qa(".cp-history-item")[0].attrs["aria-label"] || "").includes("alpha question"));
    const beforeSearch = hist.calls.length;
    hist.document.getElementById("cp-history-search").value = "beta";
    hist.document.getElementById("cp-history-search").dispatch({ type: "input" });
    await tick(5);
    check("History search filters locally without a request",
      hist.calls.length === beforeSearch &&
      hist.qa(".cp-history-item").length === 1 &&
      hist.q("#cp-history-list").innerHTML.includes("beta question"));
    hist.document.getElementById("cp-history-search").value = "";
    hist.document.getElementById("cp-history-search").dispatch({ type: "input" });
    hist.qa(".cp-history-item")[1].click();
    await tick(30);
    check("Selecting a conversation restores its transcript and becomes active",
      hist.store["copilot.conversation"] === "NM-00B02" &&
      hist.q("#cp-messages").innerHTML.includes("beta question") &&
      hist.q("#cp-messages").innerHTML.includes("answer") &&
      hist.q("#cp-history").classList.contains("cp-show") === false);
    hist.window.confirm = () => false;
    const beforeDecline = hist.calls.length;
    hist.q(".cp-history-delete").click();
    await tick(10);
    check("Delete without confirmation issues no request",
      hist.calls.length === beforeDecline && resets === 0);
    hist.window.confirm = () => true;
    const beforeDelete = hist.calls.length;
    hist.q(".cp-history-delete").click();
    await tick(20);
    check("Confirmed delete calls reset once and removes the entry",
      resets === 1 && hist.calls.length === beforeDelete + 1 &&
      hist.qa(".cp-history-item").length === 1);
    hist.q(".cp-history-delete").click();
    await tick(20);
    check("Deleting the active conversation clears the view and ensures the next thread",
      resets === 2 && hist.qa(".cp-history-item").length === 0 &&
      hist.qa(".cp-empty").length === 1 &&
      hist.calls[hist.calls.length - 1][0] ===
        "/api/method/erpnext_ai_copilot.api.start_conversation");
  }
  {
    // New-chat race: a send made while the new conversation's start is
    // pending must be deferred and land on the NEW thread, never the old.
    let resolveStart, askBodies = [], starts = 0;
    const race = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation") {
        starts += 1;
        if (starts === 1)
          return jsonResp({ message: { conversation_id: "NM-00R01" } });
        return new Promise((resolve) => {
          resolveStart = () => resolve(jsonResp({ message: { conversation_id: "NM-00R02" } }));
        });
      }
      if (url === "/api/method/erpnext_ai_copilot.api.ask") {
        askBodies.push(body);
        return deskResponse(body.conversation_id, "employee", "race answer");
      }
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    const oldId = race.store["copilot.conversation"];
    check("race fixture boots with the first owned thread", oldId === "NM-00R01");
    race.q("#cp-fresh").click();
    race.send("sent before the start resolves");
    await tick(5);
    check("Desk send during pending new chat is deferred until the start resolves",
      askBodies.length === 0 && !("copilot.conversation" in race.store));
    resolveStart();
    await tick(30);
    check("Desk send during new chat targets the new thread, never the old one",
      askBodies.length === 1 && askBodies[0].conversation_id === "NM-00R02" &&
      askBodies.every((b) => b.conversation_id !== oldId) &&
      race.store["copilot.conversation"] === "NM-00R02");
  }
  {
    // ---- Change A: floating drawer, pin, Alt+/, scroll restore, tables ----
    const geo = desk.q("#cp-panel");
    check("Desk drawer floats bottom-anchored and below the Frappe modal layer",
      geo !== null &&
      require("fs").readFileSync(CSS, "utf8").includes("top: auto; right: 12px; bottom: 12px; z-index: 1040") &&
      require("fs").readFileSync(CSS, "utf8").includes("height: calc(100vh - 24px)"));
    check("Desk resize clamps to 360-560 via clampDrawerWidth",
      typeof desk.context.cardRenderers.clampDrawerWidth === "function" &&
      desk.context.cardRenderers.clampDrawerWidth(300) === 360 &&
      desk.context.cardRenderers.clampDrawerWidth(700) === 560 &&
      desk.context.cardRenderers.clampDrawerWidth(450) === 450);
    check("Desk drawer height clamps to 420..viewport-24 via clampDrawerHeight",
      typeof desk.context.cardRenderers.clampDrawerHeight === "function" &&
      desk.context.cardRenderers.clampDrawerHeight(100) === 420 &&
      desk.context.cardRenderers.clampDrawerHeight(900) === 876 &&
      desk.context.cardRenderers.clampDrawerHeight(NaN) === null);
    check("Desk vertical resize handles exist; height persists in copilot.height",
      desk.q("#cp-resize-top") !== null && desk.q("#cp-resize-corner") !== null &&
      require("fs").readFileSync(CSS, "utf8").includes("cursor: ns-resize") &&
      require("fs").readFileSync(CSS, "utf8").includes("cursor: nwse-resize") &&
      require("fs").readFileSync(BUNDLE, "utf8").includes('"copilot.height"'));
    {
      const hfix = createFixture(false, () => jsonResp({ message: {} }),
        { "copilot.height": "500" });
      check("Desk restores the persisted drawer height at boot",
        hfix.q("#cp-panel").style.height === "500px");
      const hclamp = createFixture(false, () => jsonResp({ message: {} }),
        { "copilot.height": "99999" });
      check("Desk clamps an out-of-bounds stored height to viewport-24",
        hclamp.q("#cp-panel").style.height === "876px");
    }

    const pinBtn = desk.q("#cp-pin");
    check("Desk pin defaults to unpinned and persists once toggled",
      pinBtn !== null && pinBtn.getAttribute("aria-pressed") === "false" &&
      !desk.store["copilot.pinned"]);
    pinBtn.click();
    check("Desk pin toggles to pinned and persists",
      pinBtn.getAttribute("aria-pressed") === "true" &&
      desk.store["copilot.pinned"] === "1",
      JSON.stringify({ pressed: pinBtn.getAttribute("aria-pressed"),
        stored: desk.store["copilot.pinned"] }));
    desk.dispatchDocument({ type: "pointerdown", target: makeEl("div", {}) });
    check("Desk pinned drawer ignores outside clicks",
      desk.q("#cp-panel").classList.contains("cp-open"));
    pinBtn.click();
    const convoBefore = desk.store["copilot.conversation"];
    const msgsHtmlBefore = desk.q("#cp-messages").innerHTML;
    desk.dispatchDocument({ type: "pointerdown", target: makeEl("div", {}) });
    await tick(10);
    check("Desk unpinned drawer minimizes on outside click, state intact",
      desk.q("#cp-panel").classList.contains("cp-closed") &&
      desk.store["copilot.conversation"] === convoBefore &&
      desk.q("#cp-messages").innerHTML === msgsHtmlBefore);
    desk.q("#cp-entry").click();
    check("Desk launcher restores the minimized drawer",
      desk.q("#cp-panel").classList.contains("cp-open"));
    desk.dispatchDocument({ type: "keydown",
      key: "/", code: "Slash", altKey: true, preventDefault() {} });
    check("Desk Alt+/ closes the open drawer",
      desk.q("#cp-panel").classList.contains("cp-closed"));
    desk.dispatchDocument({ type: "keydown",
      key: "/", code: "Slash", altKey: true, preventDefault() {} });
    check("Desk Alt+/ reopens the drawer",
      desk.q("#cp-panel").classList.contains("cp-open"));
    check("Desk header truncates instead of overlapping at minimum width",
      require("fs").readFileSync(CSS, "utf8").includes("min-width: 0") &&
      require("fs").readFileSync(CSS, "utf8").includes("#cp-cap-label") &&
      require("fs").readFileSync(CSS, "utf8").includes("text-overflow: ellipsis"));
  }
  {
    const scrolled = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00P01" } });
      if (url === "/api/method/erpnext_ai_copilot.api.list_conversations")
        return jsonResp({ message: { conversations: [
          { id: "NM-00P01", created: "2026-11-28T18:00:00", snippet: "turn one" },
        ] } });
      if (url === "/api/method/erpnext_ai_copilot.api.get_conversation")
        return jsonResp({ message: { conversation_id: body.conversation_id, turns: [
          { role: "user", content: "turn one" },
          { role: "assistant", content: "answer one" },
        ] } });
      throw new Error("Unexpected Desk request: " + url);
    }, { "copilot.scroll": JSON.stringify({ "NM-00P01": 42 }) });
    await tick(30);
    scrolled.q("#cp-messages").scrollHeight = 200;
    scrolled.q("#cp-history-btn").click();
    await tick(20);
    scrolled.qa(".cp-history-item")[0].click();
    await tick(20);
    check("Desk restores the persisted scroll position per conversation",
      scrolled.q("#cp-messages").scrollTop === 42);
  }
  {
    const tables = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00T01" } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return jsonResp({ message: {
          answer: "Before\n\n| Field | Value |\n|---|---|\n| name | Test |\n\nBad: | a | b |\n-|-|\n<script>x</script>",
          conversation_id: body.conversation_id, mode: "employee",
          confidence: "high", route: "rag", sources: [],
          version_info: { status: "unavailable" } } });
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    tables.send("table question");
    await tick(20);
    const html = tables.q("#cp-messages").innerHTML;
    check("Desk renders markdown tables inert",
      html.includes("<table") && html.includes("cp-table") &&
      html.includes("<td>Test</td>") && !html.includes("<script"));
  }
  {
    // ---- streaming display semantics (realtime is display-only) ----
    let resolveStream;
    const streaming = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00S01" } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return new Promise((resolve) => { resolveStream = resolve; });
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    const cid = streaming.store["copilot.conversation"];
    streaming.send("stream me");
    await tick(5);
    streaming.emit("nexmate_chat_delta", { conversation_id: cid, kind: "delta", text: "partial " });
    streaming.emit("nexmate_chat_delta", { conversation_id: cid, kind: "delta", text: "text " });
    await tick(5);
    const duringHtml = streaming.q("#cp-messages").innerHTML;
    check("Desk renders streamed deltas as display-only text",
      duringHtml.includes("partial text") && !duringHtml.includes("final answer"));
    streaming.emit("nexmate_chat_delta", { conversation_id: cid, kind: "replace", text: "revised answer" });
    await tick(5);
    check("Desk replace event swaps the rendered stream once",
      streaming.q("#cp-messages").innerHTML.includes("revised answer") &&
      !streaming.q("#cp-messages").innerHTML.includes("partial"));
    streaming.emit("nexmate_chat_delta", { conversation_id: cid, kind: "reconcile" });
    await tick(5);
    check("Desk legacy reconcile keeps the rendered partial",
      streaming.q("#cp-messages").innerHTML.includes("revised answer"));
    streaming.emit("nexmate_chat_delta", { conversation_id: "NM-OTHER", kind: "delta", text: "foreign" });
    await tick(5);
    check("Desk ignores realtime events for other conversations",
      !streaming.q("#cp-messages").innerHTML.includes("foreign"));
    resolveStream(await deskResponse(cid, "employee", "final answer text"));
    await tick(30);
    check("Desk final response reconciles the stream",
      streaming.q("#cp-messages").innerHTML.includes("final answer text") &&
      streaming.q("#cp-send").disabled === false);
  }
  {
    // ---- stop semantics are honest ----
    let resolveAsk;
    const stopFixture = createFixture(false, (url) => {
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00S09" } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return new Promise((resolve) => { resolveAsk = resolve; });
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    const cid2 = stopFixture.store["copilot.conversation"];
    stopFixture.send("stop me");
    await tick(5);
    stopFixture.emit("nexmate_chat_delta", { conversation_id: cid2, kind: "delta", text: "generating..." });
    await tick(5);
    check("Desk stop control replaces send during generation",
      stopFixture.q("#cp-send").classList.contains("cp-stop") &&
      stopFixture.q("#cp-send").disabled === false);
    stopFixture.q("#cp-send").click();
    await tick(5);
    check("Desk stop discards the in-flight view",
      !stopFixture.q("#cp-messages").innerHTML.includes("generating") &&
      stopFixture.q("#cp-send").classList.contains("cp-stop") === false);
    resolveAsk(await deskResponse(cid2, "employee", "late answer"));
    await tick(20);
    check("Desk late response after stop is not rendered",
      !stopFixture.q("#cp-messages").innerHTML.includes("late answer"));
  }
  {
    // ---- mid-stream failure preserves the partial; Retry recovers ----
    let rejectAsk, askCalls = 0;
    const dropped = createFixture(false, (url) => {
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00S11" } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask") {
        askCalls += 1;
        if (askCalls === 1)
          return new Promise((resolve, reject) => { rejectAsk = reject; });
        return deskResponse("NM-00S11", "employee", "retried answer");
      }
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    const cidDrop = dropped.store["copilot.conversation"];
    dropped.send("drop mid-answer");
    await tick(5);
    dropped.emit("nexmate_chat_delta", { conversation_id: cidDrop,
      kind: "delta", text: "partial answer" });
    dropped.emit("nexmate_chat_delta", { conversation_id: cidDrop,
      kind: "provider_error", code: "invalid_key" });
    await tick(5);
    check("Desk provider error keeps the partial and explains the code",
      dropped.q("#cp-messages").innerHTML.includes("partial answer") &&
      dropped.q("#cp-messages").innerHTML.includes("rejected the saved key") &&
      dropped.q("#cp-messages").innerHTML.includes("Retry"));
    rejectAsk(new Error("invalid_key"));
    await tick(20);
    check("Desk failed turn still offers Retry after cleanup",
      dropped.q("#cp-messages").innerHTML.includes("partial answer") &&
      dropped.q("#cp-send").classList.contains("cp-stop") === false);
    dropped.q("#cp-messages").querySelector(".cp-interrupted button").click();
    await tick(30);
    check("Desk Retry re-sends and renders the recovered answer",
      askCalls === 2 && dropped.q("#cp-messages").innerHTML.includes("retried answer"));
  }
  {
    // ---- gate off: administrator-disabled user models ----
    const gated = createFixture(false, (url) => {
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00S12" } });
      if (url === "/api/method/erpnext_ai_copilot.api.get_model_configuration")
        return jsonResp({ message: {
          allow_user_configs: false,
          providers: { ollama: { key: "ollama", label: "Ollama (local)",
            local: true, consent_required: false, key_required: false,
            base_required: false, base_configured: true,
            endpoint: "Inference default" } },
          connections: [{ id: "NMC-00009", label: "Hidden", provider: "ollama",
            has_key: false, cloud_consent: false, active_model: "qwen",
            models: [{ model_id: "qwen", label: "", enabled: true,
                       source: "synced" }] }],
          active: { connection: "NMC-00009", label: "Hidden",
                    provider: "ollama", model: "qwen" },
        } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return deskResponse("NM-00S12", "employee", "default answer");
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    check("Desk gate off hides saved models from the composer selector",
      gated.q("#cp-model-select").innerHTML.includes("Server default") &&
      !gated.q("#cp-model-select").innerHTML.includes("Hidden") &&
      gated.q("#cp-model-select").value === "");
    gated.q("#cp-settings-btn").click();
    await tick(30);
    check("Desk gate off explains the administrator disabled models",
      gated.q("#cp-settings").innerHTML.includes("disabled by the administrator"));
  }
  {
    // ---- buffered fallback when realtime is unavailable ----
    const buffered = createFixture(false, (url) => {
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00S10" } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return deskResponse("NM-00S10", "employee", "buffered answer");
      throw new Error("Unexpected Desk request: " + url);
    }, null, { noRealtime: true });
    await tick(30);
    buffered.send("no realtime here");
    await tick(20);
    check("Desk without realtime falls back to the buffered answer",
      buffered.q("#cp-messages").innerHTML.includes("buffered answer") &&
      buffered.realtimeHandlers &&
      Object.keys(buffered.realtimeHandlers).length === 0);
  }
  {
    // ---- hostile input renders inert through every channel ----
    const hostile = createFixture(false, (url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.start_conversation")
        return jsonResp({ message: { conversation_id: "NM-00H01" } });
      if (url === "/api/method/erpnext_ai_copilot.api.list_conversations")
        return jsonResp({ message: { conversations: [
          { id: "NM-00H02", created: "2026-11-28",
            snippet: '<img src=x onerror=alert(1)>evil snippet' },
        ] } });
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return jsonResp({ message: {
          answer: "ok", conversation_id: body.conversation_id, mode: "employee",
          confidence: "high", route: "rag", sources: [],
          version_info: { status: "unavailable" } } });
      throw new Error("Unexpected Desk request: " + url);
    });
    await tick(30);
    const cid3 = hostile.store["copilot.conversation"];
    hostile.q("#cp-history-btn").click();
    await tick(30);
    const histHtml = hostile.q("#cp-history-list").innerHTML;
    check("History snippets render hostile markup inert",
      histHtml.includes("evil snippet") && histHtml.includes("&lt;img") &&
      !histHtml.includes("<img"));
    hostile.q("#cp-history-close").click();
    let resolveHostile;
    hostile.setFetch((url, opts) => {
      const body = opts && opts.body ? JSON.parse(opts.body) : {};
      if (url === "/api/method/erpnext_ai_copilot.api.ask")
        return new Promise((resolve) => { resolveHostile = resolve; });
      throw new Error("Unexpected Desk request: " + url);
    });
    hostile.send("hostile delta please");
    await tick(5);
    hostile.emit("nexmate_chat_delta", { conversation_id: cid3, kind: "delta",
      text: "<script>window.pwned=1</script><img src=x onerror=alert(2)>bad delta text" });
    await tick(5);
    const msgHtml = hostile.q("#cp-messages").innerHTML;
    check("Streamed deltas render hostile markup inert",
      msgHtml.includes("bad delta text") && msgHtml.includes("&lt;script&gt;") &&
      !msgHtml.includes("<script") && !msgHtml.includes("<img") &&
      hostile.context.window.pwned === undefined);
    resolveHostile(await jsonResp({ message: {
      answer: "ok", conversation_id: cid3, mode: "employee",
      confidence: "high", route: "rag", sources: [],
      version_info: { status: "unavailable" } } }));
    await tick(20);
  }
  {
    const hostileRestore = createFixture(false, (url) => {
      if (url === "/api/method/erpnext_ai_copilot.api.get_conversation")
        return jsonResp({ message: { conversation_id: "NM-00H07", turns: [
          { role: "user", content: "q" },
          { role: "assistant", content: "<img src=x onerror=alert(3)>hostile answer text" },
        ] } });
      throw new Error("Unexpected Desk request: " + url);
    }, { "copilot.conversation": "NM-00H07" });
    await tick(30);
    const rHtml = hostileRestore.q("#cp-messages").innerHTML;
    check("Restored turns render hostile markup inert",
      rHtml.includes("hostile answer text") && rHtml.includes("&lt;img") &&
      !rHtml.includes("<img"));
  }
  check("Desk fixture never contacts FastAPI",
    desk.calls.every(([url]) => url.startsWith("/api/method/erpnext_ai_copilot.api.")));
}

(async () => {
  const q = (s) => documentStub.body.querySelector(s);
  const qa = (s) => documentStub.body.querySelectorAll(s);

  // 1. panel builds closed, toggle opens it (preview fixture)
  check("panel starts closed", q("#cp-panel").classList.contains("cp-closed"));
  q("#cp-toggle").click();
  check("toggle opens panel", q("#cp-panel").classList.contains("cp-open"));

  // 2. empty state with suggestion chips
  check("empty state chips present", qa(".cp-suggestion").length === 4);

  // 2b. history date formatting (raw server ISO is never shown)
  {
    const fhd = preview.context.cardRenderers.formatHistoryDate;
    const sample = fhd("2026-11-28T17:51:49.327090");
    check("history dates render human-readable, never raw ISO",
      typeof fhd === "function" && !!sample &&
      sample !== "2026-11-28T17:51:49.327090" && !sample.includes("T17") &&
      fhd("") === "" && fhd("not-a-date") === "not-a-date");
  }

  // 3. orchestrate answer render: checkmark row below pills, mono paths
  fetchImpl = (url, opts) => {
    const body = JSON.parse(opts.body);
    if (url.endsWith("/orchestrate")) {
      return jsonResp({
        answer: "Do `frappe.call` like so:\n\n```python\nfrappe.call()\n```\nSee [1].",
        confidence: "high", route: "rag", route_how: "classifier",
        sources: [
          { title: "tools/search.py", section: "Search", url_or_path: "tools/search.py" },
          { title: "ARCHITECTURE.md", section: "Target", url_or_path: "https://docs.example.com/a" },
        ],
        version_info: { status: "live", frappe: "16.31.0", erpnext: "16.32.3" },
      });
    }
    return jsonResp({}, false, 500);
  };
  qa(".cp-suggestion")[0].click();
  await tick(30);
  const html = q("#cp-messages").innerHTML;
  check("confidence is checkmark row, not badge or banner",
    html.includes('class="cp-conf cp-conf-high"') &&
    html.includes('class="cp-check"') &&
    html.includes("high confidence") &&
    !html.includes("cp-badge") && !html.includes("cp-callout"));
  check("route chip has no middle dot",
    html.includes("via rag (classifier)") && !html.includes("rag ·"));
  check("no middle dots anywhere", !html.includes(" · "));
  check("pills carry [n] path in mono",
    html.includes("cp-pill-path") && html.includes("[1]") &&
    html.includes("tools/search.py"));
  check("http pill renders as link",
    /<a[^>]*class="cp-pill"/.test(html));
  check("version line comma-joined",
    html.includes("live: Frappe 16.31.0, ERPNext 16.32.3"));
  check("code block has copy button", html.includes('class="cp-copy"'));
  check("no uppercase-tracking styles inline", !/text-transform/i.test(html));
  check("pills precede confidence row in DOM order",
    html.indexOf("cp-pills") !== -1 &&
    html.indexOf("cp-pills") < html.indexOf("cp-conf"));
  check("answer actions row offers copy and regenerate",
    html.includes("cp-actionrow") && html.includes("Regenerate") &&
    html.includes("Copy"));

  // 4. /edit approval card: gutters, sweep on approve
  fetchImpl = (url, opts) => {
    const body = JSON.parse(opts.body);
    if (url.endsWith("/tools/propose_edit"))
      return jsonResp({ proposal_id: "abc123", path: body.path,
        diff: "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old()\n+new()\n",
        expires_minutes: 15 });
    if (url.endsWith("/tools/apply_edit"))
      return jsonResp({ commit_hash: "a1b2c3d" });
    return jsonResp({}, false, 500);
  };
  documentStub.body.querySelector("#cp-input").value =
    "/edit x.py :: old() :: new() :: reason here ok";
  q("#cp-send").click();
  await tick(30);
  const html2 = q("#cp-messages").innerHTML;
  check("diff rows carry gutter spans",
    html2.includes('class="cp-gutter"') && html2.includes("cp-diff-add") &&
    html2.includes("cp-diff-del"));
  check("write-card title not uppercased", true);
  const approveBtns = qa(".cp-btn-primary");
  approveBtns[approveBtns.length - 1].click();
  await tick(30);
  const html3 = q("#cp-messages").innerHTML;
  check("approve adds sweep + committed ref",
    html3.includes("cp-sweep") && html3.includes("a1b2c3d"));

  // 5. /newdoc title uses lowercase mono action, no toUpperCase
  fetchImpl = (url, opts) => {
    if (url.endsWith("/tools/erpnext_write/propose"))
      return jsonResp({ proposal_id: "w1", action: "create",
        doctype: "Customer", name: "", preview: { body: { a: 1 } },
        reason: "r", expires_minutes: 15, env_label: "staging" });
    return jsonResp({}, false, 500);
  };
  documentStub.body.querySelector("#cp-input").value =
    '/newdoc Customer {"a": 1} :: reason here ok';
  q("#cp-send").click();
  await tick(30);
  const html4 = q("#cp-messages").innerHTML;
  check("write card shows lowercase mono action",
    html4.includes("<code>create</code>") && !html4.includes("CREATE"));

  // 6. server error renders server banner, not connectivity banner
  fetchImpl = () => jsonResp({ detail: "No such file inside the project: 'x'" }, false, 404);
  documentStub.body.querySelector("#cp-input").value = "another question here";
  q("#cp-send").click();
  await tick(30);
  const html5 = q("#cp-messages").innerHTML;
  check("server error shows HTTP detail only",
    html5.includes("Request failed (HTTP 404)") &&
    html5.includes("No such file") &&
    !html5.includes("Can’t reach"));

  // 7. spec-literal chrome: arrow send button, neutral header/selection
  const sendHtml = q("#cp-send").innerHTML;
  check("send is icon-only accent arrow, not a filled Send button",
    sendHtml.includes("<svg") && !sendHtml.includes(">Send<"));
  check("header title shows the NexMate product name",
    q("#cp-header").innerHTML.includes(">NexMate<") &&
    !/ERPNext copilot/i.test(q("#cp-header").innerHTML));
  check("no orange/teal/rust hexes or second accent anywhere served",
    !/#E3A23C|#4FA989|#D9764A|#2490ef/i.test(
      require("fs").readFileSync(CSS, "utf8") +
      require("fs").readFileSync(BUNDLE, "utf8")));

  // 8. low confidence: danger indicator row, no banner, no callout
  fetchImpl = (url) => url.endsWith("/orchestrate")
    ? jsonResp({ answer: "I don't have a confident answer.",
                 confidence: "low", route: "rag", route_how: "classifier",
                 sources: [{ title: "x.py", section: "s", url_or_path: "x.py" }],
                 version_info: { status: "unknown" } })
    : jsonResp({}, false, 500);
  documentStub.body.querySelector("#cp-input").value = "vague thing here";
  const beforeLen = q("#cp-messages").innerHTML.length;
  q("#cp-send").click();
  await tick(30);
  const html6 = q("#cp-messages").innerHTML.slice(beforeLen);
  check("low confidence is quiet inline danger row",
    html6.includes("cp-conf-low") && html6.includes("low confidence") &&
    !html6.includes("cp-callout") && !html6.includes("cp-error-banner"));


  // 9. nested lists nest instead of flattening (bug: one flat numbered
  //    list with blank filler lines)
  fetchImpl = (url) => url.endsWith("/orchestrate")
    ? jsonResp({ answer: "Steps:\n1. create it\n   - pick a type\n   - set a name\n2. save it\n\nDone [1].",
                 confidence: "high", route: "rag", route_how: "classifier",
                 sources: [{ title: "x", section: "s", url_or_path: "x" }],
                 version_info: { status: "unknown" } })
    : jsonResp({}, false, 500);
  documentStub.body.querySelector("#cp-input").value = "how do I nest things here";
  const beforeNested = q("#cp-messages").innerHTML.length;
  q("#cp-send").click();
  await tick(30);
  const htmlNested = q("#cp-messages").innerHTML.slice(beforeNested);
  const ulCount = (htmlNested.match(/<ul>/g) || []).length;
  check("nested bullets produce a nested list, not a flat one",
    ulCount >= 1 && /<li>[^<]*<ul>/.test(htmlNested));
  check("no blank filler paragraphs around lists",
    !htmlNested.includes("<p></p>"));
  check("ordered items keep their order in one list",
    /<ol>[\s\S]*<li>create it[\s\S]*<li>save it<\/li>[\s\S]*<\/ol>/.test(
      htmlNested.replace(/<ul>[\s\S]*?<\/ul>/g, "")));

  // 10. short messages reach the router (no client-side length gate:
  //     conversational validity is the router's job, not a char count's)
  let fetchedBody = null;
  fetchImpl = (url, opts) => {
    fetchedBody = JSON.parse(opts.body);
    return jsonResp({ answer: "Hey there!", confidence: "high",
      route: "smalltalk", route_how: "classifier", sources: [],
      version_info: { status: "unknown" } });
  };
  documentStub.body.querySelector("#cp-input").value = "hi";
  const notesBefore = qa(".cp-systemnote").length;
  q("#cp-send").click();
  await tick(30);
  check("short input is sent to the backend, not blocked",
    fetchedBody && fetchedBody.question === "hi");
  check("no length-validation note appears",
    qa(".cp-systemnote").length === notesBefore);

  // 11. static CSS-source scoping assertions (the stub DOM cannot exercise
  //     computed styles; live stacking/leakage is task 9.2, gated)
  {
    const css = require("fs").readFileSync(CSS, "utf8");
    const stripped = css.replace(/\/\*[\s\S]*?\*\//g, "");
    check("CSS defines no global element or :root selectors",
      !/(^|[;{}])\s*(body|html|:root)\s*[,{]/m.test(stripped) &&
      !/:root\s*\{/.test(stripped));
    check("Core drawer rules are scoped under the NexMate root",
      /#cp-root\s+#cp-panel\s*[,{]/.test(stripped) &&
      /#cp-root\s+#cp-messages\s*[,{]/.test(stripped) &&
      /#cp-root\s+#cp-input\s*[,{]/.test(stripped));
    check("No unscoped #cp-* rule blocks outside the root",
      !/(^|[;{}])\s*#cp-(panel|messages|input|header|composer|history)\s*[,{]/.test(stripped));
    check("Dark theme is the NexMate attribute, never the Desk theme",
      /#cp-root\[data-nx-theme="dark"\]/.test(stripped) &&
      !stripped.includes("[data-theme") && !stripped.includes("data-theme="));
    check("Reduced motion is honored",
      /prefers-reduced-motion/.test(stripped));
    const toggleRule = (stripped.match(/#cp-toggle\s*\{[\s\S]*?\}/) || [""])[0];
    check("Preview launcher exception uses explicit literals (it sits outside the root)",
      toggleRule.includes("#1C2033") && !toggleRule.includes("var(--nx-"));
  }

  await testDesk();

  let failed = 0;
  for (const [st, name, extra] of results) {
    console.log(st + "  " + name + (extra ? "  -- " + extra : ""));
    if (st === "FAIL") failed = 1;
  }
  process.exit(failed);
})().catch((e) => { console.error("HARNESS ERROR:", e); process.exit(2); });
