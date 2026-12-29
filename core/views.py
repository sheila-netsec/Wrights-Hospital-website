from urllib.parse import urlencode

from allauth.mfa.totp.views import deactivate_totp as allauth_deactivate_totp
from django.contrib import messages
from django.contrib.auth import logout
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET

from core.audit import record_security_event
from core.forms import AppointmentForm, CreatePatientAccountForm, CreateStaffAccountForm
from core.models import Appointment, PatientAccount, SecurityAuditEvent
from core.permissions import (
    STAFF_ROLES,
    has_staff_mfa_for_session,
    is_staff_account,
    patient_required,
    staff_required,
    staff_role_for,
    staff_role_required,
)
from core.services import provision_patient_account, provision_staff_account


def _portal_sign_in(request, portal):
    if request.user.is_authenticated:
        if portal == "patient" and PatientAccount.objects.filter(
            user=request.user
        ).exists():
            return redirect("patient_home")
        if portal == "staff" and staff_role_for(request.user):
            return redirect("staff_home")
        raise PermissionDenied

    request.session["portal_sign_in"] = portal
    target = reverse("patient_home" if portal == "patient" else "staff_home")
    return redirect(f"{reverse('account_login')}?{urlencode({'next': target})}")


def patient_sign_in(request):
    return _portal_sign_in(request, "patient")


def staff_sign_in(request):
    return _portal_sign_in(request, "staff")


def public_signup_disabled(request):
    raise Http404


def account_email_disabled(request):
    raise Http404


def guarded_mfa_deactivate(request):
    if not request.user.is_authenticated:
        return redirect("account_login")
    if staff_role_for(request.user) and not has_staff_mfa_for_session(request):
        return redirect("staff_mfa_pending")
    return allauth_deactivate_totp(request)


def patient_sign_out(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if not request.user.is_authenticated or not PatientAccount.objects.filter(
        user=request.user
    ).exists() or staff_role_for(request.user):
        raise PermissionDenied
    logout(request)
    return redirect("home")


def staff_sign_out(request):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    if not request.user.is_authenticated or not is_staff_account(request.user):
        raise PermissionDenied
    logout(request)
    return redirect("home")


def staff_mfa_pending(request):
    if not request.user.is_authenticated:
        return redirect("staff_sign_in")
    if not is_staff_account(request.user):
        raise PermissionDenied
    from allauth.mfa.models import Authenticator

    has_totp = Authenticator.objects.filter(
        user=request.user,
        type=Authenticator.Type.TOTP,
    ).exists()
    return render(
        request,
        "core/staff_mfa_pending.html",
        {"has_totp": has_totp},
    )


@staff_required
def staff_home(request):
    role = staff_role_for(request.user)
    request.session.pop("portal_sign_in", None)
    record_security_event(
        "access.staff_workspace",
        actor=request.user,
        target_type="staff_workspace",
        target_id=role,
    )
    return render(
        request,
        "core/staff_home.html",
        {
            "role": role,
            "role_label": STAFF_ROLES[role],
        },
    )


def _staff_role_page(request, role):
    request.session.pop("portal_sign_in", None)
    record_security_event(
        "access.staff_role_workspace",
        actor=request.user,
        target_type="staff_workspace",
        target_id=role,
    )
    return render(
        request,
        "core/staff_role.html",
        {
            "role": role,
            "role_label": STAFF_ROLES[role],
        },
    )


@staff_role_required("admin")
def admin_workspace(request):
    return _staff_role_page(request, "admin")


@staff_role_required("admin")
def admin_audit_log(request):
    record_security_event(
        "access.audit_log",
        actor=request.user,
        target_type="security_audit",
    )
    events = SecurityAuditEvent.objects.select_related("actor")[:100]
    return render(request, "core/audit_log.html", {"events": events})


@staff_role_required("reception")
def reception_workspace(request):
    return _staff_role_page(request, "reception")


@staff_role_required("doctor")
def doctor_workspace(request):
    return _staff_role_page(request, "doctor")


@staff_role_required("lab")
def lab_workspace(request):
    return _staff_role_page(request, "lab")


@staff_role_required("pharmacy")
def pharmacy_workspace(request):
    return _staff_role_page(request, "pharmacy")


@staff_role_required("finance")
def finance_workspace(request):
    return _staff_role_page(request, "finance")


@staff_role_required("admin")
def create_staff_account(request):
    form = CreateStaffAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = provision_staff_account(request=request, form=form)
        messages.success(
            request,
            f"Staff account created for {user.get_username()}. "
            "A password setup link was sent to the supplied email address.",
        )
        return redirect("admin_workspace")
    return render(request, "core/create_account.html", {"form": form, "kind": "staff"})


@staff_role_required("reception")
def create_patient_account(request):
    form = CreatePatientAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        patient_account = provision_patient_account(request=request, form=form)
        messages.success(
            request,
            "Patient portal account created. A password setup link was sent.",
        )
        return redirect(
            "patient_account_created",
            patient_id=patient_account.public_id,
        )
    return render(
        request,
        "core/create_account.html",
        {"form": form, "kind": "patient"},
    )


@staff_role_required("reception")
def patient_account_created(request, patient_id):
    patient_account = PatientAccount.objects.filter(public_id=patient_id).first()
    if patient_account is None:
        raise Http404
    return render(
        request,
        "core/patient_account_created.html",
        {"patient_account": patient_account},
    )


@patient_required
def patient_home(request):
    patient_account = PatientAccount.objects.get(user=request.user)
    request.session.pop("portal_sign_in", None)
    record_security_event(
        "access.patient_portal",
        actor=request.user,
        target_type="patient_account",
        target_id=patient_account.public_id,
    )
    return render(
        request,
        "core/patient_home.html",
        {"patient_account": patient_account},
    )


@patient_required
def patient_record(request, patient_id):
    patient_account = PatientAccount.objects.filter(
        public_id=patient_id,
        user=request.user,
    ).first()
    if patient_account is None:
        record_security_event(
            "access.patient_record_denied",
            actor=request.user,
            target_type="patient_account",
            target_id=patient_id,
            succeeded=False,
        )
        raise Http404
    record_security_event(
        "access.patient_record",
        actor=request.user,
        target_type="patient_account",
        target_id=patient_account.public_id,
    )
    return render(
        request,
        "core/patient_record.html",
        {"patient_account": patient_account},
    )


@require_GET
def health(request):
    return JsonResponse({"status": "ok"})


@patient_required
def patient_appointments(request):
    account = PatientAccount.objects.get(user=request.user)
    form = AppointmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.patient = account
        appointment = form.save()
        record_security_event(
            "appointment.requested",
            actor=request.user,
            target_type="appointment",
            target_id=appointment.pk,
        )
        messages.success(request, "Request sent. Reception will confirm it.")
        return redirect("patient_appointments")
    return render(
        request,
        "core/patient_appointments.html",
        {"form": form, "appointments": account.appointments.all()},
    )


@staff_role_required("reception")
def reception_appointments(request):
    if request.method == "POST":
        decisions = {
            "confirm": Appointment.Status.CONFIRMED,
            "decline": Appointment.Status.DECLINED,
        }
        status = decisions.get(request.POST.get("decision"))
        pk = request.POST.get("appointment", "")
        if status and pk.isdigit():
            changed = Appointment.objects.filter(
                pk=pk, status=Appointment.Status.REQUESTED
            ).update(status=status)
            if changed:
                record_security_event(
                    f"appointment.{status}",
                    actor=request.user,
                    target_type="appointment",
                    target_id=pk,
                )
        return redirect("reception_appointments")
    record_security_event(
        "access.appointments", actor=request.user, target_type="appointment"
    )
    return render(
        request,
        "core/reception_appointments.html",
        {
            "appointments": Appointment.objects.select_related("patient__user")
            .order_by("-created_at")[:100]
        },
    )
