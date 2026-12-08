"""Unit tests for developer/employee intent routing (rag/intent.py).

Run: /home/nexmate/.venvs/erpnext-ai-cuda/bin/python -m unittest \
        tests.test_intent -v

Also measures routing accuracy on the FROZEN golden set by category
(developer items should route developer, ERPNext how-tos employee) and
reports it; the golden set is read only and the lexicon is NOT tuned on it
(Phase 4 deliverable: report, do not tune).
"""

import json
import unittest
from pathlib import Path

from rag import intent

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLDEN_SET = REPO_ROOT / "evaluation" / "golden_set.json"

# Category -> expected intent for the routing-accuracy measurement.
EXPECTED_INTENT_BY_CATEGORY = {
    "developer": "developer",
    "erpnext_howto": "employee",
}


class LexiconTest(unittest.TestCase):
    def test_lexicons_are_disjoint(self) -> None:
        self.assertEqual(
            set(intent.DEVELOPER_LEXICON) & set(intent.EMPLOYEE_LEXICON),
            set())

    def test_developer_questions_route_developer(self) -> None:
        for question in (
            "How do I add a hook for validate on Sales Invoice?",
            "How do I override a controller method in a custom app?",
            "Which bench command runs migrate?",
            "How do I write a whitelisted API endpoint?",
            "How do I use Jinja in a print format?",
            "How do I query with frappe.db.sql?",
            "How do I add a child table field to a DocType?",
            "How do I call a server script from a client script?",
            "How do I create a fixture?",
            "How do I debug a Python traceback?",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent.classify_intent(question),
                                 "developer")

    def test_employee_questions_route_employee(self) -> None:
        for question in (
            "How do I create a Sales Invoice?",
            "How do I record a payment against an invoice?",
            "How do I transfer stock between warehouses?",
            "How do I create a Purchase Order?",
            "How do I apply for leave?",
            "How do I run payroll?",
            "How do I mark attendance?",
            "How do I submit an expense claim?",
            "How do I set up a POS profile?",
            "How do I add a customer?",
        ):
            with self.subTest(question=question):
                self.assertEqual(intent.classify_intent(question),
                                 "employee")

    def test_ambiguity_and_no_match_default_to_employee(self) -> None:
        # One weight-2 developer term vs two employee nouns: a tie, and the
        # least-privileged audience wins.
        tie = intent.classify_intent_detail(
            "How do I use the API for customers and suppliers?")
        self.assertEqual(tie.developer_score, tie.employee_score)
        self.assertEqual(tie.intent, "employee")
        # No lexicon evidence at all: also employee.
        self.assertEqual(
            intent.classify_intent("What is the capital of France?"),
            "employee")
        self.assertEqual(
            intent.classify_intent_detail(
                "What is the capital of France?").matched_terms, ())

    def test_matched_terms_are_exposed_deterministically(self) -> None:
        detail = intent.classify_intent_detail(
            "How do I override the controller for a DocType?")
        self.assertEqual(detail.intent, "developer")
        self.assertEqual(detail.matched_terms,
                         ("controller", "doctype", "override"))
        self.assertEqual(detail, intent.classify_intent_detail(
            "How do I override the controller for a DocType?"))

    def test_whole_words_only(self) -> None:
        # "classification" must not match the "class" term.
        detail = intent.classify_intent_detail("classification of records")
        self.assertEqual(detail.matched_terms, ())

    def test_empty_question_is_rejected(self) -> None:
        for value in ("", "   ", None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    intent.classify_intent(value)

    def test_audience_filter(self) -> None:
        self.assertEqual(intent.audience_filter("developer"),
                         ("developer", "both"))
        self.assertEqual(intent.audience_filter("employee"),
                         ("employee", "both"))
        with self.assertRaises(ValueError):
            intent.audience_filter("admin")


class GoldenSetRoutingAccuracyTest(unittest.TestCase):
    """Measure and report; never assert the result into a tuning target."""

    def test_routing_accuracy_by_category(self) -> None:
        payload = json.loads(GOLDEN_SET.read_text(encoding="utf-8"))
        items = payload["items"]
        stats: dict[str, list[int]] = {}
        misrouted = []
        for item in items:
            category = item.get("category")
            expected = EXPECTED_INTENT_BY_CATEGORY.get(category)
            if expected is None:
                continue
            actual = intent.classify_intent(item["question"])
            ok, total = stats.get(category, [0, 0])
            stats[category] = [ok + (actual == expected), total + 1]
            if actual != expected:
                misrouted.append((item["id"], category, expected, actual))

        self.assertEqual(set(stats), set(EXPECTED_INTENT_BY_CATEGORY))
        for category in sorted(stats):
            ok, total = stats[category]
            accuracy = ok / total
            print(f"\n[routing] {category}: {ok}/{total} = {accuracy:.4f}")
            # Chance floor only: the measurement is reported, not tuned to.
            self.assertGreaterEqual(accuracy, 0.5,
                                    f"{category} routing below chance")
        print(f"[routing] misrouted items: {len(misrouted)}")
        for item_id, category, expected, actual in misrouted:
            print(f"[routing]   {category} {item_id}: "
                  f"expected {expected}, got {actual}")


if __name__ == "__main__":
    unittest.main()
