"""Real-Frappe lifecycle checks for the normalized write proposal path.

These are **integration** checks, not part of the offline suite. They are
skipped unless the operator explicitly opts in, because they create users,
proposals, audit rows and business documents in one disposable site.

Environment requirements
------------------------
* A disposable Frappe v16 site with this app installed and migrated.
* The site must already be configured for the staging write gate::

      # site_config.json
      "nexmate_write_environment": "staging"

      # NexMate Settings
      enable_business_writes = 1
      business_write_mode = "ask"
      # A NexMate Write DocType Rule for Customer:
      #   target_doctype=Customer, allow_create=1, enabled=1
      #   write_fields: customer_name allow_create=1 allow_update=1 enabled=1
      #                  customer_type allow_create=1 allow_update=1 enabled=1

  The suite refuses (skips) rather than reconfiguring a site it does not own.
* Run from the Bench root with the Bench virtualenv, for example::

      NEXMATE_LIVE_FRAPPE=1 \
      NEXMATE_LIVE_SITE=<disposable-site> \
      ./env/bin/python -m unittest \
        erpnext_ai_copilot.tests.test_live_write_lifecycle

  ``NEXMATE_LIVE_SITES_PATH`` overrides the ``sites`` directory if needed.
* Do not point this at production or a shared staging site. The suite creates
  and deletes only fixtures prefixed ``nexmate.it.`` and a Customer whose name
  starts with ``NexMate IT``.

What is proven here
-------------------
Owner/site binding, role and DocType permission denial, request rollback after
a post-write failure, audit failure rollback, idempotent replay, real
concurrent execution of one proposal, target-lock serialization of two
proposals, uncertain-outcome reconciliation and audit append-only enforcement.
"""

from __future__ import annotations

import os
import threading
import unittest

LIVE = os.environ.get("NEXMATE_LIVE_FRAPPE") == "1"
SITE = os.environ.get("NEXMATE_LIVE_SITE", "")
SITES_PATH = os.environ.get("NEXMATE_LIVE_SITES_PATH", "sites")
PREFIX = "nexmate.it."
CUSTOMER_PREFIX = "NexMate IT "


@unittest.skipUnless(
    LIVE and bool(SITE),
    "requires NEXMATE_LIVE_FRAPPE=1 and NEXMATE_LIVE_SITE on a disposable site",
)
class LiveWriteLifecycleTest(unittest.TestCase):
    """Runs against a real, disposable, pre-configured Frappe site."""

    @classmethod
    def setUpClass(cls):
        import frappe

        cls.frappe = frappe
        frappe.init(site=SITE, sites_path=SITES_PATH)
        frappe.connect()
        cls.previous_user = frappe.session.user
        frappe.set_user("Administrator")
        cls.owner = PREFIX + "owner@example.invalid"
        cls.other = PREFIX + "other@example.invalid"
        cls._ensure_user(cls.owner, roles=("System Manager",))
        cls._ensure_user(cls.other, roles=())
        cls._clean_fixtures()

    @classmethod
    def tearDownClass(cls):
        cls._clean_fixtures()
        cls.frappe.set_user(cls.previous_user or "Administrator")
        cls.frappe.db.close()
        cls.frappe.destroy()

    # -- fixture helpers -------------------------------------------------

    @classmethod
    def _ensure_user(cls, email: str, roles=()) -> None:
        frappe = cls.frappe
        if not frappe.db.exists("User", email):
            frappe.get_doc({
                "doctype": "User",
                "email": email,
                "first_name": email.split("@")[0],
                "send_welcome_email": 0,
                "enabled": 1,
            }).insert(ignore_permissions=True)
        if roles:
            user = frappe.get_doc("User", email)
            user.add_roles(*roles)

    @classmethod
    def _clean_fixtures(cls) -> None:
        frappe = cls.frappe
        emails = [PREFIX + "owner@example.invalid", PREFIX + "other@example.invalid"]
        frappe.db.delete("NexMate Audit Entry", {"actor": ["in", emails]})
        frappe.db.delete("NexMate Tool Proposal", {"actor": ["in", emails]})
        frappe.db.delete("Customer", {"customer_name": ["like", CUSTOMER_PREFIX + "%"]})
        for email in emails:
            if frappe.db.exists("User", email):
                frappe.delete_doc("User", email, force=True, ignore_permissions=True)
        frappe.db.commit()

    def setUp(self):
        # The suite must not reconfigure an unknown site. If the staging policy
        # is absent, skip with an explicit message instead of mutating config.
        from .. import write_policy

        policy = write_policy.load_policy()
        if policy is None or not write_policy.environment_is_staging():
            self.skipTest(
                "site is not pre-configured for the staging write gate "
                "(nexmate_write_environment=staging + NexMate Settings rules)")
        rule = policy.rule_for("Customer")
        if rule is None or not rule.enabled or not rule.permits_action("create"):
            self.skipTest("NexMate Settings has no enabled Customer create rule")

    def tearDown(self):
        self.frappe.set_user("Administrator")
        self.frappe.db.rollback()
        self._clean_fixtures()

    def _proposal(self, *, actor=None, fields=None, action="create",
                  docname=None, reason="Live integration proposal"):
        from .. import proposals

        actor = actor or self.owner
        fields = fields or {"customer_name": CUSTOMER_PREFIX + "Acme"}
        return proposals.create_write_proposal(
            action=action, doctype="Customer", docname=docname, fields=fields,
            reason=reason, actor=actor, site=self.frappe.local.site,
        )

    def _approved(self, **kwargs):
        from .. import proposals

        record = self._proposal(**kwargs)
        proposals.decide_write_proposal(
            record["proposal_id"], "approve",
            actor=record["actor"], site=self.frappe.local.site)
        return record

    def _customer_count(self, name: str) -> int:
        return int(self.frappe.db.count("Customer", {"customer_name": name}) or 0)

    def _worker(self, pid: str, actor: str, results: list, barrier=None):
        def run():
            import frappe

            frappe.init(site=SITE, sites_path=SITES_PATH)
            frappe.connect()
            try:
                frappe.set_user(actor)
                if barrier is not None:
                    barrier.wait(timeout=20)
                from .. import proposals
                results.append(proposals.execute_write_proposal(
                    pid, actor=actor, site=frappe.local.site))
                frappe.db.commit()
            except Exception as exc:  # recorded and asserted by the caller
                frappe.db.rollback()
                results.append(exc)
            finally:
                frappe.db.close()
                frappe.destroy()

        return run

    # -- tests -----------------------------------------------------------

    def test_owner_and_site_binding_on_read_and_decision(self):
        from .. import proposals

        record = self._proposal()
        self.frappe.set_user(self.other)
        with self.assertRaises(proposals.NotOwnedProposal):
            proposals.get_write_proposal(
                record["proposal_id"], actor=self.other,
                site=self.frappe.local.site)
        with self.assertRaises(proposals.NotOwnedProposal):
            proposals.decide_write_proposal(
                record["proposal_id"], "approve", actor=self.other,
                site=self.frappe.local.site)

    def test_permission_is_enforced_before_a_write(self):
        from .. import erpnext_write, proposals

        self.frappe.set_user(self.other)
        with self.assertRaises(erpnext_write.WriteRefusal) as caught:
            proposals.create_write_proposal(
                action="create", doctype="Customer", fields={
                    "customer_name": CUSTOMER_PREFIX + "ShouldNotExist"},
                reason="permission denial probe", actor=self.other,
                site=self.frappe.local.site)
        self.assertEqual(caught.exception.code, "permission_denied")
        self.assertEqual(
            self._customer_count(CUSTOMER_PREFIX + "ShouldNotExist"), 0)

    def test_audit_failure_rolls_back_proposal_creation(self):
        from unittest import mock

        from .. import proposals

        before = int(self.frappe.db.count("NexMate Tool Proposal") or 0)
        with mock.patch.object(
                proposals, "_record_audit_required",
                side_effect=RuntimeError("audit unavailable")):
            with self.assertRaises(proposals.ProposalError):
                self._proposal(reason="Audit failure rollback probe")
        self.frappe.db.rollback()
        self.assertEqual(
            int(self.frappe.db.count("NexMate Tool Proposal") or 0), before)

    def test_post_write_failure_rolls_back_the_document(self):
        from .. import erpnext_write, proposals

        record = self._approved()
        # The approved proposal must survive the failed execution transaction
        # so the post-rollback read-back can assert its real state.
        self.frappe.db.commit()
        name = CUSTOMER_PREFIX + "Rollback"

        def failing_executor(_record):
            self.frappe.get_doc({
                "doctype": "Customer",
                "customer_name": name,
            }).insert()
            return erpnext_write.WriteOutcome(status="rollback_required")

        with self.assertRaises(proposals.ProposalError) as caught:
            proposals.execute_write_proposal(
                record["proposal_id"], actor=record["actor"],
                site=self.frappe.local.site, executor=failing_executor)
        self.assertEqual(getattr(caught.exception, "category", ""), "rollback_required")
        self.frappe.db.rollback()
        self.assertEqual(self._customer_count(name), 0)
        refreshed = proposals.get_write_proposal(
            record["proposal_id"], actor=record["actor"],
            site=self.frappe.local.site)
        self.assertNotEqual(refreshed["status"], "succeeded")

    def test_idempotent_replay_does_not_write_twice(self):
        from .. import proposals

        record = self._approved(
            fields={"customer_name": CUSTOMER_PREFIX + "Once"})
        first = proposals.execute_write_proposal(
            record["proposal_id"], actor=record["actor"],
            site=self.frappe.local.site)
        self.frappe.db.commit()
        second = proposals.execute_write_proposal(
            record["proposal_id"], actor=record["actor"],
            site=self.frappe.local.site)
        self.assertEqual(first["status"], "succeeded")
        self.assertEqual(second["status"], "succeeded")
        self.assertEqual(self._customer_count(CUSTOMER_PREFIX + "Once"), 1)

    def test_concurrent_execution_of_one_proposal_has_one_winner(self):
        from .. import proposals

        record = self._approved(
            fields={"customer_name": CUSTOMER_PREFIX + "Concurrent"})
        # Worker threads open their own connections; the fixture must be
        # committed or they cannot see the approved proposal.
        self.frappe.db.commit()
        barrier = threading.Barrier(2)
        results: list[object] = []
        threads = [
            threading.Thread(target=self._worker(
                record["proposal_id"], record["actor"], results, barrier))
            for _ in range(2)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=90)
        self.assertEqual(len(results), 2, results)
        self.assertFalse(any(thread.is_alive() for thread in threads), results)
        # Idempotent replay deliberately returns the recorded success to a
        # second caller, so both responses may be "succeeded" while only one
        # write occurs. Only one execution attempt may be audited.
        self.assertTrue(
            all(isinstance(r, dict) and r.get("status") == "succeeded"
                for r in results), results)
        self.assertEqual(
            self._customer_count(CUSTOMER_PREFIX + "Concurrent"), 1)
        attempts = int(self.frappe.db.count(
            "NexMate Audit Entry",
            {"request_id": record["proposal_id"], "action": "execution_attempt"}) or 0)
        self.assertEqual(attempts, 1, results)

    def test_target_lock_serializes_two_proposals(self):
        """Two updates of one target: one wins, the other is refused stale or conflicting."""
        name = CUSTOMER_PREFIX + "Locked"
        target = self.frappe.get_doc({
            "doctype": "Customer", "customer_name": name,
        }).insert()
        self.frappe.db.commit()
        first = self._approved(
            action="update", docname=target.name,
            fields={"customer_name": name + " A"})
        second = self._approved(
            action="update", docname=target.name,
            fields={"customer_name": name + " B"})
        self.frappe.db.commit()
        barrier = threading.Barrier(2)
        results: list[object] = []
        threads = [
            threading.Thread(target=self._worker(
                record["proposal_id"], self.owner, results, barrier))
            for record in (first, second)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=90)
        self.assertEqual(len(results), 2, results)
        self.assertFalse(any(thread.is_alive() for thread in threads), results)
        statuses = [r.get("status") if isinstance(r, dict) else type(r).__name__
                    for r in results]
        self.assertIn("succeeded", statuses, results)
        self.assertIn("denied", statuses, results)
        self.assertEqual(int(self.frappe.db.count("Customer", {"name": target.name})), 1)

    def test_uncertain_requires_explicit_reconciliation(self):
        from .. import erpnext_write, proposals

        record = self._approved(
            fields={"customer_name": CUSTOMER_PREFIX + "Uncertain"})
        result = proposals.execute_write_proposal(
            record["proposal_id"], actor=record["actor"],
            site=self.frappe.local.site,
            executor=lambda _r: erpnext_write.WriteOutcome(status="uncertain"))
        self.assertEqual(result["status"], "uncertain")
        with self.assertRaises(proposals.ProposalError) as caught:
            proposals.execute_write_proposal(
                record["proposal_id"], actor=record["actor"],
                site=self.frappe.local.site)
        self.assertEqual(getattr(caught.exception, "category", ""), "uncertain_outcome")
        reconciled = proposals.reconcile_proposal(
            record["proposal_id"], outcome="failed",
            details={"evidence": "live integration check"})
        self.assertEqual(reconciled["status"], "failed")

    def test_audit_entries_are_append_only(self):
        from .. import proposals

        record = self._approved()
        proposals.execute_write_proposal(
            record["proposal_id"], actor=record["actor"],
            site=self.frappe.local.site)
        entry = self.frappe.get_all(
            "NexMate Audit Entry", filters={"actor": self.owner},
            pluck="name", limit=1)
        self.assertTrue(entry, "expected at least one audit entry")
        with self.assertRaises(Exception):
            self.frappe.delete_doc(
                "NexMate Audit Entry", entry[0], ignore_permissions=True)
        self.frappe.db.rollback()


if __name__ == "__main__":
    unittest.main()
