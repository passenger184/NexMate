"""Phase 1 write policy: fail-closed allowlists, precedence and production gate.

Offline only. The policy module is loaded against a synthetic Frappe so every
decision is observable without a Bench, database or network.
"""

import os

os.environ["PYTHON_DOTENV_DISABLED"] = "1"
os.environ["NEXMATE_DURABLE_FALLBACK"] = "1"

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "frappe_app" / "erpnext_ai_copilot"
sys.path.insert(0, str(Path(__file__).resolve().parent))

import types  # noqa: E402

from write_fakes import (  # noqa: E402
    FakeDocTypeRule, FakeField, FakeFieldRule, FakeFrappe, FakeMeta,
    FakeSettings, FakeSettingsPackage, field_rows_for, load_module,
)


class WritePolicyTest(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        package = types.ModuleType("erpnext_ai_copilot")
        sys.modules["erpnext_ai_copilot"] = package
        self.limits = load_module(
            "erpnext_ai_copilot.policy_limits", APP / "policy_limits.py",
            self.frappe, package=package)
        self.erpnext_write = load_module(
            "erpnext_ai_copilot.erpnext_write", APP / "erpnext_write.py",
            self.frappe, package=package)
        self.policy = load_module(
            "erpnext_ai_copilot.write_policy", APP / "write_policy.py",
            self.frappe, package=package,
            siblings={"policy_limits": self.limits,
                      "erpnext_write": self.erpnext_write})

    # -- helpers ---------------------------------------------------------

    def decide(self, settings=None, conf=None, **overrides):
        policy = self.policy.load_policy(settings_doc=settings, conf=conf)
        request = {
            "action": "create", "doctype": "Customer", "docname": "",
            "fields": {"customer_name": "Acme"}, "actor": "test-user",
            "site": "test-site",
        }
        request.update(overrides)
        return policy, self.policy.decide_write(policy, **request)

    def staging(self, **kwargs):
        return FakeSettingsPackage.staging(**kwargs)

    def staging_conf(self, **extra):
        return {"nexmate_write_environment": "staging", **extra}

    # -- default deny ----------------------------------------------------

    def test_no_settings_is_policy_unavailable(self):
        policy, decision = self.decide(settings=None)
        self.assertIsNone(policy)
        self.assertEqual(decision.decision, "deny")
        self.assertEqual(decision.code, "policy_unavailable")
        self.assertEqual(decision.policy_version, self.policy.POLICY_VERSION)

    def test_default_settings_deny(self):
        settings = FakeSettings()  # kill switch off, read_only
        policy, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertIsNotNone(policy)
        self.assertEqual(decision.code, "writes_disabled")

    def test_empty_doctype_allowlist_denies(self):
        settings = FakeSettings(enabled=1, mode="ask")
        _, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertEqual(decision.decision, "deny")
        self.assertEqual(decision.code, "doctype_not_allowed")

    def test_empty_field_allowlist_denies(self):
        rule = FakeDocTypeRule("Customer", allow_create=1)
        settings = FakeSettings(enabled=1, mode="ask", doctype_rules=[rule])
        _, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertEqual(decision.code, "field_not_allowed")

    def test_allowlisted_staging_call_is_ask_not_allow(self):
        _, decision = self.decide(settings=self.staging(), conf=self.staging_conf())
        self.assertEqual((decision.decision, decision.code), ("ask", "ask"))
        self.assertEqual(decision.rule_id, "Customer:create")

    def test_protected_only_allowlist_is_not_actionable(self):
        self.frappe.add_meta("Customer", [
            FakeField("customer_name"), FakeField("status")])
        policy, _ = self.decide(
            settings=self.staging(create_fields=("status",),
                                  update_fields=("status",)),
            conf=self.staging_conf())
        self.assertFalse(policy.has_actionable_rule())

    def test_update_only_set_once_field_is_not_actionable(self):
        self.frappe.add_meta("Customer", [
            FakeField("legal_name", set_only_once=1)])
        policy, _ = self.decide(
            settings=self.staging(create_fields=(), update_fields=("legal_name",),
                                  allow_create=False, allow_update=True),
            conf=self.staging_conf())
        self.assertFalse(policy.has_actionable_rule())

    def test_actionable_allowlist_is_reported(self):
        self.frappe.add_meta("Customer", [
            FakeField("customer_name"), FakeField("status")])
        policy, _ = self.decide(settings=self.staging(), conf=self.staging_conf())
        self.assertTrue(policy.has_actionable_rule())

    def test_read_only_mode_denies(self):
        settings = self.staging(mode="read_only")
        _, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertEqual(decision.code, "mode_not_ask")

    def test_unknown_mode_denies(self):
        settings = self.staging(mode="automatic")
        _, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertEqual(decision.code, "mode_not_ask")

    def test_allow_is_unreachable(self):
        policy, decision = self.decide(settings=self.staging(), conf=self.staging_conf())
        self.assertNotEqual(decision.decision, "allow")
        self.assertEqual(policy.auto_approve_cap, 0)

    # -- production gate -------------------------------------------------

    def test_missing_environment_is_production(self):
        _, decision = self.decide(settings=self.staging(), conf={})
        self.assertEqual(decision.code, "production_write_denied")

    def test_unknown_environment_is_production(self):
        _, decision = self.decide(
            settings=self.staging(), conf={"nexmate_write_environment": "qa-ish"})
        self.assertEqual(decision.code, "production_write_denied")

    def test_environment_must_be_the_exact_string_staging(self):
        for value in (" staging ", "STAGING", "staging\n", "staging "):
            with self.subTest(value=value):
                _, decision = self.decide(
                    settings=self.staging(),
                    conf={"nexmate_write_environment": value})
                self.assertEqual(decision.code, "production_write_denied")

    def test_malformed_enabled_doctype_rule_denies(self):
        rule = FakeDocTypeRule(
            "", allow_create=1,
            write_fields=[FakeFieldRule("customer_name", allow_create=1)])
        settings = FakeSettings(enabled=1, mode="ask", doctype_rules=[rule])
        policy = self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf())
        self.assertIsNone(policy)
        _, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertEqual(decision.code, "policy_unavailable")

    def test_unreadable_write_bound_denies_policy(self):
        class UnreadableSettings(FakeSettings):
            @property
            def max_write_fields(self):
                raise RuntimeError("unreadable bound")

        rule = FakeDocTypeRule(
            "Customer", allow_create=1,
            write_fields=[FakeFieldRule("customer_name", allow_create=1)])
        settings = UnreadableSettings(
            enabled=1, mode="ask", doctype_rules=[rule])
        self.assertIsNone(self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf()))

    def test_field_rule_for_unlisted_doctype_denies_policy(self):
        orphan = FakeFieldRule("customer_name", allow_create=1,
                               target_doctype="Ghost")
        settings = FakeSettings(
            enabled=1, mode="ask",
            doctype_rules=[FakeDocTypeRule("Customer", allow_create=1)],
            field_rules=[orphan])
        self.assertIsNone(self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf()))

    def test_duplicate_enabled_doctype_rules_deny(self):
        field = FakeFieldRule("customer_name", allow_create=1)
        rules = [
            FakeDocTypeRule("Customer", allow_create=1, write_fields=[field]),
            FakeDocTypeRule("Customer", allow_create=1, write_fields=[field]),
        ]
        settings = FakeSettings(enabled=1, mode="ask", doctype_rules=rules)
        self.assertIsNone(self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf()))

    def test_malformed_or_out_of_range_write_bounds_deny(self):
        for values in (
            {"max_write_fields": 1000},
            {"max_write_bytes": "many"},
            {"business_write_ttl_minutes": 0},
            {"business_write_ttl_minutes": True},
        ):
            with self.subTest(values=values):
                settings = self.staging(**values)
                self.assertIsNone(self.policy.load_policy(
                    settings_doc=settings, conf=self.staging_conf()))
                _, decision = self.decide(
                    settings=settings, conf=self.staging_conf())
                self.assertEqual(decision.code, "policy_unavailable")

    def test_duplicate_or_missing_enabled_field_rows_deny(self):
        for fields in (
            [FakeFieldRule("customer_name", allow_create=1),
             FakeFieldRule("customer_name", allow_create=1)],
            [FakeFieldRule("", allow_create=1)],
        ):
            with self.subTest(fields=len(fields)):
                rule = FakeDocTypeRule(
                    "Customer", allow_create=1, write_fields=fields)
                settings = FakeSettings(
                    enabled=1, mode="ask", doctype_rules=[rule])
                self.assertIsNone(self.policy.load_policy(
                    settings_doc=settings, conf=self.staging_conf()))

    def test_settings_cannot_enable_production(self):
        settings = self.staging()
        _, decision = self.decide(
            settings=settings,
            conf={"nexmate_write_environment": "production"})
        self.assertEqual(decision.code, "production_write_denied")

    def test_production_approval_flag_alone_is_denied_in_phase1(self):
        _, decision = self.decide(
            settings=self.staging(),
            conf={"nexmate_write_environment": "production",
                  "nexmate_production_writes_approved": True})
        self.assertEqual(decision.code, "production_write_denied")

    def test_staging_gate_does_not_require_approval_flag(self):
        policy, decision = self.decide(settings=self.staging(), conf=self.staging_conf())
        self.assertTrue(policy.is_staging)
        self.assertFalse(policy.production_approved)
        self.assertEqual(decision.decision, "ask")

    def test_approval_flag_is_read_strictly(self):
        for value in ("true", 1, "yes", None):
            with self.subTest(value=value):
                policy = self.policy.load_policy(
                    settings_doc=self.staging(), conf=self.staging_conf(
                        nexmate_production_writes_approved=value))
                self.assertFalse(policy.production_approved)

    # -- action/field flags and precedence -------------------------------

    def test_action_flag_gates_each_action(self):
        policy = self.policy.load_policy(
            settings_doc=self.staging(allow_update=False), conf=self.staging_conf())
        create = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields={"customer_name": "Acme"}, actor="test-user", site="test-site")
        update = self.policy.decide_write(
            policy, action="update", doctype="Customer", docname="CUST-1",
            fields={"customer_name": "Acme"}, actor="test-user", site="test-site")
        self.assertEqual(create.decision, "ask")
        self.assertEqual(update.code, "doctype_not_allowed")

    def test_field_flag_gates_each_action(self):
        settings = self.staging(create_fields=("customer_name",),
                                update_fields=("customer_type",))
        policy = self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf())
        create = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields={"customer_type": "Company"}, actor="test-user", site="test-site")
        update = self.policy.decide_write(
            policy, action="update", doctype="Customer", docname="CUST-1",
            fields={"customer_name": "Acme"}, actor="test-user", site="test-site")
        self.assertEqual(create.code, "field_not_allowed")
        self.assertEqual(update.code, "field_not_allowed")

    def test_disabled_rows_are_ignored(self):
        rule = FakeDocTypeRule(
            "Customer", allow_create=1, enabled=0,
            write_fields=[FakeFieldRule("customer_name", allow_create=1)])
        settings = FakeSettings(enabled=1, mode="ask", doctype_rules=[rule])
        _, decision = self.decide(settings=settings, conf=self.staging_conf())
        self.assertEqual(decision.code, "doctype_not_allowed")

    def test_one_denied_field_denies_the_proposal(self):
        settings = self.staging(extra_fields=("customer_type",),
                                create_fields=("customer_name",))
        policy = self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf())
        decision = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields={"customer_name": "Acme", "customer_type": "Company"},
            actor="test-user", site="test-site")
        self.assertEqual(decision.decision, "deny")
        self.assertEqual(decision.code, "field_not_allowed")

    def test_protected_field_is_not_a_policy_decision(self):
        # The unconditional protected-field policy lives in the executor. The
        # policy module must not claim a protected value is writable, but it
        # also must not silently admit it as `ask`.
        settings = self.staging(
            create_fields=("customer_name", "customer_type", "status"))
        policy = self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf())
        decision = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields={"status": "Active"}, actor="test-user", site="test-site")
        # The policy is allowlist-only: it says ask for an enabled field. The
        # executor remains the hard denial. This assertion pins the layering.
        self.assertEqual(decision.decision, "ask")

    # -- target/identity/bounds ------------------------------------------

    def test_invalid_action_and_target_shapes(self):
        policy = self.policy.load_policy(
            settings_doc=self.staging(), conf=self.staging_conf())
        cases = [
            dict(action="delete", doctype="Customer", docname="", fields={"customer_name": "A"}),
            dict(action="create", doctype="Customer", docname="CUST-1", fields={"customer_name": "A"}),
            dict(action="update", doctype="Customer", docname="", fields={"customer_name": "A"}),
            dict(action="create", doctype="", docname="", fields={"customer_name": "A"}),
            dict(action="create", doctype="Customer", docname="", fields={}),
        ]
        for case in cases:
            with self.subTest(case=case):
                decision = self.policy.decide_write(
                    policy, actor="test-user", site="test-site", **case)
                self.assertEqual(decision.decision, "deny")
                self.assertIn(decision.code, {
                    "unsupported_action", "invalid_target", "doctype_not_allowed",
                    "no_fields"})

    def test_missing_identity_denies(self):
        policy = self.policy.load_policy(
            settings_doc=self.staging(), conf=self.staging_conf())
        for actor, site in (("", "test-site"), ("test-user", " "), (
                "test-user", None), ("Guest", "test-site")):
            with self.subTest(actor=actor, site=site):
                decision = self.policy.decide_write(
                    policy, action="create", doctype="Customer", docname="",
                    fields={"customer_name": "A"}, actor=actor, site=site)
                self.assertEqual(decision.code, "identity_required")

    def test_field_count_and_byte_bounds(self):
        settings = self.staging(max_write_fields=1)
        policy = self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf())
        decision = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields={"customer_name": "A", "customer_type": "Company"},
            actor="test-user", site="test-site")
        self.assertEqual(decision.code, "payload_bounds_exceeded")

        settings = self.staging(max_write_bytes=4096)
        policy = self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf())
        decision = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields={"customer_name": "x" * 5000},
            actor="test-user", site="test-site")
        self.assertEqual(decision.code, "payload_bounds_exceeded")

    def test_write_bounds_above_ceiling_deny_policy(self):
        settings = self.staging(max_write_fields=10_000, max_write_bytes=10 ** 9)
        self.assertIsNone(self.policy.load_policy(
            settings_doc=settings, conf=self.staging_conf()))

    def test_auto_approve_cap_has_no_effect(self):
        settings = self.staging(business_write_auto_approve_cap=10)
        policy, decision = self.decide(
            settings=settings, conf=self.staging_conf())
        self.assertEqual(policy.auto_approve_cap, 0)
        self.assertEqual(decision.decision, "ask")

    # -- fail-closed evaluation ------------------------------------------

    def test_unreadable_settings_are_policy_unavailable(self):
        class Broken(FakeSettings):
            def get(self, key, default=None):
                raise RuntimeError("store down")

        policy, decision = self.decide(settings=Broken(), conf=self.staging_conf())
        self.assertIsNone(policy)
        self.assertEqual(decision.code, "policy_unavailable")

    def test_evaluation_exception_denies(self):
        policy = self.policy.load_policy(
            settings_doc=self.staging(), conf=self.staging_conf())
        class BadFields(dict):
            def __len__(self):
                raise RuntimeError("boom")

        decision = self.policy.decide_write(
            policy, action="create", doctype="Customer", docname="",
            fields=BadFields(), actor="test-user", site="test-site")
        self.assertEqual(decision.decision, "deny")
        self.assertEqual(decision.code, "policy_error")

    # -- versioning and snapshot -----------------------------------------

    def test_policy_version_is_pinned(self):
        self.assertEqual(self.policy.POLICY_VERSION, "2026-11-29.1")

    def test_snapshot_hash_is_deterministic_and_config_bound(self):
        one = self.policy.load_policy(settings_doc=self.staging(), conf=self.staging_conf())
        two = self.policy.load_policy(settings_doc=self.staging(), conf=self.staging_conf())
        three = self.policy.load_policy(
            settings_doc=self.staging(mode="ask", max_write_fields=60),
            conf=self.staging_conf())
        self.assertEqual(one.snapshot_hash, two.snapshot_hash)
        self.assertNotEqual(one.snapshot_hash, three.snapshot_hash)
        snapshot = self.policy.policy_snapshot(one)
        self.assertEqual(snapshot["policy_version"], self.policy.POLICY_VERSION)
        self.assertEqual(snapshot["schema_version"], 1)
        self.assertEqual(snapshot["auto_approve_cap"], 0)
        self.assertNotIn("nexmate_write_environment", snapshot)
        self.assertNotIn("production_approved", snapshot)
        # The reserved future flag has no Phase 1 policy effect, so it must not
        # invalidate an approved staging proposal by changing the snapshot.
        flagged = self.policy.load_policy(
            settings_doc=self.staging(), conf=self.staging_conf(
                nexmate_production_writes_approved=True))
        self.assertEqual(one.snapshot_hash, flagged.snapshot_hash)

    # -- save-time configuration validation ------------------------------

    def test_rule_config_validation(self):
        meta = FakeMeta("Customer", [
            FakeField("customer_name"),
            FakeField("items", fieldtype="Table"),
        ])
        thrown = []

        def get_meta(name):
            if name != "Customer":
                raise Exception("missing")
            return meta

        rows = [FakeDocTypeRule("Customer", write_fields=[
            FakeFieldRule("customer_name"),
            FakeFieldRule("customer_name"),
        ])]
        self.policy.validate_rule_config(
            rows, field_rows_for(rows), get_meta, thrown.append)
        self.assertTrue(any("Duplicate write field" in message for message in thrown))

        thrown.clear()
        rows = [FakeDocTypeRule("Customer", write_fields=[FakeFieldRule("items")])]
        self.policy.validate_rule_config(
            rows, field_rows_for(rows), get_meta, thrown.append)
        self.assertTrue(any("Child-table" in message for message in thrown))

        thrown.clear()
        rows = [FakeDocTypeRule("Customer", write_fields=[FakeFieldRule("missing")])]
        self.policy.validate_rule_config(
            rows, field_rows_for(rows), get_meta, thrown.append)
        self.assertTrue(any("not a field" in message for message in thrown))

        thrown.clear()
        rows = [FakeDocTypeRule("Ghost")]
        self.policy.validate_rule_config(
            rows, field_rows_for(rows), get_meta, thrown.append)
        self.assertTrue(any("not a resolvable" in message for message in thrown))

        thrown.clear()
        rows = [FakeDocTypeRule("Customer", write_fields=[
            FakeFieldRule("customer_name", target_doctype="Ghost")])]
        self.policy.validate_rule_config(
            rows, field_rows_for(rows), get_meta, thrown.append)
        self.assertTrue(any("unlisted DocType" in message for message in thrown))


if __name__ == "__main__":
    unittest.main()
