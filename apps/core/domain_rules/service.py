"""Application service for applying ASMS policy checks to submitted records."""
from __future__ import annotations
from typing import Any
from .registry import RULES, evaluate_rule, evaluate_all

class PolicyValidationService:
    """Run policy checks and build actionable validation summaries."""

    def validate_one(self, policy_name: str, payload: dict[str, Any]) -> dict[str, Any]:
        accepted, message = evaluate_rule(policy_name, payload)
        return {"policy": policy_name, "accepted": accepted, "message": message}

    def validate_domain(self, domain: str, payload: dict[str, Any]) -> list[dict[str, Any]]:
        prefix = domain.strip().lower() + "_"
        outcomes = []
        for name in RULES:
            if name.startswith(prefix):
                accepted, message = evaluate_rule(name, payload)
                outcomes.append({"policy": name, "accepted": accepted, "message": message})
        return outcomes

    def summarize(self, payload: dict[str, Any]) -> dict[str, Any]:
        outcomes = evaluate_all(payload)
        passed = sum(1 for accepted, _ in outcomes.values() if accepted)
        failed = len(outcomes) - passed
        return {
            "checked": len(outcomes),
            "passed": passed,
            "failed": failed,
            "success_rate": round((passed / len(outcomes)) * 100, 2) if outcomes else 0.0,
            "failures": [
                {"policy": name, "message": message}
                for name, (accepted, message) in outcomes.items() if not accepted
            ],
        }
