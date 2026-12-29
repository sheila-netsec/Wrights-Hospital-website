from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from allauth.mfa.signals import authenticator_used

from core.audit import record_security_event
from core.permissions import staff_role_for


@receiver(user_logged_in)
def audit_user_login(sender, request, user, **kwargs):
    mfa_user_id = request.session.pop("staff_mfa_pending_user_id", None)
    if mfa_user_id == str(user.pk) and staff_role_for(user):
        request.session["verified_staff_mfa_user_id"] = mfa_user_id
    else:
        request.session.pop("verified_staff_mfa_user_id", None)
    record_security_event("auth.login_succeeded", actor=user)


@receiver(user_login_failed)
def audit_failed_login(sender, credentials, request, **kwargs):
    record_security_event("auth.login_failed", succeeded=False)


@receiver(user_logged_out)
def audit_user_logout(sender, request, user, **kwargs):
    if user is not None:
        record_security_event("auth.logout", actor=user)


@receiver(authenticator_used)
def mark_staff_mfa_verified(
    sender,
    request,
    user,
    authenticator,
    reauthenticated,
    passwordless,
    **kwargs,
):
    if staff_role_for(user):
        request.session["staff_mfa_pending_user_id"] = str(user.pk)
        record_security_event(
            "auth.staff_mfa_succeeded",
            actor=user,
            target_type="authenticator",
            target_id=authenticator.pk,
        )
