"""Local notification and announcement audience filtering."""
from django.db import transaction
from django.core.exceptions import ValidationError
from apps.operations.models import Notice, Message
from apps.accounts.models import User

ALLOWED_AUDIENCES = {"ALL", "STUDENT", "FACULTY", "PARENT", "ADMIN"}

@transaction.atomic
def publish_notice(*, title, message, audience, created_by):
    audience = audience.upper()
    if audience not in ALLOWED_AUDIENCES:
        raise ValidationError("Unsupported notice audience.")
    if not title.strip() or not message.strip():
        raise ValidationError("Title and message are required.")
    return Notice.objects.create(title=title.strip(), message=message.strip(),
                                 audience=audience, created_by=created_by)

def notices_for(user):
    if user.is_superuser or user.role in {User.Role.SUPERADMIN, User.Role.ADMIN}:
        return Notice.objects.order_by("-created_at")
    return Notice.objects.filter(audience__in=["ALL", user.role]).order_by("-created_at")

@transaction.atomic
def send_internal_message(*, sender, recipient, subject, body):
    if not subject.strip() or not body.strip():
        raise ValidationError("Subject and message body are required.")
    if not recipient.is_active:
        raise ValidationError("Cannot message an inactive account.")
    return Message.objects.create(sender=sender, recipient=recipient,
                                  subject=subject.strip(), body=body.strip())

@transaction.atomic
def mark_message_read(message, user):
    if message.recipient_id != user.pk:
        raise ValidationError("Only the recipient can mark this message as read.")
    if message.read_at is None:
        from django.utils import timezone
        message.read_at = timezone.now()
        message.save(update_fields=["read_at"])
    return message
