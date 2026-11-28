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
    turns: [],
    history: [],
    historyOpen: false,
    expanded: false,
    entryPoint: null,
    lastFocus: null,
    els: {},
  };

  function loadState() {
    try {
      S.conversationId = localStorage.getItem("copilot.conversation") || null;
      S.mode = localStorage.getItem("copilot.mode") || "developer";
      S.theme = localStorage.getItem("copilot.theme") || "light";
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
    if (S.els.root) S.els.root.dataset.nxTheme = S.theme;
    if (S.els.themeBtn) {
      S.els.themeBtn.title = S.theme === "dark"
        ? "Switch to light mode" : "Switch to dark mode";
    }
  }
  function toggleTheme() {
    applyTheme(S.theme === "dark" ? "light" : "dark");
    try { localStorage.setItem("copilot.theme", S.theme); } catch (e) { /* ignore */ }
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
    } else if (data.kind === "reconcile") {
      // The gateway re-requested buffered: discard the partial view; the
      // authoritative answer arrives with the ask() response.
      S.streamText = "";
      S.streamShell.innerHTML =
        '<div class="cp-typing"><span></span><span></span><span></span></div>';
    } else if (data.kind === "error") {
      S.streamShell.classList.remove("cp-streaming");
      S.streamShell.innerHTML =
        '<div class="cp-error-banner">The assistant stopped mid-answer. Please try again.</div>';
      S.streamShell = null;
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
    S.abortController = null;
    S.busy = false;
    if (S.els.sendBtn) S.els.sendBtn.disabled = false;
    S.els.input.focus();
  }

  // ---------- capability pill (server-derived, non-interactive) ----------
  function updateModePill() {
    if (!S.els.modePill) return;
    var label = S.mode === "developer" ? "Developer" : "Employee";
    S.els.modePill.textContent = label;
  }

  function askOrchestrate(question) {
    var conversationToken = S.conversationToken;
    var m = addAssistantShell();
    S.activeStreamToken = conversationToken;
    S.streamShell = m;
    S.streamText = "";
    S.abortController = (typeof AbortController === "function")
      ? new AbortController() : null;
    setStreamingUI(true);
    return chatRequest(question).then(function (r) {
      if (conversationToken !== S.conversationToken) return;
      S.streamShell = null;
      if (r.conversation_id) S.conversationId = r.conversation_id;
      if (!isPreview && (r.mode === "employee" || r.mode === "developer")) {
        S.mode = r.mode;
        updateModePill();
      }
      persist();
      fillAssistant(m, md(r.answer), {
        confidence: r.confidence,
        route: r.route,
        route_how: r.route_how,
        sources: r.sources,
        versions: r.version_info,
      }, r.answer);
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
  var DESK_ENTRY_RETRY_MS = 250;
  var DESK_ENTRY_RETRY_MAX = 80; // ~20s of retries, then chrome fallback
  function deskNavHost() {
    // Frappe v16 Desk renders header.desktop-navbar; the launcher joins the
    // right-side cluster so it sits before the avatar/bell flex. Older desk
    // shapes remain as fallbacks.
    return document.querySelector("header.desktop-navbar .right-nav")
      || document.querySelector("header.desktop-navbar")
      || document.querySelector(".navbar-right")
      || document.querySelector("#navbar")
      || document.querySelector(".navbar")
      || null;
  }
  function placeLauncher(btn) {
    var host = deskNavHost();
    if (!host) return null;
    var avatar = null;
    var AVATAR_SELECTORS = [".avatar", ".frappe-avatar", ".user-avatar"];
    for (var i = 0; i < AVATAR_SELECTORS.length; i++) {
      avatar = host.querySelector(AVATAR_SELECTORS[i]);
      if (avatar) break;
    }
    if (avatar && avatar.parentElement) {
      avatar.parentElement.insertBefore(btn, avatar);
    } else {
      host.insertBefore(btn, host.firstChild);
    }
    var label = "header.desktop-navbar";
    if (host.className) {
      label += " ." + String(host.className).trim().split(/\s+/)[0];
    }
    return label;
  }
  function watchDeskNav(btn) {
    // Desk route changes can re-render the navbar shell; re-insert the
    // launcher whenever it is detached from the document.
    if (typeof MutationObserver !== "function") return;
    if (S.navObserver) {
      try { S.navObserver.disconnect(); } catch (e) { /* stale */ }
    }
    S.navObserver = new MutationObserver(function () {
      if (document.getElementById("cp-entry")) return;
      var placed = placeLauncher(btn);
      if (placed) S.entryPoint = placed;
    });
    S.navObserver.observe(document.body, { childList: true, subtree: true });
  }
  function addDeskEntry(attempt) {
    // The Desk entry point replaces the floating test toggle in Desk. The
    // v16 navbar may not exist yet at DOMContentLoaded, so wait for it with
    // bounded retries before falling back to a chrome-anchored launcher.
    attempt = attempt || 0;
    if (document.getElementById("cp-entry")) return;
    var holder = el("div");
    holder.innerHTML =
      '<button id="cp-entry" class="cp-naventry" type="button" title="NexMate" aria-label="Open NexMate assistant">' +
      '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4" fill="currentColor"/><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg></button>';
    var btn = holder.querySelector("#cp-entry");
    var placed = placeLauncher(btn);
    if (placed) {
      S.entryPoint = placed;
      btn.addEventListener("click", function () { togglePanel(btn); });
      watchDeskNav(btn);
      return;
    }
    if (attempt < DESK_ENTRY_RETRY_MAX) {
      setTimeout(function () { addDeskEntry(attempt + 1); }, DESK_ENTRY_RETRY_MS);
      return;
    }
    // Recorded fallback: no Desk navbar container appeared within the retry
    // budget; anchor the launcher to the page chrome so an accessible entry
    // point always exists.
    document.body.appendChild(btn);
    btn.classList.add("cp-naventry-fallback");
    S.entryPoint = "body-fallback";
    btn.addEventListener("click", function () { togglePanel(btn); });
  }

  function buildPanel() {
    loadState();
    var wrap = el("div"); wrap.id = "cp-root";
    wrap.innerHTML =
      '<div id="cp-panel" class="cp-closed" role="dialog" aria-label="NexMate assistant">' +
      '  <div id="cp-header">' +
      '    <span class="cp-logo"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3.2" fill="currentColor"/><circle cx="5.5" cy="6.5" r="2" fill="currentColor"/><circle cx="18.5" cy="6.5" r="2" fill="currentColor"/><circle cx="5.5" cy="17.5" r="2" fill="currentColor"/><circle cx="18.5" cy="17.5" r="2" fill="currentColor"/><path d="M6.8 7.8 10.5 10.5M17.2 7.8 13.5 10.5M6.8 16.2 10.5 13.5M17.2 16.2 13.5 13.5" stroke="currentColor" stroke-width="1.1" fill="none"/></svg></span>' +
      '    <span class="cp-title">NexMate</span>' +
      '    <button id="cp-history-btn" type="button" title="History" aria-label="Conversation history"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 7v5l3.5 3" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>' +
      '    <button id="cp-expand" type="button" title="Expand drawer" aria-label="Expand drawer"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>' +
      '    <button id="cp-fresh" type="button" title="New chat" aria-label="New chat"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      '    <button id="cp-theme" type="button" title="Switch theme" aria-label="Switch theme"><svg class="cp-theme-moon" viewBox="0 0 24 24" aria-hidden="true"><path d="M20 13A8 8 0 1 1 11 4a6.5 6.5 0 0 0 9 9z" fill="currentColor"/></svg><svg class="cp-theme-sun" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4.5" fill="currentColor"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg></button>' +
      '    <button id="cp-close" type="button" title="Close" aria-label="Close assistant"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      "  </div>" +
      '  <div id="cp-history" role="region" aria-label="Conversation history">' +
      '    <div class="cp-history-head">' +
      '      <input id="cp-history-search" type="text" placeholder="Search your conversations" aria-label="Search conversations">' +
      '      <button id="cp-history-close" type="button" title="Back to chat" aria-label="Back to chat"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round" fill="none"/></svg></button>' +
      "    </div>" +
      '    <div id="cp-history-list"></div>' +
      "  </div>" +
      '  <div id="cp-resize"></div>' +
      '  <div id="cp-messages"></div>' +
      '  <div id="cp-composer">' +
      '    <textarea id="cp-input" rows="1" placeholder="Ask anything about ERPNext..." aria-label="Message NexMate"></textarea>' +
      '    <div class="cp-composer-row">' +
      '      <span id="cp-mode-pill" class="cp-modepill" title="Assigned by your Frappe roles."></span>' +
      (isPreview
        ? '      <select id="cp-mode" title="Mode"><option value="developer">developer</option><option value="employee">employee</option></select>'
        : "") +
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
      addDeskEntry();
    }

    S.els = {
      root: wrap,
      messages: wrap.querySelector("#cp-messages"),
      input: wrap.querySelector("#cp-input"),
      sendBtn: wrap.querySelector("#cp-send"),
      panel: wrap.querySelector("#cp-panel"),
      mode: wrap.querySelector("#cp-mode"),
      modePill: wrap.querySelector("#cp-mode-pill"),
      themeBtn: wrap.querySelector("#cp-theme"),
      expandBtn: wrap.querySelector("#cp-expand"),
      history: wrap.querySelector("#cp-history"),
      historyBtn: wrap.querySelector("#cp-history-btn"),
      historyClose: wrap.querySelector("#cp-history-close"),
      historyList: wrap.querySelector("#cp-history-list"),
      historySearch: wrap.querySelector("#cp-history-search"),
    };
    applyTheme(S.theme);
    updateModePill();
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
    wrap.querySelector("#cp-close").addEventListener("click", function () { togglePanel(S.lastFocus); });
    S.els.historyBtn.addEventListener("click", openHistory);
    S.els.historyClose.addEventListener("click", closeHistory);
    S.els.historySearch.addEventListener("input", renderHistoryList);
    S.els.themeBtn.addEventListener("click", toggleTheme);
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

    // simple drag-to-resize (bounded width)
    var handle = wrap.querySelector("#cp-resize");
    handle.addEventListener("pointerdown", function (e) {
      e.preventDefault();
      var startX = e.clientX, startW = S.els.panel.offsetWidth;
      function move(ev) {
        var w = Math.max(320, Math.min(640, startW + (startX - ev.clientX)));
        S.els.panel.style.width = w + "px";
      }
      function up() {
        document.removeEventListener("pointermove", move);
        document.removeEventListener("pointerup", up);
      }
      document.addEventListener("pointermove", move);
      document.addEventListener("pointerup", up);
    });

    // Escape closes the history overlay first, then the drawer — never
    // when a nested Frappe dialog is dismissing.
    document.addEventListener("keydown", function (ev) {
      if (!ev || ev.key !== "Escape") return;
      try {
        if (document.querySelector(".modal-backdrop.in, .modal.show, .modal-dialog"))
          return;
      } catch (e) { /* selector unsupported: assume no nested dialog */ }
      if (S.historyOpen) { closeHistory(); return; }
      if (S.els.panel.classList.contains("cp-open")) togglePanel(S.lastFocus);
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
