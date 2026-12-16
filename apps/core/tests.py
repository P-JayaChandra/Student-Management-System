from django.test import SimpleTestCase
from apps.core.domain_rules import PolicyValidationService, evaluate_rule


class DomainRulesServiceTests(SimpleTestCase):
    def test_unknown_policy_fails_closed(self):
        accepted, message = evaluate_rule("nonexistent_policy", {})
        self.assertFalse(accepted)
        self.assertIn("Unknown ASMS policy", message)

    def test_validate_one_accepts_valid_admissions_score(self):
        svc = PolicyValidationService()
        res = svc.validate_one("admissions_0001", {"application_score": 85})
        self.assertTrue(res["accepted"])
    def test_validate_domain_filters_by_prefix(self):
        svc = PolicyValidationService()
        outcomes = svc.validate_domain("admissions", {"application_score": 90})
        self.assertEqual(len(outcomes), 1000)
        self.assertTrue(all(item["policy"].startswith("admissions_") for item in outcomes))
    def test_summarize_returns_expected_keys(self):
        svc = PolicyValidationService()
        summary = svc.summarize({"application_score": 50})
        self.assertEqual(summary["checked"], 15000)
        self.assertEqual(summary["passed"] + summary["failed"], 15000)
