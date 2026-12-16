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
