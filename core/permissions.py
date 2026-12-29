from functools import wraps

from allauth.mfa.models import Authenticator
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from core.audit import record_security_event
from core.models import PatientAccount


STAFF_ROLES = {
    "admin": "Hospital administrator",
    "reception": "Reception",
    "doctor": "Doctor",
    "lab": "Laboratory",
    "pharmacy": "Pharmacy",
    "finance": "Finance",
}


def staff_role_for(user):
    if not getattr(user, "is_authenticated", False):
        return None
    if user.is_superuser:
        return "admin"
    roles = list(
        user.groups.filter(name__in=STAFF_ROLES).values_list("name", flat=True)
    )
    return roles[0] if len(roles) == 1 else None


def is_staff_account(user):
    return bool(
        getattr(user, "is_authenticated", False)
        and (
            user.is_superuser
            or user.groups.filter(name__in=STAFF_ROLES).exists()
        )
    )


def has_staff_mfa_for_session(request):
    return request.session.get("verified_staff_mfa_user_id") == str(
        request.user.pk
    )


def _require_staff(request, role=None):
    actual_role = staff_role_for(request.user)
    if actual_role is None or PatientAccount.objects.filter(
        user=request.user
    ).exists():
        record_security_event(
            "access.staff_denied",
            actor=request.user,
            target_type="staff_workspace",
            target_id=role or "any",
            succeeded=False,
        )
        raise PermissionDenied
    if role and actual_role != role:
        record_security_event(
            "access.role_denied",
            actor=request.user,
            target_type="staff_workspace",
            target_id=role,
            succeeded=False,
        )
        raise PermissionDenied
    if not has_staff_mfa_for_session(request):
        if Authenticator.objects.filter(
            user=request.user,
            type=Authenticator.Type.TOTP,
        ).exists():
            return redirect("staff_mfa_pending")
        return redirect("mfa_activate_totp")
    return None


def staff_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("staff_sign_in")
        denied = _require_staff(request)
        if denied:
            return denied
        return view_func(request, *args, **kwargs)

    return wrapped


def staff_role_required(role):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("staff_sign_in")
            denied = _require_staff(request, role=role)
            if denied:
                return denied
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


def patient_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("patient_sign_in")
        if is_staff_account(request.user) or not PatientAccount.objects.filter(
            user=request.user
        ).exists():
            record_security_event(
                "access.patient_denied",
                actor=request.user,
                target_type="patient_portal",
                succeeded=False,
            )
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapped
