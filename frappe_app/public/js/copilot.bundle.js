/* NexMate — ERPNext sidebar assistant (x-style-desk-chat-ui).
 *
 * Self-contained, dependency-free. Runs in two environments:
 *   - Frappe Desk: injected via app_include_js; the product surface is a
 *     full-height right-side drawer opened from the Desk navbar entry
 *     (no floating test toggle in Desk). Chat goes through authenticated
 *     Frappe methods only; streamed deltas arrive over Frappe realtime
 *     (nexmate_chat_delta) and are display-only until the validated
 *     response of the ask() call reconciles them.
 *   - Standalone preview (/ui/preview.html): window.COPILOT_API_BASE,
 *     stateless, buffered delivery, floating toggle as the test fixture.
 *
 * Visual identity: Midnight Signal (docs/UI_VISUAL_SPEC_updated.md —
 * the canonical tracked token tables; light + dark, scoped to #cp-root).
 *
 * Capabilities surfaced:
 *   - natural Q&A via ask() (route badge, version chips, citations,
 *     confidence styling, Frappe-owned conversation continuity)
 *   - conversation history: owner-bounded listing, switching, and an
 *     explicit confirmed per-conversation delete (reset_conversation);
 *     NEW CHAT NEVER DELETES — it always starts a new owned thread
 *   - send ↔ stop composer control (stop discards the in-flight view;
 *     the server-side turn may still complete and persist)
 *   - per-answer actions: copy + regenerate (re-issues the stored
 *     question through the normal gateway path)
 *   - slash commands for every tool, incl. approval cards (preview only;
 *     Desk refuses them locally as unavailable)
 */
(function () {
  "use strict";

  // ---------- environment ----------
  var isPreview = !!(window.location && window.location.pathname === "/ui/preview.html");
  var deskUnavailable = "This action is unavailable in Desk. Chat is available.";
  var STREAM_EVENT = "nexmate_chat_delta";

  function apiBase() {
    if (window.COPILOT_API_BASE) return String(window.COPILOT_API_BASE);
    try {
      if (typeof frappe !== "undefined" && frappe.boot &&
          frappe.boot.copilot_settings && frappe.boot.copilot_settings.api_base)
        return String(frappe.boot.copilot_settings.api_base);
    } catch (e) { /* not in desk */ }
    return "http://127.0.0.1:8000";
  }

  // ---------- state ----------
  // Desk threads are Frappe-owned conversation records; the browser keeps
  // only the identifier. Preview is stateless and keeps no identifier.
  var S = {
    conversationId: null,
    conversationToken: 0,
    activeStreamToken: null,
    mode: "developer",
    theme: "light",
    busy: false,
    streaming: false,
    streamShell: null,
    streamText: "",
    abortController: null,
    pendingStart: null,
    navObserver: null,
    themeObserver: null,
    capOpen: false,
    pinned: false,
    turns: [],
    history: [],
    historyOpen: false,
    expanded: false,
    connections: [],
    modelInfo: null,
    active: null,
    settingsOpen: false,
    modelLoaded: false,
    editingConnection: null,
    newProvider: null,
    settingsMessage: null,
    streamInterrupted: false,
    streamErrorCode: null,
    streamQuestion: null,
    entryPoint: null,
    lastFocus: null,
    els: {},
  };

  function loadState() {
    try {
      S.conversationId = localStorage.getItem("copilot.conversation") || null;
      S.mode = localStorage.getItem("copilot.mode") || "developer";
      S.theme = localStorage.getItem("copilot.theme") || "light";
      // Drawer width (360–560), height (420–vh-24) and pin state persist
      // across reloads; pin defaults to UNPINNED on first run.
      var w = parseInt(localStorage.getItem("copilot.width"), 10);
      S.width = clampDrawerWidth(isNaN(w) ? 440 : w);
      var h = parseInt(localStorage.getItem("copilot.height"), 10);
      S.height = isNaN(h) ? null : h;
      var pin = localStorage.getItem("copilot.pinned");
      S.pinned = pin === "1";
      if (!localStorage.getItem("copilot.theme")) {
        // First use: respect the system preference (NexMate scope only).
        if (window.matchMedia &&
            window.matchMedia("(prefers-color-scheme: dark)").matches)
          S.theme = "dark";
      }
    } catch (e) { /* private mode */ }
  }
  function persist() {
    try {
      if (S.conversationId) localStorage.setItem("copilot.conversation", S.conversationId);
      else localStorage.removeItem("copilot.conversation");
      localStorage.setItem("copilot.mode", S.mode);
      localStorage.setItem("copilot.theme", S.theme);
    } catch (e) { /* ignore */ }
  }
  function newSession(rerender) {
    // Preview-only local reset; Desk uses startNewChat (never deletes).
    S.conversationToken++;
    S.busy = false;
    if (S.els.sendBtn) S.els.sendBtn.disabled = false;
    S.conversationId = null;
    persist();
    if (rerender !== false) {
      S.turns = [];
      S.els.messages.innerHTML = "";
      emptyState();
    }
  }

  // ---------- theme (NexMate scope only — never the Desk theme) ----------
  function applyTheme(theme) {
    S.theme = theme === "dark" ? "dark" : "light";
    if (S.els.root) {
      S.els.root.dataset.nxTheme = S.theme;
      seedFrappeTokens();
    }
    if (S.els.themeBtn) {
      S.els.themeBtn.title = S.theme === "dark"
        ? "Switch to light mode" : "Switch to dark mode";
    }
    if (S.els.themeLabel) {
      S.els.themeLabel.textContent = S.theme === "dark"
        ? "Switch to light mode" : "Dark mode";
    }
  }
  function toggleTheme() {
    applyTheme(S.theme === "dark" ? "light" : "dark");
    try { localStorage.setItem("copilot.theme", S.theme); } catch (e) { /* ignore */ }
  }

  // ---------- drawer geometry (floating, 360–560 × 420–vh-24) ----------
  var DRAWER_MIN_WIDTH = 360;
  var DRAWER_MAX_WIDTH = 560;
  var DRAWER_MIN_HEIGHT = 420;
  function clampDrawerWidth(w) {
    if (typeof w !== "number" || isNaN(w)) return 440;
    return Math.max(DRAWER_MIN_WIDTH, Math.min(DRAWER_MAX_WIDTH, w));
  }
  function clampDrawerHeight(h) {
    if (typeof h !== "number" || isNaN(h)) return null;
    var max = window.innerHeight - 24;
    return Math.max(DRAWER_MIN_HEIGHT, Math.min(max, h));
  }
  function applyDrawerWidth(w) {
    S.width = clampDrawerWidth(w);
    if (S.els.panel) S.els.panel.style.width = S.width + "px";
    return S.width;
  }
  function applyDrawerHeight(h) {
    S.height = clampDrawerHeight(h);
    if (S.els.panel && S.height) S.els.panel.style.height = S.height + "px";
    return S.height;
  }
  function persistWidth() {
    try { localStorage.setItem("copilot.width", String(S.width)); } catch (e) { /* ignore */ }
  }
  function persistHeight() {
    if (!S.height) return;
    try { localStorage.setItem("copilot.height", String(S.height)); } catch (e) { /* ignore */ }
  }
  function applyPinned(pinned) {
    S.pinned = !!pinned;
    if (S.els.pinBtn) {
      S.els.pinBtn.setAttribute("aria-pressed", S.pinned ? "true" : "false");
      S.els.pinBtn.title = S.pinned ? "Unpin (click outside minimizes)"
                                    : "Pin the drawer open";
      S.els.pinBtn.classList.toggle("cp-pinned", S.pinned);
    }
  }
  function setPinned(pinned) {
    applyPinned(pinned);
    // Persist only on an explicit toggle, never at build time.
    try { localStorage.setItem("copilot.pinned", S.pinned ? "1" : "0"); }
    catch (e) { /* ignore */ }
  }
  function togglePin() { setPinned(!S.pinned); }
  function deskThemeMode() {
    try {
      var t = document.documentElement.getAttribute("data-theme");
      return t === "dark" ? "dark" : (t === "light" ? "light" : null);
    } catch (e) { return null; }
  }
  function seedFrappeTokens() {
    // Read-only seed: the Desk theme's neutral variables prefill NexMate's
    // surface/text/border fallbacks so Light/Dark Desk modes map cleanly.
    // Only applied when the Desk theme mode matches the NexMate theme mode;
    // the accent and status colors are never overridden.
    if (!S.els.root) return;
    try {
      var desk = deskThemeMode();
      var match = desk && desk === S.theme;
      S.els.root.dataset.frappeSeed = match ? "1" : "0";
      if (!match) return;
      var cs = getComputedStyle(document.documentElement);
      var colorRe = /^(#(?:[0-9a-f]{3}|[0-9a-f]{6})|rgba?\([^)]+\))$/i;
      [["--frappe-card-bg", "--card-bg"],
       ["--frappe-border-color", "--border-color"],
       ["--frappe-text-color", "--text-color"],
       ["--frappe-bg-light-gray", "--bg-light-gray"]].forEach(function (pair) {
        var v = (cs.getPropertyValue(pair[1]) || "").trim();
        if (v && colorRe.test(v)) S.els.root.style.setProperty(pair[0], v);
      });
    } catch (e) { /* stub or unusual theme: defaults remain */ }
  }

  // ---------- transcript scroll persistence (per conversation) ----------
  var SCROLL_STORE_MAX = 20;
  function rememberScroll() {
    var id = S.conversationId;
    if (!id || !S.els.messages) return;
    var store;
    try { store = JSON.parse(localStorage.getItem("copilot.scroll") || "{}"); }
    catch (e) { store = {}; }
    var ids = Object.keys(store);
    if (ids.length >= SCROLL_STORE_MAX && !(id in store)) {
      delete store[ids[0]]; // LRU: oldest inserted key evicted first
    }
    store[id] = S.els.messages.scrollTop;
    try { localStorage.setItem("copilot.scroll", JSON.stringify(store)); }
    catch (e) { /* ignore */ }
  }
  function restoreScroll(id) {
    if (!S.els.messages) return;
    var store;
    try { store = JSON.parse(localStorage.getItem("copilot.scroll") || "{}"); }
    catch (e) { store = {}; }
    if (id && typeof store[id] === "number") {
      S.els.messages.scrollTop = Math.min(store[id], S.els.messages.scrollHeight);
    }
  }
  function bindScrollPersistence() {
    if (!S.els.messages) return;
    var timer = null;
    S.els.messages.addEventListener("scroll", function () {
      if (timer) return;
      timer = setTimeout(function () { timer = null; rememberScroll(); }, 250);
    });
  }

  // ---------- tiny helpers ----------
  function esc(t) {
    var d = document.createElement("div");
    d.textContent = t == null ? "" : String(t);
    return d.innerHTML;
  }
  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  }
  function copyText(text, btn) {
    function done() { btn.textContent = "Copied"; setTimeout(function () { btn.textContent = "Copy"; }, 1200); }
    if (navigator.clipboard && navigator.clipboard.writeText)
      navigator.clipboard.writeText(text).then(done, done);
    else { done(); }
  }

  // ---------- markdown-lite (escape first!) ----------
  // ---------- markdown lists: indent-aware, nesting-preserving ----------
  // A line-based block parser (not regex substitution): each item keeps
  // its indentation level, so nested lists nest instead of flattening
  // into one list, and blank lines between items don't spawn fillers.
  function renderLists(text) {
    var lines = text.split("\n");
    var out = [];
    var i = 0;
    function itemAt(idx) {
      var m = lines[idx].match(/^([ \t]*)([-*]|\d+[.)])\s+(.*)$/);
      if (!m) return null;
      return {
        indent: m[1].replace(/\t/g, "    ").length,
        ordered: /^\d/.test(m[2]),
        content: m[3],
      };
    }
    function parseList(base) {
      var html = "";
      var open = null;
      while (i < lines.length) {
        var it = itemAt(i);
        if (!it || it.indent < base) break;
        if (it.indent > base && open) {
          // deeper item: nested list inside the currently open <li>
          html += parseList(it.indent);
          // The nested call stops at the first blank/non-item line, which
          // may still belong to THIS list (e.g. a blank line before the
          // next sibling item). Skip blanks and resume if a sibling (or
          // deeper) item follows — otherwise the whole parent list dies
          // here and every top-level item becomes its own restarted list.
          while (i < lines.length && lines[i].trim() === "") i++;
          continue;
        }
        if (it.indent > base && !open) { base = it.indent; } // defensive
        var want = it.ordered ? "ol" : "ul";
        if (open && open !== want) { html += "</li></" + open + ">"; open = null; }
        if (!open) { html += "<" + want + ">"; open = want; }
        else { html += "</li>"; }
        html += "<li>" + it.content;
        i++;
        // slurp lines belonging to this item
        while (i < lines.length) {
          var ln = lines[i];
          if (ln.trim() === "") {
            // blank: stay in the list only if another item follows
            var j = i + 1;
            while (j < lines.length && lines[j].trim() === "") j++;
            var nx = j < lines.length ? itemAt(j) : null;
            if (nx && nx.indent >= base) { i = j; break; }
            break;
          }
          if (itemAt(i)) break; // next item (same or deeper level)
          var lead = lines[i].replace(/\t/g, "    ").match(/^ */)[0].length;
          if (lead > base && lines[i].trim() !== "") {
            html += "<br>" + lines[i].trim();
            i++;
          } else break;
        }
      }
      if (open) html += "</li></" + open + ">";
      return html;
    }
    while (i < lines.length) {
      var first = itemAt(i);
      if (first) out.push(parseList(first.indent));
      else { out.push(lines[i]); i++; }
    }
    return out.join("\n");
  }
  // Markdown pipe tables, rendered inside the escape-first pipeline: the
  // text is already escaped and inline-formatted, so cells are inert by
  // construction. Bounded (50 rows / 12 columns); anything malformed or
  // overbound falls back to plain text lines.
  function splitTableRow(line) {
    return line.replace(/^\s*\|/, "").replace(/\|\s*$/, "")
      .split("|").map(function (c) { return c.trim(); });
  }
  function isTableDelimiter(line) {
    if (line.indexOf("|") === -1 || line.indexOf("-") === -1) return false;
    var inner = line.replace(/^\s*\|/, "").replace(/\|\s*$/, "");
    return /^\s*:?-{2,}/.test(inner) && /^[\s:|\-]+$/.test(inner);
  }
  function renderTables(text) {
    var lines = text.split("\n");
    var out = [];
    var MAX_ROWS = 50, MAX_COLS = 12;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (line.indexOf("|") !== -1 && line.trim() !== "" &&
          i + 1 < lines.length && isTableDelimiter(lines[i + 1])) {
        var head = splitTableRow(line);
        if (head.length < 2 || head.length > MAX_COLS) { out.push(line); continue; }
        var rows = [];
        var j = i + 2;
        while (j < lines.length && rows.length < MAX_ROWS &&
               lines[j].indexOf("|") !== -1 && lines[j].trim() !== "") {
          rows.push(splitTableRow(lines[j]));
          j++;
        }
        var html = ['<table class="cp-table">', "<thead>", "<tr>"];
        head.forEach(function (c) { html.push("<th>" + c + "</th>"); });
        html.push("</tr></thead>");
        if (rows.length) {
          html.push("<tbody>");
          rows.forEach(function (r) {
            html.push("<tr>");
            for (var k = 0; k < head.length; k++)
              html.push("<td>" + (r[k] !== undefined ? r[k] : "") + "</td>");
            html.push("</tr>");
          });
          html.push("</tbody>");
        }
        html.push("</table>");
        out.push(html.join(""));
        i = j - 1;
      } else {
        out.push(line);
      }
    }
    return out.join("\n");
  }
  function md(src) {
    var out = esc(src == null ? "" : String(src));
    var blocks = [];
    out = out.replace(/```(\w*)\n([\s\S]*?)```/g, function (_, lang, code) {
      var i = blocks.length;
      blocks.push({ lang: lang || "text", code: code.replace(/\n$/, "") });
      return "\u0000BLOCK" + i + "\u0000";
    });
    out = out
      .replace(/^### (.*)$/gm, "<h4>$1</h4>")
      .replace(/^## (.*)$/gm, "<h3>$1</h3>")
      .replace(/^# (.*)$/gm, "<h3>$1</h3>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|\W)\*([^*\n]+)\*(?=\W|$)/g, "$1<em>$2</em>")
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\[([^\]]+)\]\((https?:[^)]+)\)/g,
               '<a href="$2" target="_blank" rel="noopener">$1</a>');
    out = renderLists(out);
    out = renderTables(out);
    out = out.split(/\n{2,}/).map(function (p) {
      p = p.trim();
      if (!p) return "";
      if (/^<(h3|h4|ul|ol|pre|table)/.test(p)) return p;
      return "<p>" + p.replace(/\n/g, "<br>") + "</p>";
    }).join("");
    // re-insert code blocks with copy buttons
    out = out.replace(/\u0000BLOCK(\d+)\u0000/g, function (_, i) {
      var b = blocks[Number(i)];
      var id = "cb" + Math.random().toString(36).slice(2, 8);
      return '<div class="cp-code"><div class="cp-code-head">' +
        esc(b.lang) +
        '<button class="cp-copy" data-target="' + id + '">Copy</button></div>' +
        '<pre id="' + id + '"><code>' + b.code + "</code></pre></div>";
    });
    return out;
  }
  function bindCopyButtons(root) {
    root.querySelectorAll(".cp-copy").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var pre = document.getElementById(btn.getAttribute("data-target"));
        copyText(pre ? pre.textContent : "", btn);
      });
    });
  }

  // ---------- citations: `[n] path` pills directly under the answer ----------
  function renderPills(container, sources) {
    if (!sources || !sources.length) { container.style.display = "none"; return; }
    container.style.display = "";
    sources.forEach(function (s, i) {
      var detail = [
        s.title,
        (s.section && s.section !== "(top)") ? s.section : null,
        (typeof s.line_start === "number")
          ? ("lines " + s.line_start + "-" + s.line_end) : null,
        s.source_type === "resolved_issue" ? "past fix" : null,
      ].filter(Boolean).join(", ");
      var pill;
      if (s.url_or_path && /^https?:/.test(s.url_or_path)) {
        pill = el("a", "cp-pill");
        pill.href = s.url_or_path;
        pill.target = "_blank";
        pill.rel = "noopener";
      } else {
        pill = el("span", "cp-pill");
      }
      if (detail) pill.title = detail;
      pill.innerHTML = "[" + (i + 1) + "] " +
        '<span class="cp-pill-path">' +
        esc(s.title || s.url_or_path || "") + "</span>";
      container.appendChild(pill);
      container.appendChild(document.createTextNode(" "));
    });
  }

  // ---------- diff rendering: terminal view, gutter per line ----------
  function renderDiff(diffText) {
    var wrap = el("div", "cp-diff");
    diffText.split("\n").forEach(function (line) {
      var cls = "", mark = " ";
      if (/^\+\+\+|^---|^diff /.test(line)) cls = "cp-diff-file";
      else if (line.startsWith("@@")) cls = "cp-diff-hunk";
      else if (line.startsWith("+")) { cls = "cp-diff-add"; mark = "+"; }
      else if (line.startsWith("-")) { cls = "cp-diff-del"; mark = "-"; }
      var row = el("div", "cp-diff-line " + cls);
      var gutter = el("span", "cp-gutter");
      gutter.textContent = mark;
      row.appendChild(gutter);
      row.appendChild(document.createTextNode(line || " "));
      wrap.appendChild(row);
    });
    return wrap;
  }

  // ---------- message plumbing ----------
  function lastUserQuestion() {
    for (var i = S.turns.length - 1; i >= 0; i--)
      if (S.turns[i].role === "user") return S.turns[i].content;
    return null;
  }
  function actionRow(text, question) {
    // Every rendered control is real: copy writes the clipboard;
    // regenerate re-issues the stored question through the normal path.
    var row = el("div", "cp-actionrow");
    if (question) {
      var regen = el("button", "cp-act", "Regenerate");
      regen.type = "button";
      regen.title = "Ask this again";
      regen.addEventListener("click", function () {
        if (S.busy || S.streaming) return;
        S.els.input.value = question;
        autoGrow();
        submit();
      });
      row.appendChild(regen);
    }
    var copy = el("button", "cp-act", "Copy");
    copy.type = "button";
    copy.title = "Copy answer";
    copy.addEventListener("click", function () { copyText(text, copy); });
    row.appendChild(copy);
    return row;
  }
  function addUser(text) {
    S.turns.push({ role: "user", content: text });
    var m = el("div", "cp-msg cp-msg-user");
    m.appendChild(el("div", "cp-bubble", esc(text)));
    S.els.messages.appendChild(m);
    scrollBottom();
  }
  function addAssistantShell() {
    var m = el("div", "cp-msg cp-msg-a cp-streaming");
    m.innerHTML = '<div class="cp-typing"><span></span><span></span><span></span></div>';
    S.els.messages.appendChild(m);
    scrollBottom();
    return m;
  }
  function fillAssistant(m, html, meta, rawText) {
    meta = meta || {};
    m.classList.remove("cp-streaming");
    m.innerHTML = "";
    var body = el("div", "cp-answer", html);
    m.appendChild(body);
    bindCopyButtons(body);

    var pills = el("div", "cp-pills");
    m.appendChild(pills);
    renderPills(pills, meta.sources);
    if (meta.confidence || meta.route || meta.route_how) {
      m.appendChild(confidenceRow(meta.confidence, meta.route, meta.route_how));
    }

    if (meta.versions && meta.versions.status === "live") {
      m.appendChild(el("div", "cp-versionline",
        "live: Frappe " + esc(meta.versions.frappe) + ", ERPNext " +
        esc(meta.versions.erpnext)));
    }
    if (typeof rawText === "string") {
      S.turns.push({ role: "assistant", content: rawText });
      m.appendChild(actionRow(rawText, lastUserQuestion()));
    }
    scrollBottom();
  }
  function confidenceRow(confidence, route, routeHow) {
    var ok = confidence === "high";
    var icon = ok ? "✓" : "⚠";
    var label = ok ? "high confidence" :
      (confidence === "no_match" ? "no confident answer" : "low confidence");
    var cls = "cp-conf " + (ok ? "cp-conf-high" :
      (confidence === "no_match" ? "cp-conf-nomatch" : "cp-conf-low"));
    var row = el("div", "cp-meta-row");
    row.appendChild(el("span", cls,
      '<span class="cp-check">' + icon + "</span>" + esc(label)));
    if (route) {
      row.appendChild(el("span", "cp-route", ", via " + esc(route) +
        (routeHow ? " (" + esc(routeHow) + ")" : "")));
    }
    return row;
  }
  function scrollBottom() {
    S.els.messages.scrollTop = S.els.messages.scrollHeight;
  }

  // ---------- API ----------
  function humanizeError(status, body) {
    var d = body && body.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) {
      // FastAPI validation errors: [{loc:["body","question"], msg:...}]
      return d.map(function (e) {
        var where = (e.loc || []).slice(1).join(".");
        return (where ? where + ": " : "") + (e.msg || JSON.stringify(e));
      }).join("; ");
    }
    if (d && typeof d === "object") return JSON.stringify(d);
    if (body && body.message) return String(body.message);
    return "HTTP " + status;
  }

  // An HTTP error response means the service was REACHED and declined the
  // request — that must never be worded as a connectivity failure. Tag it
  // so appendError can pick the honest banner. Transport failures (fetch
  // itself throwing) stay untagged and keep the "can't reach" wording.
  function serverError(status, body) {
    var err = new Error(humanizeError(status, body));
    err.isServerError = true;
    err.status = status;
    return err;
  }

  // Pure decision helper (kept testable outside the DOM): does this
  // rejection describe a server answer, or a missing server?
  function errorKind(err) {
    return (err && err.isServerError) ? "server" : "network";
  }

  function post(path, body) {
    if (!isPreview) return Promise.reject(serverError(403, { detail: deskUnavailable }));
    return fetch(apiBase() + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(function (r) {
      return r.json().catch(function () { return null; })
        .then(function (j) {
          if (!r.ok)
            throw serverError(r.status, j);
          return j;
        });
    });
  }

  function chatRequest(question) {
    if (isPreview) {
      return post("/orchestrate", {
        question: question, mode: S.mode,
      });
    }
    var headers = { "Content-Type": "application/json" };
    if (typeof frappe !== "undefined" && frappe.csrf_token)
      headers["X-Frappe-CSRF-Token"] = frappe.csrf_token;
    var dispatch = function () {
      // conversation_id is read at dispatch time: a send made while a new
      // chat's start is pending waits for it and uses the NEW thread id,
      // never the previous thread.
      var opts = {
        method: "POST",
        credentials: "same-origin",
        redirect: "error",
        headers: headers,
        body: JSON.stringify({ question: question, conversation_id: S.conversationId }),
      };
      if (S.abortController) opts.signal = S.abortController.signal;
      return fetch("/api/method/erpnext_ai_copilot.api.ask", opts).then(function (r) {
        return r.json().catch(function () { return null; }).then(function (j) {
          if (!r.ok || !j || !j.message || typeof j.message.answer !== "string")
            throw serverError(r.status, { detail: "NexMate assistant is unavailable. Please try again later." });
          return j.message;
        });
      });
    };
    if (S.pendingStart)
      return S.pendingStart.then(dispatch, dispatch).catch(function (err) {
        if (err && err.isServerError) throw err;
        throw new Error("NexMate assistant is unavailable. Please try again later.");
      });
    return dispatch().catch(function (err) {
      if (err && err.isServerError) throw err;
      throw new Error("NexMate assistant is unavailable. Please try again later.");
    });
  }

  // ---------- owned Desk conversations (Frappe methods only) ----------
  function frappeCall(method, body) {
    var headers = { "Content-Type": "application/json" };
    if (typeof frappe !== "undefined" && frappe.csrf_token)
      headers["X-Frappe-CSRF-Token"] = frappe.csrf_token;
    return fetch("/api/method/erpnext_ai_copilot.api." + method, {
      method: "POST",
      credentials: "same-origin",
      redirect: "error",
      headers: headers,
      body: JSON.stringify(body || {}),
    }).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (j) {
        if (!r.ok || !j || !j.message) throw serverError(r.status, j);
        return j.message;
      });
    });
  }
  function startDeskConversation() {
    return frappeCall("start_conversation", {}).then(function (m) {
      if (!m || typeof m.conversation_id !== "string")
        throw new Error("NexMate assistant is unavailable. Please try again later.");
      S.conversationId = m.conversation_id;
      persist();
    });
  }
  function renderRestored(content) {
    var m = el("div", "cp-msg cp-msg-a");
    S.els.messages.appendChild(m);
    fillAssistant(m, md(content), {}, content);
  }
  function showEmptyIfBlank() {
    if (!S.els.messages.children.length) emptyState();
  }
  function restoreDeskConversation() {
    // Owner-bounded transcript restore (the gateway's bounded window —
    // the UI never claims full history); a foreign, deleted, or missing
    // id simply starts a fresh owned thread instead of failing loudly.
    if (!S.conversationId) return startDeskConversation().then(showEmptyIfBlank);
    return frappeCall("get_conversation", { conversation_id: S.conversationId }).then(function (m) {
      var turns = m.turns || [];
      if (turns.length) S.els.messages.innerHTML = "";
      S.turns = [];
      turns.forEach(function (t) {
        if (!t || typeof t.content !== "string") return;
        if (t.role === "user") addUser(t.content);
        else if (t.role === "assistant") renderRestored(t.content);
      });
      scrollBottom();
      restoreScroll(S.conversationId);
      showEmptyIfBlank();
    }).then(null, function () {
      S.conversationId = null;
      return startDeskConversation().then(showEmptyIfBlank);
    });
  }
  function ensureNewConversation() {
    // Clear the id synchronously so no send can target the previous
    // thread; chatRequest awaits this pending start, so the next ask
    // lands on the NEW owned conversation (never the old one).
    S.conversationId = null;
    persist();
    S.pendingStart = startDeskConversation()
      .catch(function () { /* stay local; a next send is stateless */ })
      .then(function () { S.pendingStart = null; });
  }
  function startNewChat() {
    // X-style: a new chat starts a NEW owned conversation and never
    // deletes the previous thread (deletion is the explicit, confirmed
    // history action only).
    S.conversationToken++;
    S.busy = false;
    setStreamingUI(false);
    if (S.els.sendBtn) S.els.sendBtn.disabled = false;
    S.streamShell = null;
    S.streamText = "";
    S.turns = [];
    S.els.messages.innerHTML = "";
    emptyState();
    if (S.historyOpen) closeHistory();
    if (!isPreview) ensureNewConversation();
    else { S.conversationId = null; persist(); }
  }

  // ---------- conversation history (owner-bounded, Frappe only) ----------
  function openHistory() {
    S.historyOpen = true;
    S.els.history.classList.add("cp-show");
    S.els.historySearch.value = "";
    renderHistoryStatus("Loading history…");
    frappeCall("list_conversations", {}).then(function (m) {
      S.history = [];
      var rows = m && Array.isArray(m.conversations) ? m.conversations : [];
      rows.forEach(function (row) {
        if (row && typeof row.id === "string")
          S.history.push({
            id: row.id,
            created: String(row.created || ""),
            snippet: typeof row.snippet === "string" ? row.snippet : "",
          });
      });
      renderHistoryList();
    }).catch(function () {
      renderHistoryStatus("History is unavailable right now.",
        "cp-history-status cp-history-error");
    });
  }
  function closeHistory() {
    S.historyOpen = false;
    if (S.els.history) S.els.history.classList.remove("cp-show");
  }
  function renderHistoryStatus(text, cls) {
    var list = S.els.historyList;
    list.innerHTML = "";
    list.appendChild(el("div", cls || "cp-history-status", esc(text)));
  }
  function formatHistoryDate(iso) {
    // Raw server ISO ("2026-11-28T17:51:49.327090") is never shown: same-day
    // entries render as a clock time, older ones as a short date + time.
    if (!iso) return "";
    var d = new Date(iso);
    if (isNaN(d.getTime())) return String(iso);
    var sameDay = d.toDateString() === new Date().toDateString();
    var time;
    try {
      time = d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
      if (sameDay) return time;
      return d.toLocaleDateString(undefined,
        { day: "numeric", month: "short", year: "numeric" }) + " " + time;
    } catch (e) {
      return d.toDateString();
    }
  }
  function renderHistoryList() {
    // Search filters the already-fetched bounded list client-side; no
    // server-side search is implied.
    var list = S.els.historyList;
    var query = S.els.historySearch.value.trim().toLowerCase();
    list.innerHTML = "";
    if (!S.history.length) { renderHistoryStatus("No conversations yet."); return; }
    var shown = 0;
    S.history.forEach(function (entry) {
      if (query &&
          (entry.snippet + " " + entry.created).toLowerCase().indexOf(query) === -1)
        return;
      shown++;
      var item = el("div", "cp-history-item");
      // Keyboard-selectable: focusable, Enter/Space opens the thread.
      item.setAttribute("tabindex", "0");
      item.setAttribute("role", "button");
      item.setAttribute("aria-label",
        "Open conversation: " + (entry.snippet || entry.created || entry.id));
      item.addEventListener("keydown", function (ev) {
        if (ev && (ev.key === "Enter" || ev.key === " ")) {
          if (ev.preventDefault) ev.preventDefault();
          selectConversation(entry.id);
        }
      });
      item.appendChild(el("div", "cp-history-meta",
        esc(formatHistoryDate(entry.created) || "—")));
      item.appendChild(el("div", "cp-history-snippet",
        esc(entry.snippet || "(empty conversation)")));
      var del = el("button", "cp-history-delete", "Delete");
      del.type = "button";
      del.title = "Delete conversation";
      del.addEventListener("click", function (ev) {
        if (ev && ev.stopPropagation) ev.stopPropagation();
        deleteConversation(entry.id);
      });
      item.appendChild(del);
      item.addEventListener("click", function () { selectConversation(entry.id); });
      list.appendChild(item);
    });
    if (!shown) renderHistoryStatus("No conversations match.");
  }
  function selectConversation(id) {
    if (S.busy || S.streaming) return;
    closeHistory();
    S.conversationId = id;
    persist();
    S.turns = [];
    S.els.messages.innerHTML = "";
    frappeCall("get_conversation", { conversation_id: id }).then(function (m) {
      if (S.conversationId !== id) return;
      var turns = m && Array.isArray(m.turns) ? m.turns : [];
      turns.forEach(function (t) {
        if (!t || typeof t.content !== "string") return;
        if (t.role === "user") addUser(t.content);
        else if (t.role === "assistant") renderRestored(t.content);
      });
      scrollBottom();
      restoreScroll(id);
      showEmptyIfBlank();
    }).catch(function () {
      appendError("Could not load that conversation.", { kind: "server", status: 0 });
    });
  }
  function deleteConversation(id) {
    // The only path to reset_conversation: explicit, confirmed.
    if (typeof window.confirm === "function" &&
        !window.confirm("Delete this conversation? This cannot be undone."))
      return;
    frappeCall("reset_conversation", { conversation_id: id }).then(function () {
      S.history = S.history.filter(function (e) { return e.id !== id; });
      renderHistoryList();
      if (S.conversationId === id) {
        S.turns = [];
        S.els.messages.innerHTML = "";
        showEmptyIfBlank();
        // Keep the next send owned: ensure a fresh conversation instead of
        // letting the drawer fall back to a stateless turn.
        ensureNewConversation();
      }
    }).catch(function () {
      renderHistoryStatus("Could not delete that conversation.",
        "cp-history-status cp-history-error");
    });
  }

  // ---------- provider settings (BYOK; Frappe-owned, write-only keys) ----------
  function providerSpec(provider) {
    return (S.modelInfo && S.modelInfo.providers && S.modelInfo.providers[provider]) || {};
  }
  function providerName(provider) {
    var spec = providerSpec(provider);
    return spec.label || provider || "Provider";
  }
  function activeLabel() {
    if (!S.active) return "Server default";
    for (var i = 0; i < S.connections.length; i++) {
      var c = S.connections[i];
      if (c.id !== S.active.connection) continue;
      for (var j = 0; j < (c.models || []).length; j++) {
        var m = c.models[j];
        if (m.model_id === S.active.model)
          return (m.label || m.model_id) + " · " + c.label;
      }
      return S.active.model + " · " + c.label;
    }
    return S.active.model || "Server default";
  }
  function updateActiveModelLabel() {
    if (!S.els.modelSelect) return;
    S.els.modelSelect.value = S.active
      ? S.active.connection + "::" + S.active.model : "";
    S.els.modelSelect.title = "Active model: " + activeLabel();
  }
  function refreshModelSelector() {
    if (!S.els.modelSelect) return;
    var sel = S.els.modelSelect;
    sel.innerHTML = "";
    var def = el("option");
    def.value = "";
    def.textContent = "Server default";
    sel.appendChild(def);
    var allow = S.modelInfo && S.modelInfo.allow_user_configs === true;
    (allow ? S.connections : []).forEach(function (c) {
      var enabled = (c.models || []).filter(function (m) { return m.enabled; });
      if (!enabled.length) return;
      var group = el("optgroup");
      group.label = providerName(c.provider) + " — " + (c.label || c.id);
      enabled.forEach(function (m) {
        var o = el("option");
        o.value = c.id + "::" + m.model_id;
        o.textContent = m.label ? m.label + " · " + m.model_id : m.model_id;
        if (S.active && S.active.connection === c.id &&
            S.active.model === m.model_id) o.selected = true;
        group.appendChild(o);
      });
      sel.appendChild(group);
    });
    var configure = el("option");
    configure.value = "__configure__";
    configure.textContent = "Configure providers…";
    sel.appendChild(configure);
    updateActiveModelLabel();
  }
  function openModelSettings() {
    if (!S.els.settings) return;
    closeHistory();
    S.settingsOpen = true;
    S.editingConnection = null;
    S.newProvider = null;
    S.settingsMessage = null;
    S.els.settings.classList.add("cp-show");
    loadModelSettings();
  }
  function closeModelSettings() {
    S.settingsOpen = false;
    if (S.els.settings) S.els.settings.classList.remove("cp-show");
  }
  function setSettingsStatus(text, cls) {
    if (!S.els.settingsBody) return;
    S.els.settingsBody.innerHTML = "";
    S.els.settingsBody.appendChild(el("div", cls || "cp-settings-status", esc(text)));
  }
  function loadModelSettings(message) {
    var body = S.els.settingsBody;
    if (!body) return;
    body.innerHTML = '<div class="cp-settings-status">Loading model settings…</div>';
    Promise.resolve().then(function () {
      return frappeCall("get_model_configuration", {});
    }).then(function (m) {
      S.modelInfo = (m && typeof m === "object") ? m : null;
      S.connections = (m && Array.isArray(m.connections)) ? m.connections : [];
      var allow = m && m.allow_user_configs === true;
      S.active = (allow && m.active && m.active.connection &&
        m.active.model) ? { connection: m.active.connection, model: m.active.model } : null;
      S.modelLoaded = true;
      refreshModelSelector();
      renderModelSettings();
      if (message) settingsNote(message);
    }).catch(function () {
      setSettingsStatus("Model settings are unavailable right now.", "cp-settings-status cp-settings-error");
    });
  }
  function settingsNote(text, cls) {
    S.settingsMessage = text;
    var node = document.getElementById("cp-settings-message");
    if (!node) return;
    node.textContent = text;
    node.className = cls || "cp-settings-status";
    node.style.display = "";
  }
  function statusFor(code) {
    if (code === "connected") return { text: "Connected", cls: "cp-badge cp-badge-ok" };
    if (code === "invalid_key") return { text: "Invalid key", cls: "cp-badge cp-badge-danger" };
    if (code === "unreachable") return { text: "Unreachable", cls: "cp-badge cp-badge-danger" };
    if (code === "rate_limited") return { text: "Rate limited", cls: "cp-badge cp-badge-warn" };
    if (code === "model_not_found") return { text: "Model not found", cls: "cp-badge cp-badge-warn" };
    if (code === "bad_base_url") return { text: "Endpoint not configured", cls: "cp-badge cp-badge-warn" };
    if (code) return { text: "Provider error", cls: "cp-badge cp-badge-warn" };
    return { text: "Not tested", cls: "cp-badge" };
  }
  function errorText(code) {
    if (code === "invalid_key") return "The provider rejected the saved key.";
    if (code === "model_not_found") return "The provider does not recognise this model.";
    if (code === "rate_limited") return "The provider is rate limiting requests. Try again shortly.";
    if (code === "unreachable") return "The provider could not be reached.";
    if (code === "bad_base_url") return "The provider endpoint is missing or incorrect.";
    if (code === "provider_error") return "The provider returned an error.";
    return "The connection dropped mid-answer.";
  }
  function badge(text, cls) {
    return el("span", cls || "cp-badge", esc(text));
  }
  function renderModelSettings() {
    var body = S.els.settingsBody;
    if (!body) return;
    body.innerHTML = "";
    var info = S.modelInfo || {};
    var allow = info.allow_user_configs === true;
    var intro = el("div", "cp-settings-note");
    intro.appendChild(el("p", null, "Connections store one encrypted key per provider and any number of models. The key is never shown again."));
    body.appendChild(intro);
    var message = el("div", "cp-settings-status");
    message.setAttribute("id", "cp-settings-message");
    message.textContent = S.settingsMessage || "";
    if (!S.settingsMessage) message.style.display = "none";
    body.appendChild(message);
    var endpoints = el("div", "cp-settings-endpoints");
    [["ollama", "Ollama"], ["lm_studio", "LM Studio"],
     ["litellm_proxy", "LiteLLM proxy"], ["custom_openai", "Custom OpenAI-compatible"]].forEach(function (pair) {
      var p = providerSpec(pair[0]);
      if (!p || (!p.base_required && pair[0] !== "ollama")) return;
      var row = el("div", "cp-settings-endpoint");
      row.appendChild(el("span", "cp-settings-endpoint-name", pair[1]));
      row.appendChild(el("span", "cp-settings-endpoint-url",
        esc(pair[0] === "ollama" ? (p.endpoint || "Inference default")
          : (p.base_configured ? (p.endpoint || "Configured") : "Not configured"))));
      endpoints.appendChild(row);
    });
    body.appendChild(endpoints);
    if (!allow) {
      body.appendChild(el("div", "cp-settings-status cp-settings-warn",
        "Model configuration is disabled by the administrator. Chat uses the server default."));
      return;
    }
    var server = el("div", "cp-settings-item" + (!S.active ? " cp-settings-active" : ""));
    server.appendChild(el("div", "cp-settings-item-title", "Server default"));
    server.appendChild(el("div", "cp-settings-item-meta", "Administrator-configured model"));
    var useServer = el("button", "cp-settings-action", !S.active ? "Active" : "Use");
    useServer.type = "button";
    useServer.disabled = !S.active;
    useServer.addEventListener("click", function () { setActive(null, null); });
    server.appendChild(useServer);
    body.appendChild(server);

    var list = el("div", "cp-settings-list");
    S.connections.forEach(function (c) {
      list.appendChild(renderConnection(c));
    });
    if (!S.connections.length) {
      list.appendChild(el("div", "cp-settings-status", "No provider connections yet."));
    }
    body.appendChild(list);
    renderProviderPicker();
    renderConnectionForm();
  }
  function renderConnection(c) {
    var spec = providerSpec(c.provider);
    var item = el("div", "cp-settings-item" +
      (S.active && S.active.connection === c.id ? " cp-settings-active" : ""));
    item.appendChild(el("div", "cp-settings-item-title", esc(c.label || c.id)));
    var meta = el("div", "cp-settings-item-meta");
    meta.appendChild(badge(providerName(c.provider)));
    meta.appendChild(badge(c.has_key ? "Key saved" : (spec.key_required ? "No key" : "No key needed")));
    if (c.cloud_consent) meta.appendChild(badge("Cloud consent"));
    var status = statusFor(c.last_test_status);
    meta.appendChild(badge(status.text, status.cls));
    item.appendChild(meta);
    item.appendChild(el("div", "cp-settings-item-meta",
      esc(c.active_model ? "Active model: " + c.active_model : "No active model")));
    var actions = el("div", "cp-settings-item-actions");
    var sync = el("button", "cp-settings-action", "Test & Sync Models");
    sync.type = "button";
    sync.addEventListener("click", function () { testAndSync(c.id, sync); });
    var edit = el("button", "cp-settings-action", "Edit");
    edit.type = "button";
    edit.addEventListener("click", function () {
      S.editingConnection = c; S.newProvider = null; renderModelSettings();
    });
    var del = el("button", "cp-settings-action cp-settings-danger", "Delete");
    del.type = "button";
    del.addEventListener("click", function () { deleteConnection(c.id); });
    actions.appendChild(sync);
    actions.appendChild(edit);
    actions.appendChild(del);
    item.appendChild(actions);

    var models = c.models || [];
    if (models.length) {
      var filter = el("input", "cp-settings-input");
      filter.type = "text";
      filter.placeholder = "Search models";
      filter.setAttribute("aria-label", "Search models for " + (c.label || c.id));
      var modelList = el("div", "cp-model-list");
      function drawModels() {
        modelList.innerHTML = "";
        var needle = filter.value.trim().toLowerCase();
        models.filter(function (m) {
          return !needle || (m.model_id + " " + (m.label || "")).toLowerCase().indexOf(needle) !== -1;
        }).forEach(function (m) {
          var row = el("div", "cp-model-row");
          var on = el("input");
          on.type = "checkbox"; on.checked = !!m.enabled;
          on.title = "Enable this model";
          on.addEventListener("change", function () {
            saveModel(c.id, m.model_id, m.label, on.checked, function () { loadModelSettings(); });
          });
          row.appendChild(on);
          var name = el("span", "cp-model-name");
          name.appendChild(el("strong", null, esc(m.label || m.model_id)));
          if (m.label) name.appendChild(el("span", "cp-model-id", " " + esc(m.model_id)));
          if (m.source === "manual") name.appendChild(badge("manual"));
          row.appendChild(name);
          var isActive = S.active && S.active.connection === c.id &&
            S.active.model === m.model_id;
          var use = el("button", "cp-settings-action", isActive ? "Active" : "Use");
          use.type = "button";
          use.disabled = isActive || !m.enabled;
          use.addEventListener("click", function () { setActive(c.id, m.model_id); });
          row.appendChild(use);
          var remove = el("button", "cp-settings-action cp-settings-danger", "Remove");
          remove.type = "button";
          remove.addEventListener("click", function () { deleteModel(c.id, m.model_id); });
          row.appendChild(remove);
          modelList.appendChild(row);
        });
      }
      filter.addEventListener("input", drawModels);
      item.appendChild(filter);
      item.appendChild(modelList);
      drawModels();
    }

    var addRow = el("div", "cp-model-add");
    var addInput = el("input", "cp-settings-input");
    addInput.type = "text"; addInput.maxLength = 140;
    addInput.placeholder = "Add a model ID manually";
    var add = el("button", "cp-settings-action", "Add model");
    add.type = "button";
    add.addEventListener("click", function () {
      var id = addInput.value.trim();
      if (!id) return;
      saveModel(c.id, id, "", true, function () { loadModelSettings(); });
    });
    addRow.appendChild(addInput);
    addRow.appendChild(add);
    item.appendChild(addRow);
    return item;
  }
  function renderProviderPicker() {
    var body = S.els.settingsBody;
    if (!body || S.editingConnection) return;
    var wrap = el("div", "cp-provider-picker");
    wrap.appendChild(el("div", "cp-settings-form-title", "Add a provider connection"));
    var grid = el("div", "cp-provider-grid");
    var providers = (S.modelInfo && S.modelInfo.providers) || {};
    Object.keys(providers).forEach(function (key) {
      var p = providers[key];
      var btn = el("button", "cp-provider-card" +
        (S.newProvider === key ? " cp-provider-selected" : ""));
      btn.type = "button";
      btn.appendChild(el("span", "cp-provider-name", esc(p.label)));
      var note = p.base_required
        ? (p.base_configured ? "Administrator endpoint configured" : "Endpoint not configured")
        : (p.local ? "Local" : p.endpoint || "Cloud");
      btn.appendChild(el("span", "cp-provider-note", esc(note)));
      btn.disabled = !!(p.base_required && !p.base_configured);
      btn.addEventListener("click", function () {
        S.newProvider = key;
        S.editingConnection = null;
        renderModelSettings();
      });
      grid.appendChild(btn);
    });
    wrap.appendChild(grid);
    body.appendChild(wrap);
  }
  function formField(labelText, input) {
    var wrap = el("label", "cp-settings-field");
    wrap.appendChild(el("span", "cp-settings-label", esc(labelText)));
    wrap.appendChild(input);
    return wrap;
  }
  function renderConnectionForm() {
    var body = S.els.settingsBody;
    if (!body) return;
    var editing = S.editingConnection;
    var provider = editing ? editing.provider : S.newProvider;
    if (!provider) return;
    var spec = providerSpec(provider);
    var form = el("div", "cp-settings-form");
    form.appendChild(el("div", "cp-settings-form-title",
      editing ? "Edit connection" : "Add " + (spec.label || provider)));

    var label = el("input", "cp-settings-input");
    label.type = "text"; label.maxLength = 120;
    label.placeholder = "e.g. Office Ollama, My OpenAI key";
    label.value = editing ? (editing.label || "") : (spec.label || "");
    form.appendChild(formField("Label", label));

    var key = el("input", "cp-settings-input");
    key.type = "password"; key.autocomplete = "new-password"; key.maxLength = 500;
    key.placeholder = editing && editing.has_key
      ? "Key saved — leave blank to keep" : "Paste the provider key";
    var keyField = formField("API key (write-only)", key);
    if (!spec.key_required) keyField.style.display = "none";
    form.appendChild(keyField);
    var clearRow = null;
    if (editing && editing.has_key && spec.key_required) {
      clearRow = el("label", "cp-settings-consent");
      var clear = el("input");
      clear.type = "checkbox";
      clearRow.appendChild(clear);
      clearRow.appendChild(el("span", null, "Remove the saved key and stop using this connection."));
      form.appendChild(clearRow);
    }

    var consentRow = null;
    if (spec.consent_required) {
      consentRow = el("label", "cp-settings-consent");
      var consent = el("input");
      consent.type = "checkbox";
      consent.checked = editing ? !!editing.cloud_consent : false;
      consentRow.appendChild(consent);
      consentRow.appendChild(el("span", null,
        "I understand my questions, conversation history and retrieved company content will be sent to this provider using my key. This may leave my network. Deleting or clearing the key revokes it for later requests."));
      form.appendChild(consentRow);
    }

    var endpointNote = el("div", "cp-settings-form-note");
    endpointNote.textContent = spec.base_required
      ? "Uses the administrator-configured endpoint: " +
        (spec.base_configured ? (spec.endpoint || "configured") : "not configured.")
      : (spec.local ? "Uses the local provider endpoint configured by the administrator." :
         "Uses " + (spec.endpoint || "the provider's fixed endpoint") + ".");
    form.appendChild(endpointNote);

    var actions = el("div", "cp-settings-form-actions");
    var save = el("button", "cp-settings-save", "Save connection");
    save.type = "button";
    save.addEventListener("click", function () {
      var hasKey = editing && editing.has_key;
      var clearing = !!(clearRow && clearRow.querySelector("input").checked);
      if (spec.key_required && !key.value && !hasKey) {
        settingsNote("An API key is required for this provider.", "cp-settings-status cp-settings-error");
        return;
      }
      if (spec.consent_required && (!consentRow || !consentRow.querySelector("input").checked)) {
        settingsNote("Cloud consent is required for this provider.", "cp-settings-status cp-settings-error");
        return;
      }
      save.disabled = true;
      save.textContent = "Saving…";
      frappeCall("save_provider_connection", {
        config_id: editing ? editing.id : null,
        label: label.value,
        provider: provider,
        api_key: key.value || null,
        cloud_consent: !!(consentRow && consentRow.querySelector("input").checked),
        clear_key: clearing,
      }).then(function () {
        S.editingConnection = null;
        S.newProvider = null;
        loadModelSettings("Provider connection saved.");
      }).catch(function (err) {
        save.disabled = false;
        save.textContent = "Save connection";
        settingsNote(String((err && err.message) || "Could not save the connection."), "cp-settings-status cp-settings-error");
      });
    });
    actions.appendChild(save);
    var cancel = el("button", "cp-settings-action", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", function () {
      S.editingConnection = null;
      S.newProvider = null;
      renderModelSettings();
    });
    actions.appendChild(cancel);
    form.appendChild(actions);
    body.appendChild(form);
  }
  function testAndSync(id, btn) {
    var old = btn.textContent;
    btn.disabled = true;
    btn.textContent = "Testing…";
    frappeCall("sync_provider_models", { config_id: id }).then(function (m) {
      btn.disabled = false;
      btn.textContent = old;
      var status = statusFor(m && m.code);
      var text = status.text;
      if (m && m.ok && Array.isArray(m.models))
        text += " — " + m.models.length + " model" + (m.models.length === 1 ? "" : "s") + " synced.";
      loadModelSettings(text);
    }).catch(function (err) {
      btn.disabled = false;
      btn.textContent = old;
      settingsNote(String((err && err.message) || "Could not test the connection."), "cp-settings-status cp-settings-error");
    });
  }
  function setActive(connection, model) {
    frappeCall("set_active_model", { config_id: connection, model_id: model }).then(function () {
      S.active = connection && model ? { connection: connection, model: model } : null;
      updateActiveModelLabel();
      loadModelSettings(connection ? "Active model set to " + activeLabel() + "." : "Using the server default model.");
    }).catch(function (err) {
      settingsNote(String((err && err.message) || "Could not switch the active model."), "cp-settings-status cp-settings-error");
    });
  }
  function saveModel(connection, modelId, label, enabled, done) {
    frappeCall("save_provider_model", {
      config_id: connection, model_id: modelId, label: label || null,
      enabled: enabled ? 1 : 0,
    }).then(done).catch(function (err) {
      settingsNote(String((err && err.message) || "Could not update the model."), "cp-settings-status cp-settings-error");
    });
  }
  function deleteModel(connection, modelId) {
    if (typeof window.confirm === "function" &&
        !window.confirm("Remove this model from the connection?")) return;
    frappeCall("delete_provider_model", { config_id: connection, model_id: modelId }).then(function () {
      loadModelSettings("Model removed.");
    }).catch(function (err) {
      settingsNote(String((err && err.message) || "Could not remove the model."), "cp-settings-status cp-settings-error");
    });
  }
  function deleteConnection(id) {
    if (typeof window.confirm === "function" &&
        !window.confirm("Delete this connection? The saved key and model list will be removed.")) return;
    frappeCall("delete_provider_connection", { config_id: id }).then(function () {
      if (S.active && S.active.connection === id) S.active = null;
      S.editingConnection = null;
      loadModelSettings("Provider connection deleted.");
    }).catch(function (err) {
      settingsNote(String((err && err.message) || "Could not delete the connection."), "cp-settings-status cp-settings-error");
    });
  }

  // ---------- streamed deltas (display-only; Frappe realtime) ----------
  var streamUnsubscribe = null;
  function subscribeStream() {
    if (isPreview || streamUnsubscribe) return;
    try {
      if (typeof frappe === "undefined" || !frappe.realtime ||
          typeof frappe.realtime.on !== "function") return;
      var handler = function (data) { onStreamEvent(data); };
      frappe.realtime.on(STREAM_EVENT, handler);
      streamUnsubscribe = function () {
        try {
          if (frappe.realtime.off) frappe.realtime.off(STREAM_EVENT, handler);
        } catch (e) { /* already gone */ }
      };
    } catch (e) { streamUnsubscribe = null; }
  }
  function onStreamEvent(data) {
    if (!data || typeof data !== "object") return;
    // Events for other conversations never render.
    if (data.conversation_id !== S.conversationId) return;
    if (!S.streamShell || S.conversationToken !== S.activeStreamToken) return;
    if (data.kind === "delta" && typeof data.text === "string") {
      S.streamText += data.text;
      renderStream();
    } else if (data.kind === "replace" && typeof data.text === "string") {
      // A corrective rewrite replaces the streamed text once, as a whole.
      S.streamText = data.text;
      renderStream();
    } else if (data.kind === "provider_error") {
      S.streamInterrupted = true;
      S.streamErrorCode = typeof data.code === "string" ? data.code : null;
      showInterrupted(S.streamShell, S.streamErrorCode);
    } else if (data.kind === "interrupted" || data.kind === "error") {
      S.streamInterrupted = true;
      S.streamErrorCode = null;
      showInterrupted(S.streamShell, null);
    } else if (data.kind === "reconcile") {
      // Older gateways could ask the client to discard the partial. Keep it:
      // the buffered final is persisted but must not overwrite what the user
      // already saw mid-answer.
    } else if (data.kind === "done") {
      // Terminal marker; the validated response reconciles on arrival.
      S.streamDone = true;
    }
  }
  function renderStream() {
    var shell = S.streamShell;
    if (!shell) return;
    if (S.streamText) {
      shell.innerHTML = "";
      var body = el("div", "cp-answer", md(S.streamText));
      shell.appendChild(body);
      bindCopyButtons(body);
    }
    scrollBottom();
  }
  function showInterrupted(shell, code) {
    if (!shell) return;
    shell.classList.remove("cp-streaming");
    var existing = shell.querySelector(".cp-interrupted");
    if (existing) {
      var label = existing.querySelector(".cp-interrupted-note");
      if (label) label.textContent = errorText(code);
      return;
    }
    if (!S.streamText) shell.innerHTML = "";
    var note = el("div", "cp-interrupted");
    note.appendChild(el("div", "cp-interrupted-note", esc(errorText(code))));
    var retry = el("button", "cp-settings-action", "Retry");
    retry.type = "button";
    retry.addEventListener("click", function () { retryAnswer(shell); });
    note.appendChild(retry);
    shell.appendChild(note);
    scrollBottom();
  }
  function codeFromError(err) {
    var text = String((err && err.message) || "");
    var codes = ["invalid_key", "model_not_found", "rate_limited",
                 "unreachable", "bad_base_url", "provider_error"];
    for (var i = 0; i < codes.length; i++)
      if (text.indexOf(codes[i]) !== -1) return codes[i];
    return null;
  }
  function retryAnswer(shell) {
    if (S.busy || !S.streamQuestion) return;
    S.busy = true;
    S.els.sendBtn.disabled = true;
    S.streamText = "";
    S.streamInterrupted = false;
    S.streamErrorCode = null;
    shell.classList.add("cp-streaming");
    shell.innerHTML =
      '<div class="cp-typing"><span></span><span></span><span></span></div>';
    askOrchestrate(S.streamQuestion, shell).catch(function (err) {
      if (!S.streamInterrupted) {
        S.streamInterrupted = true;
        showInterrupted(shell, codeFromError(err));
      }
    }).finally(function () {
      S.busy = false;
      S.els.sendBtn.disabled = false;
      S.els.input.focus();
    });
  }

  // ---------- composer: send ↔ stop ----------
  var SEND_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11.5 21 3l-7.5 18-2.3-7.2z" fill="currentColor"/></svg>';
  var STOP_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor"/></svg>';
  function setStreamingUI(on) {
    S.streaming = on;
    if (!S.els.sendBtn) return;
    S.els.sendBtn.classList.toggle("cp-stop", on);
    S.els.sendBtn.title = on ? "Stop generating" : "Send";
    S.els.sendBtn.innerHTML = on ? STOP_SVG : SEND_SVG;
    if (on) S.els.sendBtn.disabled = false;
  }
  function stopStreaming() {
    if (!S.streaming) return;
    if (S.abortController) {
      try { S.abortController.abort(); } catch (e) { /* already gone */ }
    }
    // Honest stop semantics: the in-flight view is discarded now; the
    // server-side turn may still complete and persist, so a reload shows
    // whatever was actually persisted.
    S.conversationToken++;
    setStreamingUI(false);
    if (S.streamShell) {
      S.streamShell.classList.remove("cp-streaming");
      S.streamShell.innerHTML = "";
      S.streamShell.appendChild(el("div", "cp-systemnote", "Generation stopped."));
    }
    S.streamShell = null;
    S.streamText = "";
    S.streamInterrupted = false;
    S.streamErrorCode = null;
    S.abortController = null;
    S.busy = false;
    if (S.els.sendBtn) S.els.sendBtn.disabled = false;
    S.els.input.focus();
  }

  // ---------- capability control (header: truthful status + explainer) ----------
  var CAP_TEXT = {
    developer: "Developer: everything Employee has, plus DocType schema " +
      "inspection (subject to this site's metadata access policy). Code " +
      "and file tools and business writes stay unavailable in Desk chat.",
    employee: "Employee: documentation answers with citations, and " +
      "authorized ERPNext record lookups — your own Frappe permissions " +
      "decide what you can read. Developer additionally adds DocType " +
      "schema inspection.",
  };
  function updateCapabilityControl() {
    var label = S.mode === "developer" ? "Developer" : "Employee";
    if (S.els.capBtn) {
      S.els.capBtn.setAttribute("aria-label", "NexMate capability: " + label);
      S.els.capBtn.title = "NexMate capability: " + label;
    }
    if (S.els.capLabel) S.els.capLabel.textContent = label;
    if (S.els.capCurrent) S.els.capCurrent.textContent = label;
    if (S.els.capDesc) S.els.capDesc.textContent = CAP_TEXT[S.mode] || "";
  }
  function setCapMenu(open) {
    S.capOpen = open;
    if (S.els.capMenu) S.els.capMenu.classList.toggle("cp-show", open);
    if (S.els.capBtn) {
      S.els.capBtn.setAttribute("aria-expanded", open ? "true" : "false");
    }
  }
  function setMoreMenu(open) {
    S.moreOpen = open;
    if (S.els.moreMenu) S.els.moreMenu.classList.toggle("cp-show", open);
    if (S.els.moreBtn) {
      S.els.moreBtn.setAttribute("aria-expanded", open ? "true" : "false");
    }
  }
  function toggleMoreMenu() {
    setMoreMenu(!S.moreOpen);
    if (S.moreOpen) setCapMenu(false);
  }

  function askOrchestrate(question, existingShell) {
    var conversationToken = S.conversationToken;
    var m = existingShell || addAssistantShell();
    S.activeStreamToken = conversationToken;
    S.streamShell = m;
    S.streamText = "";
    S.streamInterrupted = false;
    S.streamErrorCode = null;
    S.streamQuestion = question;
    S.abortController = (typeof AbortController === "function")
      ? new AbortController() : null;
    setStreamingUI(true);
    return chatRequest(question).then(function (r) {
      if (conversationToken !== S.conversationToken) return;
      S.streamShell = null;
      if (r.conversation_id) S.conversationId = r.conversation_id;
      if (!isPreview && (r.mode === "employee" || r.mode === "developer")) {
        S.mode = r.mode;
        updateCapabilityControl();
      }
      if (S.streamInterrupted) {
        // The provider dropped mid-answer. Keep the partial text and offer
        // Retry; the buffered final is persisted server-side, not painted
        // over what the user already saw.
        showInterrupted(m, S.streamErrorCode);
        return;
      }
      persist();
      fillAssistant(m, md(r.answer), {
        confidence: r.confidence,
        route: r.route,
        route_how: r.route_how,
        sources: r.sources,
        versions: r.version_info,
      }, r.answer);
    }).catch(function (err) {
      if (conversationToken !== S.conversationToken) return;
      if (S.streamText || S.streamInterrupted) {
        S.streamInterrupted = true;
        showInterrupted(m, codeFromError(err) || S.streamErrorCode);
        return;
      }
      throw err;
    }).finally(function () {
      if (conversationToken !== S.conversationToken) return;
      setStreamingUI(false);
      S.streamShell = null;
      S.abortController = null;
    });
  }

  // ---------- slash commands ----------
  function handleCommand(text) {
    var m = addAssistantShell();
    if (!isPreview) return fillAssistant(m, deskUnavailable);
    var sp = text.indexOf(" ");
    var cmd = (sp === -1 ? text : text.slice(0, sp)).toLowerCase();
    var rest = sp === -1 ? "" : text.slice(sp + 1).trim();

    function done(html, sources) {
      fillAssistant(m, html, { confidence: "high", route: cmd.slice(1),
                               sources: sources || [] });
    }

    if (cmd === "/read") {
      if (!rest) return fillAssistant(m, "Usage: <code>/read &lt;path&gt;</code>");
      return post("/tools/read_file", { path: rest }).then(function (r) {
        done("<p><code>" + esc(r.path) + "</code> — " + r.line_count +
             " lines</p>" + md("```\n" + r.content + "\n```"),
             [{ title: r.path }]);
      });
    }
    if (cmd === "/search") {
      if (!rest) return fillAssistant(m, "Usage: <code>/search &lt;pattern&gt;</code>");
      return post("/tools/search", { query: rest }).then(function (r) {
        var lines = r.matches.map(function (mt) {
          return "- `" + mt.path + ":" + mt.line_number + "` " +
            esc(mt.line);
        }).join("\n");
        done("<p>" + r.total_matches + " matches across " +
             r.files_searched + " files" +
             (r.truncated ? " <strong>(truncated)</strong>" : "") +
             "</p>" + md(lines || "_no matches_"));
      });
    }
    if (cmd === "/explain") {
      return post("/tools/explain", { description: rest }).then(function (r) {
        if (!r.located) return fillAssistant(m, "<p>" + esc(r.explanation) + "</p>");
        done(md(r.explanation), r.sources.map(function (s) {
          return { title: s.path, section: "lines " + s.line_start + "-" + s.line_end };
        }));
      });
    }
    if (cmd === "/edit") {
      var parts = rest.split("::").map(function (p) { return p.trim(); });
      if (parts.length < 4)
        return fillAssistant(m, "Usage: <code>/edit path :: find :: replace :: reason</code>");
      var p0 = parts[0], f = parts[1], rep = parts[2],
          why = parts.slice(3).join(" :: ");
      return post("/tools/propose_edit", {
        path: p0, find: f, replace: rep, message: why.slice(0, 200),
      }).then(function (r) {
        renderEditCard(m, r);
      });
    }
    if (cmd === "/newdoc" || cmd === "/editdoc") {
      // /newdoc Doctype {"json": ...} :: reason
      // /editdoc Doctype name {"json": ...} :: reason
      var m2 = rest.match(/^(\S+)\s+(?:([\s\S]*?)\s+)?(\{[\s\S]*\})\s*::\s*(.+)$/);
      if (!m2)
        return fillAssistant(m, "Usage: <code>" + cmd +
          " Doctype [name] {\"json\": \"payload\"} :: reason</code>");
      var dt = m2[1], nm = (cmd === "/editdoc" ? (m2[2] || "") : ""),
          js = m2[3], rs = m2[4];
      var payload;
      try { payload = JSON.parse(js); }
      catch (e) { return fillAssistant(m, "Payload is not valid JSON."); }
      return post("/tools/erpnext_write/propose", {
        action: cmd === "/newdoc" ? "create" : "update",
        doctype: dt, name: nm || undefined,
        payload: payload, reason: rs,
      }).then(function (r) { renderWriteCard(m, r); });
    }
    fillAssistant(m, "Unknown command. Available: <code>/read /search /explain /edit /newdoc /editdoc</code>");
  }

  // ---------- approval cards ----------
  function approveBar(card, applySpec, onApplied) {
    if (!isPreview) {
      card.appendChild(el("div", "cp-error-inline", deskUnavailable));
      return;
    }
    var bar = el("div", "cp-approvebar");
    var ok = el("button", "cp-btn cp-btn-primary", "Approve");
    var no = el("button", "cp-btn", "Reject");
    ok.addEventListener("click", function () {
      ok.disabled = true; no.disabled = true;
      ok.textContent = "Applying…";
      post(applySpec.path, applySpec.body).then(function (r) {
        card.classList.add("cp-applied");
        card.classList.add("cp-sweep");
        bar.innerHTML = "";
        bar.appendChild(el("span", "cp-committed",
          "✓ committed as <code>" + esc(r.commit_hash || r.name || "?") +
          "</code>"));
        if (onApplied) onApplied(r);
      }).catch(function (err) {
        ok.disabled = false; no.disabled = false; ok.textContent = "Approve";
        bar.appendChild(el("div", "cp-error-inline", esc(String(err.message || err))));
      });
    });
    no.addEventListener("click", function () {
      card.classList.add("cp-rejected");
      bar.innerHTML = "";
      bar.appendChild(el("span", "cp-committed", "✕ rejected — nothing applied"));
    });
    bar.appendChild(ok); bar.appendChild(no);
    card.appendChild(bar);
  }

  function renderEditCard(m, proposal) {
    var card = el("div", "cp-card");
    card.appendChild(el("div", "cp-card-title",
      "Proposed fix — <code>" + esc(proposal.path) + "</code>"));
    card.appendChild(renderDiff(proposal.diff));
    approveBar(card, {
      path: "/tools/apply_edit",
      body: { proposal_id: proposal.proposal_id, confirmed: true },
    }, function (r) {
      maybeIndexMemoryNote(card, r);
    });
    m.innerHTML = "";
    m.classList.remove("cp-streaming");
    m.appendChild(el("div", "cp-meta-row",
      '<span class="cp-route">edit proposal, one-shot, expires in ' +
      proposal.expires_minutes + ' min</span>'));
    m.appendChild(card);
    scrollBottom();
  }

  function maybeIndexMemoryNote(card, r) {
    if (r.memory && r.memory.indexed)
      card.appendChild(el("div", "cp-memorynote",
        "Indexed as project memory (" + esc(r.memory.url_or_path) + ")"));
  }

  function renderWriteCard(m, proposal) {
    var card = el("div", "cp-card");
    card.appendChild(el("div", "cp-card-title",
      "Proposed <code>" + esc(String(proposal.action).toLowerCase()) +
      "</code> on live ERPNext — <code>" + esc(proposal.doctype) +
      (proposal.name ? "/" + esc(proposal.name) : "") + "</code>" +
      ' <span class="cp-envlabel">' + esc(proposal.env_label) + "</span>"));
    card.appendChild(el("pre", "cp-writepreview",
      JSON.stringify(proposal.preview.body, null, 2)));
    card.appendChild(el("div", "cp-reasonline",
      "Reason: " + esc(proposal.reason)));
    approveBar(card, {
      path: "/tools/erpnext_write/apply",
      body: { proposal_id: proposal.proposal_id, confirmed: true },
    });
    m.innerHTML = "";
    m.classList.remove("cp-streaming");
    m.appendChild(el("div", "cp-meta-row",
      '<span class="cp-route">erpnext write, one-shot, expires in ' +
      proposal.expires_minutes + ' min</span>'));
    m.appendChild(card);
    scrollBottom();
  }

  // ---------- input handling ----------
  function submit() {
    var q = S.els.input.value.trim();
    if (!q || S.busy) return;
    // Transport validity only: non-empty input always goes through.
    // Short messages ("hi", "ok", "why") are conversationally valid —
    // the router, not a character count, decides what they mean.
    if (isPreview && q.startsWith("/") && q.trim().split(/\s+/).length === 1 &&
        ["/read", "/search", "/explain"].indexOf(q.toLowerCase()) !== -1) {
      systemNote(q + " needs an argument, e.g. " + q + " <something>");
      return;
    }
    var conversationToken = S.conversationToken;
    S.busy = true;
    S.els.sendBtn.disabled = true;
    addUser(q);
    S.els.input.value = "";
    autoGrow();
    var run = q.startsWith("/")
      ? handleCommand(q) : askOrchestrate(q);
    Promise.resolve(run).catch(function (err) {
      if (conversationToken !== S.conversationToken) return;
      appendError(String((err && err.message) || err), {
        kind: errorKind(err),
        status: err && err.status,
      });
    }).finally(function () {
      if (conversationToken !== S.conversationToken) return;
      S.busy = false;
      S.els.sendBtn.disabled = false;
      S.els.input.focus();
    });
  }
  function appendError(detail, opts) {
    // One banner, one claim. A server error shows ONLY the server's real
    // message ("No such file inside the project") — never wrapped in
    // connectivity prose, which directly contradicts it.
    opts = opts || {};
    var msgs = S.els.messages;
    var last = msgs.lastElementChild;
    var html;
    if (opts.kind === "server") {
      html = '<div class="cp-error-banner cp-error-app">' +
        "<strong>Request failed (HTTP " + esc(String(opts.status || "?")) +
        ").</strong> " + esc(detail) + "</div>";
    } else {
      html = '<div class="cp-error-banner">Can’t reach the assistant right now. ' +
        'Is the service running?<span class="cp-error-detail">' + esc(detail) +
        "</span></div>";
    }
    if (last && last.classList.contains("cp-msg-a")) last.innerHTML = html;
    else msgs.appendChild(el("div", "cp-msg cp-msg-a", html));
    scrollBottom();
  }

  function autoGrow() {
    var t = S.els.input;
    t.style.height = "auto";
    t.style.height = Math.min(t.scrollHeight, 140) + "px";
  }

  // ---------- empty state ----------
  function emptyState() {
    var box = el("div", "cp-empty");
    box.appendChild(el("div", "cp-empty-title",
      "Your ERP workspace, with an AI companion."));
    var sugg = isPreview ? [
      "How do I create a Sales Invoice?",
      "What fields does Customer have?",
      "How does hybrid retrieval fuse results?",
      "/explain KeyError when parsing read_file responses",
    ] : ["How do I create a Sales Invoice?", "What is a DocType?"];
    sugg.forEach(function (s) {
      var chip = el("button", "cp-suggestion", esc(s));
      chip.type = "button";
      chip.addEventListener("click", function () {
        S.els.input.value = s;
        autoGrow(); submit();
      });
      box.appendChild(chip);
    });
    box.appendChild(el("div", "cp-empty-hint",
      isPreview ? "Tools: /read /search /explain /edit /newdoc /editdoc"
                : "Ask about ERPNext — answers cite their sources."));
    S.els.messages.appendChild(box);
  }

  // ---------- panel build ----------
  function mountLauncher() {
    // Persistent floating launcher on the page chrome: visible on EVERY
    // Frappe route (home, workspaces, lists, forms, reports) whenever the
    // drawer is closed/minimized, hidden while it is open. Mounted on
    // document.body so no Desk route change can ever unmount it.
    if (document.getElementById("cp-entry")) return;
    var holder = el("div");
    holder.innerHTML =
      '<button id="cp-entry" class="cp-launcher" type="button" title="NexMate (Alt+/)" aria-label="Open NexMate assistant">' +
      '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4" fill="currentColor"/><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></button>';
    var btn = holder.querySelector("#cp-entry");
    document.body.appendChild(btn);
    btn.addEventListener("click", function () { togglePanel(btn); });
  }
  function syncLauncher() {
    var btn = document.getElementById("cp-entry");
    if (btn) btn.style.display =
      (S.els.panel && S.els.panel.classList.contains("cp-open"))
        ? "none" : "inline-flex";
  }
  function watchDeskTheme() {
    // Desk Light/Dark flips: re-seed the read-only Frappe token mapping.
    if (typeof MutationObserver !== "function" || !document.documentElement)
      return;
    if (S.themeObserver) {
      try { S.themeObserver.disconnect(); } catch (e) { /* stale */ }
    }
    S.themeObserver = new MutationObserver(function () {
      if (S.els.root) applyTheme(S.theme); // re-applies the seed match
      seedFrappeTokens();
    });
    S.themeObserver.observe(document.documentElement,
      { attributes: true, attributeFilter: ["data-theme"] });
  }

  function buildPanel() {
    loadState();
    var wrap = el("div"); wrap.id = "cp-root";
    wrap.innerHTML =
      '<div id="cp-panel" class="cp-closed" role="dialog" aria-label="NexMate assistant">' +
      '  <div id="cp-header">' +
      '    <span class="cp-logo"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.2" fill="currentColor"/><circle cx="5.5" cy="6.5" r="2" fill="currentColor"/><circle cx="18.5" cy="6.5" r="2" fill="currentColor"/><circle cx="5.5" cy="17.5" r="2" fill="currentColor"/><circle cx="18.5" cy="17.5" r="2" fill="currentColor"/><path d="M6.8 7.8 10.5 10.5M17.2 7.8 13.5 10.5M6.8 16.2 10.5 13.5M17.2 16.2 13.5 13.5" stroke="currentColor" stroke-width="1.1" fill="none"/></svg></span>' +
      '    <span class="cp-title">NexMate</span>' +
      '    <button id="cp-pin" class="cp-pinbtn" type="button" aria-pressed="false" title="Pin the drawer open" aria-label="Pin the drawer open"><svg class="cp-pin-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 17v5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg><svg class="cp-pin-off" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 17v5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M2 2l20 20" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>' +
      '    <button id="cp-history-btn" type="button" title="History" aria-label="Conversation history"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 7v5l3.5 3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>' +
      '    <button id="cp-expand" type="button" title="Expand drawer" aria-label="Expand drawer"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>' +
      '    <button id="cp-fresh" type="button" title="New chat" aria-label="New chat"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      '    <button id="cp-more-btn" type="button" title="More" aria-label="More options" aria-haspopup="true" aria-expanded="false"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="12" r="1.8" fill="currentColor"/><circle cx="12" cy="12" r="1.8" fill="currentColor"/><circle cx="19" cy="12" r="1.8" fill="currentColor"/></svg></button>' +
      '    <button id="cp-close" type="button" title="Close" aria-label="Close assistant"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      "  </div>" +
      '  <div id="cp-more" class="cp-moremenu" role="menu" aria-label="More options">' +
      '    <button id="cp-theme" role="menuitem" type="button" class="cp-moreitem"><svg class="cp-theme-moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 13A8 8 0 1 1 11 4a6.5 6.5 0 0 0 9 9z" fill="currentColor"/></svg><svg class="cp-theme-sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span id="cp-theme-label">Dark mode</span></button>' +
      '    <button id="cp-settings-btn" role="menuitem" type="button" class="cp-moreitem"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M18.5 5.5l-1.7 1.7M7.2 16.8l-1.7 1.7" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span>Model settings</span></button>' +
      "  </div>" +
      '  <div id="cp-history" role="region" aria-label="Conversation history">' +
      '    <div class="cp-history-head">' +
      '      <input id="cp-history-search" type="text" placeholder="Search your conversations" aria-label="Search conversations">' +
      '      <button id="cp-history-close" type="button" title="Back to chat" aria-label="Back to chat"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      "    </div>" +
      '    <div id="cp-history-list"></div>' +
      "  </div>" +
      '  <div id="cp-settings" role="region" aria-label="Model settings">' +
      '    <div class="cp-settings-head">' +
      '      <span>Model settings</span>' +
      '      <button id="cp-settings-close" type="button" title="Back to chat" aria-label="Back to chat"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      "    </div>" +
      '    <div id="cp-settings-body"></div>' +
      "  </div>" +
      '  <div id="cp-resize"></div>' +
      '  <div id="cp-resize-top"></div>' +
      '  <div id="cp-resize-corner"></div>' +
      '  <div id="cp-messages"></div>' +
      '  <div id="cp-composer">' +
      '    <textarea id="cp-input" rows="1" placeholder="Ask anything about ERPNext..." aria-label="Message NexMate"></textarea>' +
      '    <div class="cp-composer-row">' +
      '    <div id="cp-cap" class="cp-cap">' +
      '      <button id="cp-cap-btn" class="cp-capbtn" type="button" aria-haspopup="true" aria-expanded="false" title="NexMate capability">' +
      '        <span id="cp-cap-label"></span>' +
      '        <svg class="cp-capchev" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>' +
      "      </button>" +
      '      <div id="cp-cap-menu" class="cp-capmenu" role="region" aria-label="NexMate capability">' +
      '        <div class="cp-capline">Your capability: <strong id="cp-cap-current"></strong></div>' +
      '        <div class="cp-capdesc" id="cp-cap-desc"></div>' +
      (isPreview
        ? '        <div class="cp-capswitch"><span class="cp-capswitch-label">Preview persona:</span>' +
          '          <select id="cp-mode" title="Preview persona"><option value="developer">developer</option><option value="employee">employee</option></select></div>'
        : "") +
      '        <div class="cp-capnote">Assigned by your Frappe roles — an administrator changes it in NexMate Settings (Developer Role Rule). It never widens your ERPNext permissions.</div>' +
      "      </div>" +
      "    </div>" +
      (isPreview
        ? ""
        : '      <select id="cp-model-select" class="cp-modelselect" title="Active model" aria-label="Active model"><option value="">Server default</option></select>') +
      '      <button id="cp-send" type="button" title="Send" aria-label="Send">' +
      '        ' + SEND_SVG +
      "      </button>" +
      "    </div>" +
      "  </div>" +
      "</div>";
    document.body.appendChild(wrap);
    if (isPreview) {
      var th = el("div");
      th.innerHTML =
        '<button id="cp-toggle" class="cp-toggle-float" type="button" title="NexMate" aria-label="Open NexMate assistant">' +
        '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4" fill="currentColor"/><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></button>';
      document.body.appendChild(th.querySelector("#cp-toggle"));
    } else {
      mountLauncher();
    }

    S.els = {
      root: wrap,
      messages: wrap.querySelector("#cp-messages"),
      input: wrap.querySelector("#cp-input"),
      sendBtn: wrap.querySelector("#cp-send"),
      panel: wrap.querySelector("#cp-panel"),
      mode: wrap.querySelector("#cp-mode"),
      pinBtn: wrap.querySelector("#cp-pin"),
      capBtn: wrap.querySelector("#cp-cap-btn"),
      capLabel: wrap.querySelector("#cp-cap-label"),
      capMenu: wrap.querySelector("#cp-cap-menu"),
      capCurrent: wrap.querySelector("#cp-cap-current"),
      capDesc: wrap.querySelector("#cp-cap-desc"),
      moreBtn: wrap.querySelector("#cp-more-btn"),
      moreMenu: wrap.querySelector("#cp-more"),
      themeBtn: wrap.querySelector("#cp-theme"),
      themeLabel: wrap.querySelector("#cp-theme-label"),
      expandBtn: wrap.querySelector("#cp-expand"),
      history: wrap.querySelector("#cp-history"),
      historyBtn: wrap.querySelector("#cp-history-btn"),
      historyClose: wrap.querySelector("#cp-history-close"),
      historyList: wrap.querySelector("#cp-history-list"),
      historySearch: wrap.querySelector("#cp-history-search"),
      settings: wrap.querySelector("#cp-settings"),
      settingsBtn: wrap.querySelector("#cp-settings-btn"),
      settingsClose: wrap.querySelector("#cp-settings-close"),
      settingsBody: wrap.querySelector("#cp-settings-body"),
      modelSelect: wrap.querySelector("#cp-model-select"),
    };
    applyTheme(S.theme);
    applyDrawerWidth(S.width);
    applyDrawerHeight(S.height);
    applyPinned(S.pinned);
    seedFrappeTokens();
    bindScrollPersistence();
    syncLauncher();
    if (S.els.moreBtn) {
      S.els.moreBtn.addEventListener("click", toggleMoreMenu);
    }
    if (S.els.themeBtn) {
      S.els.themeBtn.addEventListener("click", function () {
        toggleTheme();
        setMoreMenu(false);
      });
    }
    if (S.els.settingsBtn) {
      S.els.settingsBtn.addEventListener("click", function () {
        setMoreMenu(false);
        openModelSettings();
      });
    }
    if (!isPreview) {
      // Desk: the truthful initial capability comes from boot (derived
      // server-side from live Frappe roles) — never from a stale
      // client-stored value. Responses keep reconciling it.
      try {
        var bootCap = (typeof frappe !== "undefined" && frappe.boot &&
          frappe.boot.copilot_settings)
          ? frappe.boot.copilot_settings.capability : null;
        if (bootCap === "developer" || bootCap === "employee") S.mode = bootCap;
      } catch (e) { /* stub or old bench: keep the stored value */ }
    }
    updateCapabilityControl();
    if (S.els.capBtn) {
      S.els.capBtn.addEventListener("click", function () {
        setCapMenu(!S.capOpen);
      });
    }
    document.addEventListener("click", function (ev) {
      if (!S.capOpen) return;
      try {
        if (ev.target && S.els.capBtn && !S.els.capBtn.contains(ev.target) &&
            S.els.capMenu && !S.els.capMenu.contains(ev.target)) {
          setCapMenu(false);
        }
      } catch (e) { /* detached */ }
    });
    if (S.els.mode) {
      S.els.mode.value = S.mode;
      S.els.mode.addEventListener("change", function () {
        if (!isPreview) return;
        S.mode = S.els.mode.value; persist(); updateModePill();
        systemNote("Switched to " + S.mode + " mode.");
      });
    }

    var toggleEl = document.getElementById("cp-toggle");
    if (toggleEl) toggleEl.addEventListener("click", function () { togglePanel(toggleEl); });
    if (S.els.pinBtn) {
      S.els.pinBtn.addEventListener("click", togglePin);
    }
    wrap.querySelector("#cp-close").addEventListener("click", function () { togglePanel(S.lastFocus); });
    S.els.historyBtn.addEventListener("click", openHistory);
    S.els.historyClose.addEventListener("click", closeHistory);
    S.els.historySearch.addEventListener("input", renderHistoryList);
    if (S.els.settingsClose) {
      S.els.settingsClose.addEventListener("click", closeModelSettings);
    }
    if (!isPreview) loadModelSettings();
    if (S.els.modelSelect) {
      S.els.modelSelect.addEventListener("change", function () {
        var value = S.els.modelSelect.value || "";
        if (value === "__configure__") {
          updateActiveModelLabel();
          openModelSettings();
          return;
        }
        if (S.busy || S.streaming) return;
        var parts = value ? value.split("::") : [""];
        var connection = parts[0] || null;
        var model = parts.length > 1 ? parts.slice(1).join("::") : null;
        frappeCall("set_active_model", { config_id: connection, model_id: model }).then(function () {
          S.active = connection && model ? { connection: connection, model: model } : null;
          updateActiveModelLabel();
          if (S.settingsOpen) loadModelSettings();
        }).catch(function () {
          updateActiveModelLabel();
          systemNote("Could not switch the active model.");
        });
      });
    }
    S.els.expandBtn.addEventListener("click", function () {
      S.expanded = !S.expanded;
      S.els.panel.classList.toggle("cp-expanded", S.expanded);
      S.els.expandBtn.title = S.expanded ? "Restore width" : "Expand drawer";
    });
    S.els.sendBtn.addEventListener("click", function () {
      if (S.streaming) { stopStreaming(); return; }
      submit();
    });
    S.els.input.addEventListener("keydown", function (e) {
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); }
    });
    S.els.input.addEventListener("input", autoGrow);
    wrap.querySelector("#cp-fresh").addEventListener("click", function () {
      if (!isPreview) { startNewChat(); return; }
      newSession();
    });

    // drag-to-resize: left edge = width (360–560), top edge = height
    // (420–vh-24), top-left corner = both; anchored bottom-right,
    // width and height persisted.
    var handle = wrap.querySelector("#cp-resize");
    handle.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      var startX = e.clientX, startW = S.els.panel.offsetWidth;
      function move(ev) {
        applyDrawerWidth(startW + (startX - ev.clientX));
      }
      function up() {
        persistWidth();
        document.removeEventListener("pointermove", move);
        document.removeEventListener("pointerup", up);
      }
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", up);
    });
    var topHandle = wrap.querySelector("#cp-resize-top");
    topHandle.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      var startY = e.clientY, startH = S.els.panel.offsetHeight;
      function move(ev) {
        applyDrawerHeight(startH + (startY - ev.clientY));
      }
      function up() {
        persistHeight();
        document.removeEventListener("pointermove", move);
        document.removeEventListener("pointerup", up);
      }
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", up);
    });
    var cornerHandle = wrap.querySelector("#cp-resize-corner");
    cornerHandle.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      var startX = e.clientX, startY = e.clientY;
      var startW = S.els.panel.offsetWidth, startH = S.els.panel.offsetHeight;
      function move(ev) {
        applyDrawerWidth(startW + (startX - ev.clientX));
        applyDrawerHeight(startH + (startY - ev.clientY));
      }
      function up() {
        persistWidth();
        persistHeight();
        document.removeEventListener("pointermove", move);
        document.removeEventListener("pointerup", up);
      }
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", up);
    });
    window.addEventListener("resize", function () {
      applyDrawerWidth(S.width);
      applyDrawerHeight(S.height || null);
    });

    // click-outside minimize: only when open AND unpinned; clicks inside
    // the drawer, the launcher, NexMate menus or a native modal never do.
    document.addEventListener("pointerdown", function (ev) {
      if (S.pinned || !S.els.panel.classList.contains("cp-open")) return;
      try {
        var t = ev.target;
        if (!t || !t.nodeType) return;
        var launcher = document.getElementById("cp-entry");
        var inNexMate = S.els.panel.contains(t) ||
          (launcher && launcher.contains(t)) ||
          (t.closest && (t.closest(".modal-backdrop, .modal") ||
                         t.closest("#cp-root")));
        if (!inNexMate) togglePanel(S.lastFocus);
      } catch (e) { /* detached node: ignore */ }
    });

    // Escape closes overlays first, then the drawer — never when a nested
    // Frappe dialog is dismissing.
    document.addEventListener("keydown", function (ev) {
      if (!ev || ev.key !== "Escape") return;
      try {
        if (document.querySelector(".modal-backdrop.in, .modal.show, .modal-dialog"))
          return;
      } catch (e) { /* selector unsupported: assume no nested dialog */ }
      if (S.settingsOpen) { closeModelSettings(); return; }
      if (S.capOpen) { setCapMenu(false); return; }
      if (S.historyOpen) { closeHistory(); return; }
      if (S.els.panel.classList.contains("cp-open")) togglePanel(S.lastFocus);
    });

    // Alt+/ toggles the drawer from anywhere in Desk (same precedence).
    document.addEventListener("keydown", function (ev) {
      if (!ev || !ev.altKey || !(ev.key === "/" || ev.code === "Slash")) return;
      try {
        if (document.querySelector(".modal-backdrop.in, .modal.show, .modal-dialog"))
          return;
      } catch (e) { /* assume no nested dialog */ }
      ev.preventDefault();
      togglePanel(S.lastFocus);
    });

    if (!S.els.messages.children.length) emptyState();
    subscribeStream();
    // Desk restores the owner's thread (or starts an owned one); preview
    // stays stateless and keeps the local empty state. A synchronous
    // transport failure must never break the panel build itself.
    if (!isPreview) {
      try {
        var restored = restoreDeskConversation();
        if (restored && restored.then)
          restored.then(null, function () { showEmptyIfBlank(); });
      } catch (e) { showEmptyIfBlank(); }
    }
  }

  function systemNote(text) {
    // Dedupe: validation guards return early without clearing the input,
    // so repeats (held Enter, double taps) would otherwise stack the
    // identical note once per invocation. Consecutive duplicates collapse.
    var msgs = S.els.messages;
    var last = msgs.lastElementChild;
    if (last && last.classList.contains("cp-systemnote") &&
        last.textContent === text) {
      scrollBottom();
      return;
    }
    msgs.appendChild(el("div", "cp-systemnote", esc(text)));
    scrollBottom();
  }

  function togglePanel(opener) {
    var p = S.els.panel;
    var opening = p.classList.contains("cp-closed");
    if (opening) {
      try { S.lastFocus = opener || document.activeElement || null; } catch (e) { /* stub */ }
    }
    p.classList.toggle("cp-closed", !opening);
    p.classList.toggle("cp-open", opening);
    syncLauncher();
    if (opening) S.els.input.focus();
    else if (S.lastFocus && typeof S.lastFocus.focus === "function") {
      try { S.lastFocus.focus(); } catch (e) { /* gone */ }
      closeHistory();
    }
  }

  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", buildPanel);
  else buildPanel();
})();
