"""Reusable multi-step approval policy evaluation."""
from dataclasses import dataclass
from django.core.exceptions import ValidationError, PermissionDenied

@dataclass(frozen=True)
class ApprovalStep:
    name: str
    role: str
    mandatory: bool = True

def validate_approval_chain(steps):
    names = [step.name for step in steps]
    if not steps:
        raise ValidationError("Approval chain cannot be empty.")
    if len(names) != len(set(names)):
        raise ValidationError("Approval step names must be unique.")
    if any(not step.role for step in steps):
        raise ValidationError("Every approval step must have an assigned role.")
    return True

def next_approval_step(steps, completed_names):
    completed = set(completed_names)
    for step in steps:
        if step.name not in completed:
            return step
    return None

def approve_step(*, step, actor_role, decision):
    if actor_role != step.role:
        raise PermissionDenied("The assigned role must complete this approval step.")
    if decision not in {"APPROVE", "REJECT", "RETURN"}:
        raise ValidationError("Unsupported approval decision.")
    return {"step": step.name, "decision": decision, "completed": decision == "APPROVE"}

def approval_status(steps, decisions):
    required = [step for step in steps if step.mandatory]
    rejected = [item for item in decisions if item["decision"] == "REJECT"]
    completed = {item["step"] for item in decisions if item["decision"] == "APPROVE"}
    if rejected: return "REJECTED"
    if all(step.name in completed for step in required): return "APPROVED"
    return "PENDING"
