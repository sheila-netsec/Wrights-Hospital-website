from core.models import SecurityAuditEvent


def record_security_event(
    event,
    *,
    actor=None,
    target_type="",
    target_id="",
    succeeded=True,
):
    SecurityAuditEvent.objects.create(
        actor=actor if getattr(actor, "is_authenticated", False) else None,
        actor_username=(
            actor.get_username() if getattr(actor, "is_authenticated", False) else ""
        ),
        event=event,
        target_type=target_type,
        target_id=str(target_id)[:64],
        succeeded=succeeded,
    )
