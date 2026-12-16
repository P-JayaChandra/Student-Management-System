"""Small explicit state-machine helpers for approvals and academic workflows."""
from dataclasses import dataclass
from django.core.exceptions import ValidationError, PermissionDenied

@dataclass(frozen=True)
class Transition:
    source: str
    target: str
    required_role: str | None = None

class StateMachine:
    def __init__(self, transitions):
        self.transitions = tuple(transitions)
        self._index = {(item.source, item.target): item for item in self.transitions}

    def allowed_targets(self, current):
        return sorted(item.target for item in self.transitions if item.source == current)

    def can_transition(self, source, target, role=None):
        transition = self._index.get((source, target))
        return bool(transition and (transition.required_role is None or transition.required_role == role))

    def transition(self, source, target, role=None):
        item = self._index.get((source, target))
        if item is None:
            raise ValidationError(f"Transition {source} -> {target} is not allowed.")
        if item.required_role and item.required_role != role:
            raise PermissionDenied("The current role cannot approve this transition.")
        return target

ADMISSION_FLOW = StateMachine([
    Transition("DRAFT", "SUBMITTED", "STUDENT"),
    Transition("SUBMITTED", "UNDER_REVIEW", "ADMIN"),
    Transition("UNDER_REVIEW", "APPROVED", "ADMIN"),
    Transition("UNDER_REVIEW", "REJECTED", "ADMIN"),
    Transition("APPROVED", "ENROLLED", "ADMIN"),
])
LEAVE_FLOW = StateMachine([
    Transition("DRAFT", "SUBMITTED", "FACULTY"),
    Transition("SUBMITTED", "APPROVED", "ADMIN"),
    Transition("SUBMITTED", "REJECTED", "ADMIN"),
    Transition("APPROVED", "CANCELLED", "ADMIN"),
])
FEE_FLOW = StateMachine([
    Transition("PENDING", "PARTIALLY_PAID", "ADMIN"),
    Transition("PENDING", "PAID", "ADMIN"),
    Transition("PARTIALLY_PAID", "PAID", "ADMIN"),
    Transition("PENDING", "WAIVED", "SUPERADMIN"),
])

def validate_state_history(history):
    errors = []
    for index, item in enumerate(history):
        if not item.get("from") or not item.get("to"):
            errors.append({"index": index, "code": "INCOMPLETE_TRANSITION"})
        if index and history[index - 1].get("to") != item.get("from"):
            errors.append({"index": index, "code": "BROKEN_CHAIN"})
    return errors

def apply_transition(record, machine, target, actor_role):
    current = getattr(record, "status", None)
    record.status = machine.transition(current, target, actor_role)
    record.save(update_fields=["status"])
    return record
