"""P3-3 owner-decision evidence for U1 (physical tenancy), U7 (durable
workflow/audit) and U8 (versions/packaging).

These are decision-level assertions over clauses already implemented in this
repository. They are deliberately not a claim that any U-item is fully
verified: the U2/U4 and Knowledge-Sources/repository-registry anchors live on
the RAG branch, and retention/RPO/RTO and Python-3.12 Docker parity remain
P3-2 gaps. See
``NEXMATE_EXPERTISE/ARCHITECTURE/P3-3_DECISION_EVIDENCE.md``.

Run: .venv/bin/python -m unittest tests.test_p3_3_decisions -v
"""

import ast
import json
import os
import re
import shutil
import tempfile
import tomllib
import unittest
from pathlib import Path

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
os.environ["NEXMATE_TEST_USER"] = "p3-3-user"
os.environ["NEXMATE_TEST_SITE"] = "p3-3-site"

from frappe_app.erpnext_ai_copilot import __version__, audit, proposals
from rag import acl

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"

SITE_A = "acme.frontend"
SITE_B = "acme.backend"  # same company as SITE_A, deliberately a separate site


def gateway_scope(site, tiers=("public", "site", "restricted"), roles=()):
    return {"site": site, "tiers": list(tiers), "roles": list(roles),
            "derived_by": "frappe-gateway"}


def stamped(source_type, site):
    meta = {"url_or_path": f"{source_type}-{site or 'global'}"}
    return acl.stamp_metadata(meta, source_type, site)


class Node:
    def __init__(self, metadata):
        self.metadata = metadata


class U1PhysicalTenancyTest(unittest.TestCase):
    """U1: public docs global/read-only; private knowledge per site."""

    def test_public_docs_are_global_metadata(self):
        meta_a = stamped("public_doc", SITE_A)
        meta_b = stamped("public_doc", SITE_B)
        self.assertEqual(meta_a, {"url_or_path": "public_doc-acme.frontend",
                                  "site": "", "visibility": "public"})
        self.assertEqual(meta_a["site"], "")
        self.assertEqual(meta_b["site"], "")
        self.assertEqual(meta_a["visibility"], "public")
        self.assertEqual(meta_b["visibility"], "public")
        # The same public record is readable from either site's scope.
        self.assertTrue(acl.match_metadata(meta_a, gateway_scope(SITE_A)))
        self.assertTrue(acl.match_metadata(meta_b, gateway_scope(SITE_B)))
        self.assertTrue(acl.match_metadata(meta_a, gateway_scope(SITE_B)))

    def test_private_sources_are_per_site_even_for_one_company(self):
        for source_type in ("company_doc", "our_code", "resolved_issue"):
            with self.subTest(source_type=source_type):
                meta = stamped(source_type, SITE_A)
                self.assertEqual(meta["site"], SITE_A)
                self.assertEqual(meta["visibility"], "site")
                self.assertTrue(acl.match_metadata(meta, gateway_scope(SITE_A)))
                self.assertFalse(acl.match_metadata(meta, gateway_scope(SITE_B)))
                where_b = json.dumps(acl.scope_where(gateway_scope(SITE_B)))
                self.assertNotIn(SITE_A, where_b)
                self.assertIn(SITE_B, where_b)

    def test_restricted_roles_still_require_overlap(self):
        meta = stamped("our_code", SITE_A)
        meta["visibility"] = "restricted"
        meta["allowed_roles"] = ["Payroll"]
        self.assertTrue(acl.match_metadata(
            meta, gateway_scope(SITE_A, roles=["Payroll"])))
        self.assertFalse(acl.match_metadata(
            meta, gateway_scope(SITE_A, roles=["Engineer"])))
        # A role match on another site never reaches this chunk.
        self.assertFalse(acl.match_metadata(
            meta, gateway_scope(SITE_B, roles=["Payroll"])))

    def test_unstamped_or_invalid_metadata_fails_closed(self):
        admin = gateway_scope(
            SITE_A, roles=["Administrator", "System Manager"])
        valid = stamped("public_doc", SITE_A)
        acl.assert_stamped([Node(valid)])
        invalid = [
            {},
            {"site": SITE_A},
            {"site": SITE_A, "visibility": "tenant"},
            {"site": SITE_A, "visibility": "public"},
            {"site": SITE_A, "visibility": "restricted"},
            {"site": SITE_A, "visibility": "restricted",
             "allowed_roles": "Engineer"},
            {"site": SITE_A, "visibility": "restricted", "allowed_roles": []},
        ]
        for meta in invalid:
            with self.subTest(meta=str(meta)):
                with self.assertRaises(RuntimeError):
                    acl.assert_stamped([Node(meta)])
        # The retrieval predicate fails closed for unstamped/invalid shapes.
        # A public label is global by design, so a contradictory public+site
        # stamp is rejected at build time (above), not remapped here.
        unreachable = [meta for meta in invalid
                       if not (meta.get("visibility") == "public")]
        for meta in unreachable:
            with self.subTest(unreachable=str(meta)):
                self.assertFalse(acl.match_metadata(meta, admin))
        for meta in (None, "not-a-dict", []):
            self.assertFalse(acl.match_metadata(meta, admin))
        empty = gateway_scope(SITE_A, tiers=())
        self.assertEqual(acl.scope_where(empty),
                         {"visibility": acl.IMPOSSIBLE_VISIBILITY})

    def test_site_identity_is_not_a_browser_field(self):
        """v1 site identity is server/config state, not form input.

        Behavioral coverage lives in
        ``tests/test_frappe_gateway.py::test_scope_field_cannot_be_supplied_by_browser``
        and ``::test_current_site_is_canonical_not_public_hostname``; this
        pins the declared gateway form surface directly.
        """
        source = (APP / "api.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        allowed = None
        for node in tree.body:
            if (isinstance(node, ast.Assign)
                    and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == "ALLOWED_FORM_FIELDS"):
                allowed = ast.literal_eval(node.value.args[0])
        self.assertEqual(allowed, {"cmd", "question", "conversation_id"})
        self.assertNotIn("site", allowed)
        self.assertNotIn("user", allowed)
        self.assertNotIn("scope", allowed)


class U7DurableWorkflowTest(unittest.TestCase):
    """U7: idempotent replay, uncertain-outcome reconciliation, audit bounds."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nexmate-p3-3-")
        os.environ["NEXMATE_DURABLE_DIR"] = self.tmp
        os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"
        os.environ["NEXMATE_TEST_USER"] = "p3-3-user"
        os.environ["NEXMATE_TEST_SITE"] = "p3-3-site"
        os.environ.pop("NEXMATE_TEST_IS_MANAGER", None)
        proposals.clear_fallback()
        audit.clear_fallback()

    def tearDown(self):
        proposals.clear_fallback()
        audit.clear_fallback()
        shutil.rmtree(self.tmp, ignore_errors=True)
        os.environ.pop("NEXMATE_DURABLE_DIR", None)
        os.environ.pop("NEXMATE_TEST_IS_MANAGER", None)

    def make(self, key, payload="x", target="decision.py"):
        return proposals.create_proposal(
            operation="code_edit", target=target, payload=payload,
            diff_preview="d", reason="P3-3 evidence",
            preconditions={"idempotency_key": key})

    def test_persistent_key_replay_never_executes_twice(self):
        first = self.make("p3-3-replay")
        proposals.approve_proposal(first["proposal_id"])
        calls = []

        def executor(_proposal):
            calls.append(1)
            return "succeeded", {}

        done = proposals.execute_proposal(
            first["proposal_id"], executor_fn=executor)
        self.assertEqual(done["status"], "succeeded")
        self.assertEqual(len(calls), 1)
        stored = json.loads(
            (Path(self.tmp) / "durable_proposals"
             / f"{first['proposal_id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(
            stored["preconditions"]["idempotency_key"], "p3-3-replay")
        self.assertEqual(stored["status"], "succeeded")

        replay = self.make("p3-3-replay")
        self.assertEqual(replay["proposal_id"], first["proposal_id"])
        self.assertTrue(replay.get("idempotent_replay"))
        with self.assertRaises(proposals.ProposalError):
            proposals.execute_proposal(
                replay["proposal_id"], executor_fn=executor)
        self.assertEqual(len(calls), 1)
        with self.assertRaises(proposals.ConflictingProposal):
            self.make("p3-3-replay", payload="different")

    def test_uncertain_requires_confirmed_readback_then_no_duplicate(self):
        record = self.make("p3-3-uncertain")
        proposals.approve_proposal(record["proposal_id"])
        calls = []

        def executor(_proposal):
            calls.append(1)
            return "uncertain", {"reason": "timeout"}

        outcome = proposals.execute_proposal(
            record["proposal_id"], executor_fn=executor)
        self.assertEqual(outcome["status"], "uncertain")
        self.assertEqual(len(calls), 1)

        # A blind retry of the uncertain proposal is refused.
        with self.assertRaises(proposals.ProposalError):
            proposals.execute_proposal(
                record["proposal_id"], executor_fn=executor)
        self.assertEqual(len(calls), 1)

        # Caller-supplied success without read-back is not proof.
        with self.assertRaises(proposals.ProposalError) as missing:
            proposals.reconcile_proposal(
                record["proposal_id"], outcome="succeeded")
        self.assertEqual(missing.exception.category,
                         "reconciliation_requires_readback")
        # A read-back that does not confirm leaves it uncertain.
        with self.assertRaises(proposals.ProposalError) as unconfirmed:
            proposals.reconcile_proposal(
                record["proposal_id"], outcome="succeeded",
                read_back_fn=lambda _proposal: (False, {"exists": False}))
        self.assertEqual(unconfirmed.exception.category,
                         "readback_not_confirmed")
        self.assertEqual(
            proposals.get_proposal(record["proposal_id"])["status"],
            "uncertain")

        reconciled = proposals.reconcile_proposal(
            record["proposal_id"], outcome="succeeded",
            details={"source": "test read-back"},
            read_back_fn=lambda _proposal: (True, {"exists": True}))
        self.assertEqual(reconciled["status"], "reconciled")
        replay = self.make("p3-3-uncertain")
        self.assertEqual(replay["proposal_id"], record["proposal_id"])
        self.assertTrue(replay.get("idempotent_replay"))
        with self.assertRaises(proposals.ProposalError):
            proposals.execute_proposal(
                replay["proposal_id"], executor_fn=executor)
        self.assertEqual(len(calls), 1)

    def test_audit_is_append_only_redacted_and_scope_bounded(self):
        secret = "c" * 64
        correlation = "NM-P3-3-AUDIT"
        for request_id in ("req-1", "req-2"):
            audit.record_audit(
                correlation=correlation, request_id=request_id,
                action="tool_call", actor="p3-3-user", site="p3-3-site",
                target="decision.py", outcome="success",
                details={"token": "hunter2", "note": f"value {secret}"})
        entries = audit.query_by_correlation(
            correlation, actor="p3-3-user", site="p3-3-site")
        self.assertEqual(len(entries), 2)
        self.assertEqual({entry["request_id"] for entry in entries},
                         {"req-1", "req-2"})
        for entry in entries:
            self.assertTrue(entry["redacted"])
            self.assertEqual(entry["details"]["token"], "[REDACTED]")
            self.assertEqual(entry["details"]["note"], "[REDACTED]")
            self.assertNotIn(secret, json.dumps(entry))
        # Neither another actor nor another site can read the entries.
        self.assertEqual(audit.query_by_correlation(
            correlation, actor="other-user", site="p3-3-site"), [])
        self.assertEqual(audit.query_by_correlation(
            correlation, actor="p3-3-user", site="other-site"), [])
        # No ordinary update/delete API is exposed by the ledger module.
        for name in dir(audit):
            self.assertFalse(
                name.startswith(("update_", "delete_", "purge_")),
                f"audit module exposes mutation helper {name}")
        source = (APP / "audit.py").read_text(encoding="utf-8")
        self.assertNotIn("frappe.db.delete", source)
        self.assertNotIn("delete_doc", source)
        self.assertNotIn("set_value", source)


class U8PackagingPolicyTest(unittest.TestCase):
    """U8: v16/Python-3.12/SemVer-0.x metadata; pinned live image."""

    def test_pyproject_declares_python_and_frappe_bounds(self):
        data = tomllib.loads(
            (ROOT / "frappe_app" / "pyproject.toml").read_text(encoding="utf-8"))
        project = data["project"]
        self.assertEqual(project["requires-python"], ">=3.12")
        self.assertNotIn("<3.13", project["requires-python"])
        self.assertIn("version", project.get("dynamic", []))
        self.assertEqual(
            data["tool"]["bench"]["frappe-dependencies"]["frappe"],
            ">=16,<17")

    def test_version_is_semver_0x(self):
        self.assertRegex(__version__, r"^0\.\d+\.\d+$")
        self.assertTrue(__version__.startswith("0."))

    def test_apps_json_points_at_the_frappe_app_directory(self):
        data = json.loads((ROOT / "apps.json").read_text(encoding="utf-8"))
        self.assertEqual([app["directory"] for app in data["apps"]],
                         ["frappe_app"])

    def test_live_compose_pins_frappe_v16_33(self):
        text = (ROOT / "scripts" / "live" / "compose.yaml").read_text(
            encoding="utf-8")
        images = re.findall(r"^\s*image:\s*frappe/erpnext:(\S+)", text,
                            flags=re.MULTILINE)
        self.assertTrue(images)
        self.assertEqual(set(images), {"v16.33.0"})
        self.assertNotIn("frappe/erpnext:latest", text)

    def test_deploy_uses_the_normal_bench_migrate_path(self):
        text = (ROOT / "scripts" / "deploy-live.sh").read_text(
            encoding="utf-8")
        self.assertIn('bench --site "$SITE" migrate', text)


if __name__ == "__main__":
    unittest.main()
