"""Static tests for the NexMate Knowledge Desk page (`nexmate-knowledge`).

No bench, database or browser is involved: the page JSON, the page JS and the
Python sources it talks to are read as text. This covers the page's contract
(registered page name, whitelisted API methods, realtime event, scoped styles,
no markup injection) but NOT Desk asset loading, realtime delivery or actual
rendering -- those need a live site and are verified there.
"""

import json
import re
import unittest
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
PAGE_DIR = APP_ROOT / "erpnext_ai_copilot" / "page" / "nexmate_knowledge"
PAGE_JSON = PAGE_DIR / "nexmate_knowledge.json"
PAGE_JS = PAGE_DIR / "nexmate_knowledge.js"
API_SOURCE = APP_ROOT / "api.py"
REGISTRY_SOURCE = APP_ROOT / "knowledge_registry.py"

PAGE_NAME = "nexmate-knowledge"

API_REFERENCE = re.compile(r"erpnext_ai_copilot\.api\.([a-z_][a-z0-9_]*)")
WHITELISTED_METHOD = re.compile(
    r"@frappe\.whitelist(?:\([^)]*\))?\s*\r?\n\s*def\s+([a-z_][a-z0-9_]*)\s*\(")
REALTIME_EVENT = re.compile(r'KNOWLEDGE_PROGRESS_EVENT\s*=\s*"([^"]+)"')
TEMPLATE_STRING = re.compile(r"const STYLES = `([\s\S]*?)`;")
ACTION_ENTRY = re.compile(r"(\w+):\s*\{([^}]*)\}")

DASHBOARD_METHODS = (
    "knowledge_dashboard",
    "knowledge_reindex",
    "knowledge_delete",
    "knowledge_deactivate",
    "knowledge_chunks",
    "knowledge_sync",
    "knowledge_index_codebase",
)


def read(path):
    return path.read_text(encoding="utf-8")


def css_selectors(css):
    """Selector list per rule line (this CSS keeps one rule per line)."""
    selectors = []
    for line in css.splitlines():
        stripped = line.strip()
        if not stripped.endswith("{") or stripped.startswith("@"):
            continue
        for selector in stripped[:-1].split(","):
            selectors.append(selector.strip())
    return selectors


class KnowledgeDashboardPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads(read(PAGE_JSON))
        cls.js = read(PAGE_JS)
        cls.api_source = read(API_SOURCE)
        cls.registry_source = read(REGISTRY_SOURCE)
        match = TEMPLATE_STRING.search(cls.js)
        cls.css = match.group(1) if match else ""

    # -- page registration ----------------------------------------------

    def test_page_json_contract(self):
        self.assertEqual(self.spec["doctype"], "Page")
        self.assertEqual(self.spec["name"], PAGE_NAME)
        self.assertEqual(self.spec["page_name"], PAGE_NAME)
        self.assertEqual(self.spec["title"], "NexMate Knowledge")
        self.assertEqual(self.spec["module"], "Erpnext AI Copilot")
        self.assertEqual(self.spec["standard"], "Yes")
        self.assertEqual(self.spec["system_page"], 0)
        roles = {entry["role"] for entry in self.spec["roles"]}
        self.assertEqual(roles, {"System Manager", "NexMate User"})
        self.assertNotIn("Guest", roles)

    def test_js_registers_the_page_from_json(self):
        self.assertIn('frappe.pages["%s"]' % self.spec["page_name"], self.js)
        self.assertIn("on_page_load", self.js)
        self.assertIn("frappe.ui.make_app_page", self.js)

    # -- API contract ----------------------------------------------------

    def test_js_references_the_dashboard_methods(self):
        referenced = set(API_REFERENCE.findall(self.js))
        for method in DASHBOARD_METHODS:
            self.assertIn(method, referenced)

    def test_js_only_calls_whitelisted_api_methods(self):
        whitelisted = set(WHITELISTED_METHOD.findall(self.api_source))
        for method in DASHBOARD_METHODS:
            self.assertIn(method, whitelisted)
        referenced = set(API_REFERENCE.findall(self.js))
        self.assertTrue(referenced)
        self.assertEqual(referenced - whitelisted, set())

    def test_mutating_calls_are_post(self):
        self.assertIn('type: "POST"', self.js)

    # -- DOM safety ------------------------------------------------------

    def test_no_markup_injection(self):
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML",
                          "document.write"):
            self.assertNotIn(forbidden, self.js)
        self.assertIn("textContent", self.js)

    def test_errors_are_bounded_and_never_objects(self):
        self.assertIn("function boundedError(", self.js)
        self.assertGreaterEqual(
            len(re.findall(r"setError\(\s*boundedError\(", self.js)), 2)
        # The error reducer always returns a capped string.
        self.assertIn("return text(raw, MAX_ERROR_CHARS);", self.js)

    # -- actions ---------------------------------------------------------

    def test_delete_and_deactivate_confirm_but_reindex_does_not(self):
        entries = dict(ACTION_ENTRY.findall(self.js))
        for key in ("reindex", "deactivate", "delete"):
            self.assertIn(key, entries)
        self.assertIn("confirm: false", entries["reindex"])
        self.assertIn("confirm: true", entries["deactivate"])
        self.assertIn("confirm: true", entries["delete"])
        self.assertIn("confirmAction(", self.js)
        # The wording matches what Deactivate really does now: the service
        # deletes the chunks first, then the row is superseded.
        self.assertIn("chunks", entries["deactivate"])
        self.assertIn("superseded", entries["deactivate"])

    def test_onboarding_card_offers_both_indexing_paths(self):
        self.assertIn("renderOnboarding()", self.js)
        # The card is gated on COMPANY sources, not on every source: public
        # baseline docs must not hide it.
        self.assertIn("this.kpis.company_sources > 0", self.js)
        self.assertNotIn("this.kpis.sources > 0", self.js)
        self.assertIn("Index local directory", self.js)
        self.assertIn("Index GitHub URL", self.js)
        self.assertIn("startOnboarding(", self.js)
        self.assertIn("knowledge_index_codebase", self.js)

    def test_onboarding_never_derives_the_site_client_side(self):
        # The server derives the site from the session: Frappe v16 exposes
        # `frappe.boot.sitename` (not `site_name`) and `frappe.local` is
        # server-side only.
        self.assertNotIn("siteName", self.js)
        self.assertNotIn("frappe.boot.site_name", self.js)
        self.assertNotIn("frappe.boot.sitename", self.js)
        self.assertNotIn("frappe.local", self.js)
        self.assertNotIn("site: site", self.js)
        self.assertIn("args: { kind: kind, location: trimmed }", self.js)

    def test_sync_and_chunk_viewer_are_wired(self):
        self.assertIn("Sync registry", self.js)
        self.assertIn("syncRegistry()", self.js)
        self.assertIn("chunkPanel(", self.js)
        self.assertIn("fetchChunks(", self.js)
        self.assertIn("No chunks", self.js)
        self.assertIn("MAX_CHUNKS = 20", self.js)
        self.assertIn("slice(0, MAX_CHUNKS)", self.js)

    def test_actions_have_busy_state(self):
        self.assertIn("this.busy.add(docId)", self.js)
        self.assertIn("this.busy.delete(docId)", self.js)

    # -- realtime and polling -------------------------------------------

    def test_realtime_channel_matches_registry(self):
        match = REALTIME_EVENT.search(self.registry_source)
        self.assertIsNotNone(match)
        event = match.group(1)
        self.assertIn('PROGRESS_EVENT = "%s"' % event, self.js)
        self.assertIn("frappe.realtime.on(PROGRESS_EVENT", self.js)
        # The publisher is the registry function that emits that constant.
        publish = self.registry_source.split(
            "def publish_indexing_progress", 1)[-1].split("\ndef ", 1)[0]
        self.assertIn("KNOWLEDGE_PROGRESS_EVENT", publish)

    def test_progress_is_broadcast_to_the_requesting_users_room(self):
        publish = self.registry_source.split(
            "def publish_indexing_progress", 1)[-1].split("\ndef ", 1)[0]
        self.assertIn("user=target", publish)
        self.assertNotIn("doctype=KNOWLEDGE_DOCTYPE", publish)

    def test_registry_dashboard_read_is_bounded_and_aggregated(self):
        self.assertIn("MAX_DASHBOARD_QUERY_ROWS", self.registry_source)
        self.assertIn("limit=MAX_DASHBOARD_QUERY_ROWS", self.registry_source)
        self.assertIn("frappe.db.count(", self.registry_source)
        self.assertIn("frappe.db.get_value(", self.registry_source)

    def test_polling_is_ten_seconds_and_stops_when_hidden(self):
        self.assertIn("POLL_INTERVAL_MS = 10000", self.js)
        self.assertIn("visibilitychange", self.js)
        self.assertIn("document.hidden", self.js)
        self.assertIn("this.stopPolling();", self.js)
        self.assertIn("this.startPolling();", self.js)

    # -- styles ----------------------------------------------------------

    def test_styles_are_scoped_to_nmk_classes(self):
        selectors = css_selectors(self.css)
        self.assertTrue(selectors)
        for selector in selectors:
            self.assertTrue(selector.startswith(".nmk-"),
                            "unscoped CSS selector: %r" % selector)

    def test_no_global_css_overrides(self):
        for forbidden in ("body {", "html {", ":root {", ".desk {",
                          ".page-head {"):
            self.assertNotIn(forbidden, self.css)


if __name__ == "__main__":
    unittest.main()
