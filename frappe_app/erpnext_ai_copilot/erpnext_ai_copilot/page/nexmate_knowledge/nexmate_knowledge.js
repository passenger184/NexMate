/* NexMate Knowledge dashboard for the Desk page `nexmate-knowledge`.
 *
 * Data comes only from the whitelisted erpnext_ai_copilot.api knowledge
 * methods; live chunking progress comes from the registry's realtime event
 * `nexmate_knowledge_indexing` (KNOWLEDGE_PROGRESS_EVENT in
 * knowledge_registry.py), broadcast to the signed-in user's room so the
 * `frappe.realtime.on` listener below receives it. Every server value is
 * inserted with textContent and every failure is reduced to a bounded plain
 * string, so nothing the server sends is ever interpreted as markup or
 * rendered as a raw error object.
 */
(function () {
    "use strict";

    const DASHBOARD_METHOD = "erpnext_ai_copilot.api.knowledge_dashboard";
    const REINDEX_METHOD = "erpnext_ai_copilot.api.knowledge_reindex";
    const DELETE_METHOD = "erpnext_ai_copilot.api.knowledge_delete";
    const DEACTIVATE_METHOD = "erpnext_ai_copilot.api.knowledge_deactivate";
    const CHUNKS_METHOD = "erpnext_ai_copilot.api.knowledge_chunks";
    const SYNC_METHOD = "erpnext_ai_copilot.api.knowledge_sync";
    const INDEX_METHOD = "erpnext_ai_copilot.api.knowledge_index_codebase";
    const PROGRESS_EVENT = "nexmate_knowledge_indexing";
    const POLL_INTERVAL_MS = 10000;
    const MAX_ROWS = 100;
    const MAX_CHUNKS = 20;
    const MAX_PROGRESS_ROWS = 50;
    const MAX_TEXT_CHARS = 140;
    const MAX_PREVIEW_CHARS = 400;
    const MAX_ERROR_CHARS = 240;
    const KNOWN_STATUSES = ["active", "failed", "superseded", "deleted"];

    const ACTIONS = {
        reindex: { method: REINDEX_METHOD, label: "Re-index", confirm: false, confirmMessage: "", danger: false },
        deactivate: { method: DEACTIVATE_METHOD, label: "Deactivate", confirm: true, confirmMessage: "Deactivate this Knowledge Source? Its chunks will be deleted from the knowledge store and it will be marked superseded.", danger: false },
        delete: { method: DELETE_METHOD, label: "Delete source", confirm: true, confirmMessage: "Delete this Knowledge Source and all of its chunks? This cannot be undone.", danger: true },
    };

    const COLUMNS = [
        { key: "title", label: "Title", limit: 140 },
        { key: "doc_id", label: "Doc ID", limit: 140 },
        { key: "source_type", label: "Source type", limit: 40 },
        { key: "audience", label: "Audience", limit: 20 },
        { key: "version", label: "Version", limit: 20 },
        { key: "chunks", label: "Chunks", limit: 20 },
        { key: "status", label: "Status", limit: 20 },
        { key: "site", label: "Site", limit: 255 },
        { key: "updated_at", label: "Updated", limit: 40 },
    ];

    const STYLES = `
.nmk-page {
    --nmk-accent: #4263EB;
    --nmk-surface: var(--card-bg, #FFFFFF);
    --nmk-canvas: var(--bg-color, #F7F8FC);
    --nmk-text: var(--text-color, #20243A);
    --nmk-muted: var(--text-muted, #697089);
    --nmk-border: var(--border-color, #E3E6F0);
    --nmk-danger: var(--red-500, #C43D4B);
    --nmk-success: var(--green-500, #16845B);
    --nmk-radius: 10px;
    --nmk-mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    color: var(--nmk-text);
    max-width: 1280px;
    padding: 8px 4px 32px;
}
.nmk-kpis {
    display: grid;
    grid-template-columns: repeat(3, minmax(160px, 1fr));
    gap: 12px;
    margin-bottom: 16px;
}
.nmk-kpi {
    background: var(--nmk-surface);
    border: 1px solid var(--nmk-border);
    border-radius: var(--nmk-radius);
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 14px 16px;
}
.nmk-kpi-label {
    color: var(--nmk-muted);
    font-size: 12px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}
.nmk-kpi-value {
    font-size: 26px;
    font-variant-numeric: tabular-nums;
    font-weight: 600;
}
.nmk-alert {
    align-items: flex-start;
    border: 1px solid transparent;
    border-radius: var(--nmk-radius);
    display: flex;
    font-size: 13px;
    gap: 10px;
    margin-bottom: 12px;
    padding: 10px 12px;
}
.nmk-alert-error {
    background: rgba(196, 61, 75, 0.10);
    border-color: rgba(196, 61, 75, 0.40);
    color: var(--nmk-danger);
}
.nmk-alert-success {
    background: rgba(22, 132, 91, 0.10);
    border-color: rgba(22, 132, 91, 0.40);
    color: var(--nmk-success);
}
.nmk-alert-text {
    flex: 1;
    overflow-wrap: anywhere;
}
.nmk-progress {
    margin-bottom: 16px;
}
.nmk-progress-row {
    align-items: center;
    border-bottom: 1px solid var(--nmk-border);
    display: grid;
    gap: 10px;
    grid-template-columns: minmax(120px, 1fr) 2fr auto;
    padding: 6px 0;
}
.nmk-progress-label {
    font-family: var(--nmk-mono);
    font-size: 12px;
    overflow-wrap: anywhere;
}
.nmk-progress-track {
    background: var(--nmk-border);
    border-radius: 999px;
    height: 8px;
    overflow: hidden;
}
.nmk-progress-fill {
    background: var(--nmk-accent);
    border-radius: 999px;
    height: 100%;
    transition: width 200ms ease-out;
}
.nmk-progress-value {
    color: var(--nmk-muted);
    font-size: 12px;
    font-variant-numeric: tabular-nums;
}
.nmk-sources {
    background: var(--nmk-surface);
    border: 1px solid var(--nmk-border);
    border-radius: var(--nmk-radius);
    padding: 16px;
}
.nmk-section-head {
    align-items: baseline;
    display: flex;
    gap: 8px;
    justify-content: space-between;
}
.nmk-section-title {
    font-size: 15px;
    font-weight: 600;
    margin: 0 0 8px;
}
.nmk-table {
    border-collapse: collapse;
    font-size: 13px;
    width: 100%;
}
.nmk-table th {
    border-bottom: 1px solid var(--nmk-border);
    color: var(--nmk-muted);
    font-weight: 500;
    padding: 8px;
    text-align: left;
    white-space: nowrap;
}
.nmk-table td {
    border-bottom: 1px solid var(--nmk-border);
    padding: 8px;
    vertical-align: top;
}
.nmk-row:hover {
    background: var(--nmk-canvas);
}
.nmk-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
}
.nmk-btn {
    appearance: none;
    background: var(--nmk-surface);
    border: 1px solid var(--nmk-border);
    border-radius: 6px;
    color: var(--nmk-text);
    cursor: pointer;
    font-size: 12px;
    padding: 4px 10px;
}
.nmk-btn:hover {
    border-color: var(--nmk-accent);
    color: var(--nmk-accent);
}
.nmk-btn:focus-visible {
    outline: 2px solid var(--nmk-accent);
    outline-offset: 2px;
}
.nmk-btn:disabled {
    cursor: not-allowed;
    opacity: 0.5;
}
.nmk-btn-quiet {
    background: transparent;
    border-color: transparent;
}
.nmk-btn-danger {
    border-color: var(--nmk-danger);
    color: var(--nmk-danger);
}
.nmk-detail-row td {
    background: var(--nmk-canvas);
}
.nmk-detail {
    display: grid;
    gap: 8px 16px;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    padding: 4px 0;
}
.nmk-detail-title {
    font-size: 13px;
    font-weight: 600;
    grid-column: 1 / -1;
    margin: 0;
}
.nmk-detail-item {
    display: flex;
    flex-direction: column;
    gap: 2px;
}
.nmk-detail-label {
    color: var(--nmk-muted);
    font-size: 11px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
}
.nmk-detail-value {
    font-size: 13px;
    overflow-wrap: anywhere;
}
.nmk-status {
    border-radius: 999px;
    font-size: 11px;
    padding: 1px 8px;
    text-transform: uppercase;
}
.nmk-status-active {
    background: rgba(22, 132, 91, 0.12);
    color: var(--nmk-success);
}
.nmk-status-failed {
    background: rgba(196, 61, 75, 0.12);
    color: var(--nmk-danger);
}
.nmk-status-superseded {
    background: rgba(105, 112, 137, 0.12);
    color: var(--nmk-muted);
}
.nmk-status-deleted {
    background: rgba(105, 112, 137, 0.12);
    color: var(--nmk-muted);
}
.nmk-status-unknown {
    background: rgba(105, 112, 137, 0.12);
    color: var(--nmk-muted);
}
.nmk-muted {
    color: var(--nmk-muted);
    font-size: 12px;
}
.nmk-mono {
    font-family: var(--nmk-mono);
    font-size: 12px;
}
.nmk-busy {
    color: var(--nmk-muted);
    font-size: 12px;
    font-style: italic;
}
.nmk-onboarding {
    background: var(--nmk-surface);
    border: 1px dashed var(--nmk-accent);
    border-radius: var(--nmk-radius);
    margin-bottom: 16px;
    padding: 16px;
}
.nmk-onboarding-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 10px 0;
}
.nmk-onboarding-status {
    color: var(--nmk-muted);
    font-size: 12px;
    margin: 0;
    overflow-wrap: anywhere;
}
.nmk-head-actions {
    align-items: center;
    display: flex;
    gap: 8px;
}
.nmk-chunk-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    grid-column: 1 / -1;
    margin-top: 8px;
}
.nmk-chunk {
    border: 1px solid var(--nmk-border);
    border-radius: 8px;
    padding: 8px 10px;
}
.nmk-chunk-head {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    justify-content: space-between;
}
.nmk-chunk-section {
    font-weight: 600;
    overflow-wrap: anywhere;
}
.nmk-chunk-path {
    color: var(--nmk-muted);
    font-family: var(--nmk-mono);
    font-size: 11px;
    overflow-wrap: anywhere;
}
.nmk-chunk-preview {
    font-size: 12px;
    margin: 6px 0 0;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
}
.nmk-sr-only {
    border: 0;
    clip: rect(0, 0, 0, 0);
    height: 1px;
    margin: -1px;
    overflow: hidden;
    padding: 0;
    position: absolute;
    white-space: nowrap;
    width: 1px;
}
@media (max-width: 720px) {
    .nmk-kpis {
        grid-template-columns: 1fr;
    }
    .nmk-progress-row {
        grid-template-columns: 1fr;
    }
}
@media (prefers-reduced-motion: reduce) {
    .nmk-progress-fill {
        transition: none;
    }
}
`;

    let stylesInjected = false;

    function injectStyles() {
        if (stylesInjected || document.getElementById("nmk-styles")) {
            stylesInjected = true;
            return;
        }
        const style = document.createElement("style");
        style.id = "nmk-styles";
        style.textContent = STYLES;
        document.head.appendChild(style);
        stylesInjected = true;
    }

    function el(tag, className, value) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (value !== undefined && value !== null) node.textContent = String(value);
        return node;
    }

    function clear(node) {
        while (node.firstChild) node.removeChild(node.firstChild);
    }

    /** A bounded plain string from a server value; anything else is empty. */
    function text(value, limit) {
        let out = "";
        if (typeof value === "string") {
            out = value;
        } else if (typeof value === "number" && Number.isFinite(value)) {
            out = String(value);
        }
        const cap = limit || MAX_TEXT_CHARS;
        return out.length > cap ? out.slice(0, cap) + "\u2026" : out;
    }

    function count(value) {
        const number = Number(value);
        if (!Number.isFinite(number) || number < 0) return 0;
        return Math.floor(number);
    }

    function clamp(value, min, max) {
        return Math.min(max, Math.max(min, value));
    }

    function button(label, className, handler) {
        const node = el("button", className, label);
        node.type = "button";
        node.addEventListener("click", handler);
        return node;
    }

    function confirmAction(message, action) {
        if (typeof frappe !== "undefined" && typeof frappe.confirm === "function") {
            frappe.confirm(message, action);
            return;
        }
        if (typeof window !== "undefined" && typeof window.confirm === "function"
            && window.confirm(message)) {
            action();
        }
    }

    /** One bounded, tag-stripped line from an XHR failure; never an object. */
    function boundedError(xhr, fallback) {
        let raw = "";
        try {
            const response = (xhr && xhr.responseJSON) || {};
            const messages = response._server_messages;
            if (Array.isArray(messages) && messages.length) {
                const parsed = JSON.parse(String(messages[0]));
                if (typeof parsed === "string") {
                    raw = parsed;
                } else if (parsed && typeof parsed.message === "string") {
                    raw = parsed.message;
                }
            } else if (typeof response.exc_type === "string") {
                raw = response.exc_type.split(".").pop();
            } else if (xhr && xhr.status) {
                raw = "HTTP " + String(count(xhr.status));
            }
        } catch (error) {
            raw = "";
        }
        raw = raw.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ").trim();
        if (!raw) raw = typeof fallback === "string" ? fallback : "";
        return text(raw, MAX_ERROR_CHARS);
    }

    function statusClass(status) {
        return KNOWN_STATUSES.indexOf(status) >= 0 ? status : "unknown";
    }

    function actionAllowed(action, status) {
        if (action === "deactivate") return status === "active";
        return status === "active" || status === "failed";
    }

    class KnowledgeDashboard {
        constructor(page) {
            this.page = page;
            this.root = null;
            this.sections = {};
            this.sources = [];
            this.kpis = { sources: 0, chunks: 0, failed_jobs: 0 };
            this.progress = new Map();
            this.chunks = new Map();
            this.onboarding = { kind: "", location: "", jobId: "", message: "" };
            this.onboardingBusy = false;
            this.syncing = false;
            this.busy = new Set();
            this.expanded = new Set();
            this.pollTimer = null;
            this.loading = false;
            this.realtimeBound = false;
            this.visibilityBound = false;
            this.error = "";
            this.notice = "";
        }

        mount() {
            if (this.root) return;
            const body = this.page.body;
            const container = body && body.jquery ? body.get(0) : body;
            if (!container) return;
            injectStyles();
            const root = el("div", "nmk-page");
            root.setAttribute("role", "region");
            root.setAttribute("aria-label", __("NexMate Knowledge Sources"));
            this.sections.kpis = el("div", "nmk-kpis");
            this.sections.alerts = el("div", "nmk-alerts");
            this.sections.progress = el("section", "nmk-progress");
            this.sections.onboarding = el("section", "nmk-onboarding");
            this.sections.table = el("section", "nmk-sources");
            root.appendChild(this.sections.kpis);
            root.appendChild(this.sections.alerts);
            root.appendChild(this.sections.progress);
            root.appendChild(this.sections.onboarding);
            root.appendChild(this.sections.table);
            container.appendChild(root);
            this.root = root;
        }

        show() {
            this.mount();
            this.bindRealtime();
            this.bindVisibility();
            this.refresh();
            this.startPolling();
        }

        hide() {
            this.stopPolling();
        }

        bindRealtime() {
            if (this.realtimeBound) return;
            if (typeof frappe === "undefined" || !frappe.realtime
                || typeof frappe.realtime.on !== "function") {
                return;
            }
            frappe.realtime.on(PROGRESS_EVENT, (payload) => this.onProgress(payload));
            this.realtimeBound = true;
        }

        bindVisibility() {
            if (this.visibilityBound || typeof document === "undefined") return;
            this.visibilityBound = true;
            document.addEventListener("visibilitychange", () => {
                if (document.hidden) {
                    this.stopPolling();
                } else if (this.isVisible()) {
                    this.refresh();
                    this.startPolling();
                }
            });
        }

        isVisible() {
            if (typeof document !== "undefined" && document.hidden) return false;
            if (!this.root || !this.root.isConnected) return false;
            return this.root.offsetParent !== null;
        }

        startPolling() {
            if (this.pollTimer) return;
            this.pollTimer = setInterval(() => {
                if (!this.isVisible()) {
                    this.stopPolling();
                    return;
                }
                this.refresh();
            }, POLL_INTERVAL_MS);
        }

        stopPolling() {
            if (!this.pollTimer) return;
            clearInterval(this.pollTimer);
            this.pollTimer = null;
        }

        refresh() {
            if (this.loading) return;
            this.loading = true;
            frappe.call({
                method: DASHBOARD_METHOD,
                callback: (response) => {
                    this.loading = false;
                    this.applyDashboard(response && response.message);
                },
                error: (xhr) => {
                    this.loading = false;
                    this.setError(boundedError(
                        xhr, __("Could not load the Knowledge dashboard.")));
                },
            });
        }

        applyDashboard(payload) {
            if (!payload || typeof payload !== "object") {
                this.setError(__("The dashboard returned an unexpected response."));
                return;
            }
            const kpis = payload.kpis && typeof payload.kpis === "object"
                ? payload.kpis : {};
            this.kpis = {
                sources: count(kpis.sources),
                chunks: count(kpis.chunks),
                failed_jobs: count(kpis.failed_jobs),
            };
            const rows = Array.isArray(payload.sources)
                ? payload.sources.slice(0, MAX_ROWS) : [];
            this.sources = rows.filter((row) => row && typeof row === "object");
            this.error = "";
            this.render();
        }

        onProgress(payload) {
            if (!payload || typeof payload !== "object") return;
            const docId = text(payload.doc_id, MAX_TEXT_CHARS);
            if (!docId) return;
            const done = count(payload.done);
            const total = count(payload.total);
            if (total <= 0 || done > total) return;
            const raw = Number(payload.percent);
            const percent = Number.isFinite(raw)
                ? clamp(Math.round(raw), 0, 100)
                : Math.round(done * 100 / total);
            // Bounded: the map is display-only and must not grow forever.
            while (this.progress.size >= MAX_PROGRESS_ROWS) {
                const oldest = this.progress.keys().next().value;
                this.progress.delete(oldest);
            }
            this.progress.set(docId, { done: done, total: total, percent: percent });
            if (this.sections.progress) this.renderProgress();
        }

        setError(message) {
            this.error = text(message, MAX_ERROR_CHARS)
                || __("The request failed.");
            this.notice = "";
            if (this.sections.alerts) this.renderAlerts();
        }

        setNotice(message) {
            this.notice = text(message, MAX_ERROR_CHARS);
            this.error = "";
            if (this.sections.alerts) this.renderAlerts();
        }

        render() {
            this.renderKpis();
            this.renderAlerts();
            this.renderProgress();
            this.renderOnboarding();
            this.renderTable();
        }

        renderKpis() {
            const box = this.sections.kpis;
            if (!box) return;
            clear(box);
            const cards = [
                ["Sources", this.kpis.sources],
                ["Chunks", this.kpis.chunks],
                ["Failed jobs", this.kpis.failed_jobs],
            ];
            cards.forEach((card) => {
                const node = el("div", "nmk-kpi");
                node.appendChild(el("span", "nmk-kpi-label", __(card[0])));
                node.appendChild(el("span", "nmk-kpi-value", String(card[1])));
                box.appendChild(node);
            });
        }

        renderAlerts() {
            const box = this.sections.alerts;
            if (!box) return;
            clear(box);
            if (this.error) {
                const alert = el("div", "nmk-alert nmk-alert-error");
                alert.setAttribute("role", "alert");
                alert.appendChild(el("span", "nmk-alert-text", this.error));
                alert.appendChild(button(__("Dismiss"), "nmk-btn nmk-btn-quiet", () => {
                    this.error = "";
                    this.renderAlerts();
                }));
                box.appendChild(alert);
            }
            if (this.notice) {
                const alert = el("div", "nmk-alert nmk-alert-success");
                alert.setAttribute("role", "status");
                alert.appendChild(el("span", "nmk-alert-text", this.notice));
                alert.appendChild(button(__("Dismiss"), "nmk-btn nmk-btn-quiet", () => {
                    this.notice = "";
                    this.renderAlerts();
                }));
                box.appendChild(alert);
            }
        }

        renderProgress() {
            const box = this.sections.progress;
            if (!box) return;
            clear(box);
            box.appendChild(el("h2", "nmk-section-title", __("Indexing progress")));
            if (!this.progress.size) {
                box.appendChild(el("p", "nmk-muted", __("No indexing job is running.")));
                return;
            }
            Array.from(this.progress.keys()).sort().forEach((docId) => {
                const entry = this.progress.get(docId);
                const row = el("div", "nmk-progress-row");
                row.appendChild(el("span", "nmk-progress-label", docId));
                const track = el("div", "nmk-progress-track");
                track.setAttribute("role", "progressbar");
                track.setAttribute("aria-valuemin", "0");
                track.setAttribute("aria-valuemax", "100");
                track.setAttribute("aria-valuenow", String(entry.percent));
                track.setAttribute("aria-label", __("Indexing progress for {0}", [docId]));
                const fill = el("div", "nmk-progress-fill");
                fill.style.width = String(entry.percent) + "%";
                track.appendChild(fill);
                row.appendChild(track);
                row.appendChild(el("span", "nmk-progress-value",
                    entry.done + "/" + entry.total + " (" + entry.percent + "%)"));
                box.appendChild(row);
            });
        }

        renderOnboarding() {
            const box = this.sections.onboarding;
            if (!box) return;
            clear(box);
            // The prompt is for a fresh install: no company knowledge yet.
            if (this.kpis.sources > 0) return;
            box.appendChild(el("h2", "nmk-section-title",
                __("Get started with company knowledge")));
            box.appendChild(el("p", "nmk-muted",
                __("No Knowledge Sources are registered yet. Index your codebase from a local directory or a GitHub URL; progress appears above.")));
            const actions = el("div", "nmk-onboarding-actions");
            [
                ["local", __("Index local directory")],
                ["github", __("Index GitHub URL")],
            ].forEach((entry) => {
                const node = button(entry[1], "nmk-btn", () => this.startOnboarding(entry[0]));
                if (this.onboardingBusy) node.disabled = true;
                actions.appendChild(node);
            });
            box.appendChild(actions);
            if (this.onboarding.message || this.onboarding.location) {
                const parts = [
                    this.onboarding.kind,
                    this.onboarding.location,
                    this.onboarding.jobId ? __("job {0}", [this.onboarding.jobId]) : "",
                    this.onboarding.message,
                ].filter(Boolean);
                box.appendChild(el("p", "nmk-onboarding-status", parts.join(" \u2014 ")));
            }
        }

        siteName() {
            if (typeof frappe === "undefined") return "";
            const boot = frappe.boot && frappe.boot.site_name;
            if (typeof boot === "string" && boot) return boot;
            const local = frappe.local && frappe.local.site;
            return typeof local === "string" ? local : "";
        }

        promptLocation(kind, action) {
            const label = kind === "local"
                ? __("Absolute path of the source directory")
                : __("GitHub repository URL (https)");
            if (typeof frappe !== "undefined" && typeof frappe.prompt === "function") {
                frappe.prompt(
                    [{ fieldname: "location", fieldtype: "Data", label: label, reqd: 1 }],
                    (values) => action((values && values.location) || ""),
                    __("Index codebase"), __("Start indexing"));
                return;
            }
            if (typeof window !== "undefined" && typeof window.prompt === "function") {
                const value = window.prompt(label, "");
                if (value) action(value);
            }
        }

        startOnboarding(kind) {
            if (this.onboardingBusy) return;
            this.promptLocation(kind, (location) => {
                const trimmed = typeof location === "string" ? location.trim() : "";
                if (!trimmed) return;
                const site = this.siteName();
                if (!site) {
                    this.setError(__("The current site could not be determined."));
                    return;
                }
                this.onboardingBusy = true;
                this.onboarding = { kind: kind, location: trimmed, jobId: "",
                    message: __("Queueing\u2026") };
                this.renderOnboarding();
                frappe.call({
                    method: INDEX_METHOD,
                    type: "POST",
                    args: { kind: kind, location: trimmed, site: site },
                    callback: (response) => {
                        this.onboardingBusy = false;
                        const result = response && response.message;
                        if (result && result.ok) {
                            this.onboarding = {
                                kind: kind, location: trimmed,
                                jobId: text(result.job_id, MAX_TEXT_CHARS),
                                message: __("Indexing queued. Progress appears above."),
                            };
                            this.setNotice(__("Codebase indexing queued"));
                        } else {
                            this.onboarding = { kind: kind, location: trimmed,
                                jobId: "", message: "" };
                            this.setError((result && text(result.detail, MAX_ERROR_CHARS))
                                || __("Could not queue the indexing job."));
                        }
                        this.renderOnboarding();
                    },
                    error: (xhr) => {
                        this.onboardingBusy = false;
                        this.onboarding = { kind: kind, location: trimmed,
                            jobId: "", message: "" };
                        this.setError(boundedError(
                            xhr, __("Could not queue the indexing job.")));
                        this.renderOnboarding();
                    },
                });
            });
        }

        syncRegistry() {
            if (this.syncing) return;
            this.syncing = true;
            this.renderTable();
            frappe.call({
                method: SYNC_METHOD,
                type: "POST",
                callback: (response) => {
                    this.syncing = false;
                    const result = response && response.message;
                    if (result && result.ok) {
                        this.setNotice(__(
                            "Registry synced: {0} created, {1} updated, {2} deleted, {3} failed",
                            [count(result.created), count(result.updated),
                             count(result.deleted), count(result.failed)]));
                    } else {
                        this.setError((result && text(result.detail, MAX_ERROR_CHARS))
                            || __("The registry sync failed."));
                    }
                    this.refresh();
                },
                error: (xhr) => {
                    this.syncing = false;
                    this.setError(boundedError(
                        xhr, __("The registry sync failed.")));
                    this.refresh();
                },
            });
        }


        renderTable() {
            const box = this.sections.table;
            if (!box) return;
            clear(box);
            const head = el("div", "nmk-section-head");
            head.appendChild(el("h2", "nmk-section-title", __("Sources")));
            const headActions = el("div", "nmk-head-actions");
            headActions.appendChild(el("span", "nmk-muted",
                __("{0} shown", [String(this.sources.length)])));
            const syncButton = button(
                this.syncing ? __("Syncing\u2026") : __("Sync registry"),
                "nmk-btn", () => this.syncRegistry());
            syncButton.disabled = this.syncing;
            headActions.appendChild(syncButton);
            head.appendChild(headActions);
            box.appendChild(head);
            if (!this.sources.length) {
                box.appendChild(el("p", "nmk-muted",
                    __("No Knowledge Sources are registered for this site yet.")));
                return;
            }
            const table = el("table", "nmk-table");
            table.appendChild(el("caption", "nmk-sr-only", __("Knowledge Sources")));
            const thead = el("thead");
            const headRow = el("tr");
            COLUMNS.forEach((column) => {
                const th = el("th", null, __(column.label));
                th.scope = "col";
                headRow.appendChild(th);
            });
            const actionsHead = el("th", null, __("Actions"));
            actionsHead.scope = "col";
            headRow.appendChild(actionsHead);
            thead.appendChild(headRow);
            table.appendChild(thead);
            const tbody = el("tbody");
            this.sources.forEach((source) => this.renderSourceRow(tbody, source));
            table.appendChild(tbody);
            box.appendChild(table);
        }

        renderSourceRow(tbody, source) {
            const docId = text(source.doc_id, MAX_TEXT_CHARS);
            const status = text(source.status, 20);
            const row = el("tr", "nmk-row");
            COLUMNS.forEach((column) => {
                const cell = el("td");
                const value = text(source[column.key], column.limit);
                if (column.key === "doc_id") {
                    cell.appendChild(el("span", "nmk-mono", value || "\u2014"));
                } else if (column.key === "status") {
                    cell.appendChild(el("span",
                        "nmk-status nmk-status-" + statusClass(status),
                        value || "\u2014"));
                } else {
                    cell.appendChild(el("span", null, value || "\u2014"));
                }
                row.appendChild(cell);
            });
            const actions = el("td", "nmk-actions");
            if (this.busy.has(docId)) {
                actions.appendChild(el("span", "nmk-busy", __("Working\u2026")));
            } else {
                actions.appendChild(button(__("View chunks"), "nmk-btn nmk-btn-quiet",
                    () => this.toggleExpanded(docId)));
                Object.keys(ACTIONS).forEach((key) => {
                    if (!actionAllowed(key, status)) return;
                    const action = ACTIONS[key];
                    const className = action.danger
                        ? "nmk-btn nmk-btn-danger" : "nmk-btn";
                    actions.appendChild(button(__(action.label), className,
                        () => this.startAction(key, docId)));
                });
            }
            row.appendChild(actions);
            tbody.appendChild(row);
            if (this.expanded.has(docId)) {
                tbody.appendChild(this.detailRow(source));
            }
        }

        detailRow(source) {
            const docId = text(source.doc_id, MAX_TEXT_CHARS);
            const row = el("tr", "nmk-detail-row");
            const cell = el("td");
            cell.colSpan = COLUMNS.length + 1;
            const panel = el("div", "nmk-detail");
            panel.appendChild(el("h3", "nmk-detail-title", __("Source details")));
            const fields = [
                ["Doc ID", docId],
                ["Source type", text(source.source_type, 40)],
                ["Audience", text(source.audience, 20)],
                ["Version", String(count(source.version))],
                ["Chunks", String(count(source.chunks))],
                ["Status", text(source.status, 20)],
                ["Site", text(source.site, 255)],
                ["Updated", text(source.updated_at, 40)],
            ];
            fields.forEach((field) => {
                const item = el("div", "nmk-detail-item");
                item.appendChild(el("span", "nmk-detail-label", __(field[0])));
                item.appendChild(el("span", "nmk-detail-value", field[1] || "\u2014"));
                panel.appendChild(item);
            });
            cell.appendChild(panel);
            cell.appendChild(this.chunkPanel(docId));
            row.appendChild(cell);
            return row;
        }

        chunkPanel(docId) {
            const panel = el("div", "nmk-chunk-list");
            panel.appendChild(el("h4", "nmk-detail-title", __("Stored chunks")));
            const state = this.chunks.get(docId);
            if (!state || state.state === "loading") {
                panel.appendChild(el("p", "nmk-muted", __("Loading chunks\u2026")));
                return panel;
            }
            if (state.state === "error") {
                panel.appendChild(el("p", "nmk-muted",
                    state.message || __("Could not load chunks.")));
                return panel;
            }
            const chunks = Array.isArray(state.chunks)
                ? state.chunks.slice(0, MAX_CHUNKS) : [];
            if (!chunks.length) {
                panel.appendChild(el("p", "nmk-muted", __("No chunks")));
                return panel;
            }
            panel.appendChild(el("p", "nmk-muted",
                __("Showing {0} of {1} chunks", [
                    String(chunks.length), String(count(state.total))])));
            chunks.forEach((chunk) => {
                const item = el("div", "nmk-chunk");
                const headRow = el("div", "nmk-chunk-head");
                headRow.appendChild(el("span", "nmk-chunk-section",
                    text(chunk.section, 200) || __("(no section)")));
                headRow.appendChild(el("span", "nmk-chunk-path",
                    text(chunk.url_or_path, 255)));
                item.appendChild(headRow);
                item.appendChild(el("p", "nmk-chunk-preview",
                    text(chunk.preview, MAX_PREVIEW_CHARS)));
                panel.appendChild(item);
            });
            return panel;
        }

        fetchChunks(docId) {
            this.chunks.set(docId, { state: "loading" });
            frappe.call({
                method: CHUNKS_METHOD,
                args: { doc_id: docId, limit: MAX_CHUNKS },
                callback: (response) => {
                    const payload = response && response.message;
                    if (payload && payload.ok) {
                        this.chunks.set(docId, {
                            state: "done",
                            total: count(payload.total),
                            chunks: Array.isArray(payload.chunks) ? payload.chunks : [],
                        });
                    } else {
                        this.chunks.set(docId, {
                            state: "error",
                            message: (payload && text(payload.detail, MAX_ERROR_CHARS))
                                || __("Could not load chunks."),
                        });
                    }
                    this.renderTable();
                },
                error: (xhr) => {
                    this.chunks.set(docId, {
                        state: "error",
                        message: boundedError(xhr, __("Could not load chunks.")),
                    });
                    this.renderTable();
                },
            });
        }

        toggleExpanded(docId) {
            if (this.expanded.has(docId)) {
                this.expanded.delete(docId);
                this.chunks.delete(docId);
            } else {
                this.expanded.add(docId);
                this.fetchChunks(docId);
            }
            this.renderTable();
        }

        startAction(key, docId) {
            const action = ACTIONS[key];
            if (!action || this.busy.has(docId)) return;
            if (action.confirm) {
                confirmAction(__(action.confirmMessage),
                    () => this.runAction(key, docId));
            } else {
                this.runAction(key, docId);
            }
        }

        runAction(key, docId) {
            const action = ACTIONS[key];
            if (!action || this.busy.has(docId)) return;
            this.busy.add(docId);
            this.renderTable();
            frappe.call({
                method: action.method,
                type: "POST",
                args: { doc_id: docId },
                callback: (response) => {
                    this.busy.delete(docId);
                    const result = response && response.message;
                    if (result && result.ok) {
                        const detail = text(result.detail, MAX_ERROR_CHARS);
                        this.setNotice(__(action.label) + " "
                            + __("completed for") + " " + docId
                            + (detail ? " (" + detail + ")" : ""));
                    } else {
                        this.setError((result && text(result.detail, MAX_ERROR_CHARS))
                            || __("The action failed."));
                    }
                    this.refresh();
                },
                error: (xhr) => {
                    this.busy.delete(docId);
                    this.setError(boundedError(xhr, __("The action failed.")));
                    this.refresh();
                },
            });
        }
    }

    frappe.pages["nexmate-knowledge"].on_page_load = function (wrapper) {
        const page = frappe.ui.make_app_page({
            parent: wrapper,
            title: __("NexMate Knowledge"),
            single_column: true,
        });
        const dashboard = new KnowledgeDashboard(page);
        wrapper.nexmate_knowledge = dashboard;
        dashboard.show();
    };

    frappe.pages["nexmate-knowledge"].on_page_show = function (wrapper) {
        if (wrapper.nexmate_knowledge) wrapper.nexmate_knowledge.show();
    };

    frappe.pages["nexmate-knowledge"].on_page_hide = function (wrapper) {
        if (wrapper.nexmate_knowledge) wrapper.nexmate_knowledge.hide();
    };
})();
