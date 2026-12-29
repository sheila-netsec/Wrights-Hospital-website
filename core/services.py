import secrets

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from allauth.account.forms import ResetPasswordForm
from allauth.account.models import EmailAddress
from django.contrib.auth.models import Group

from core.audit import record_security_event
from core.models import PatientAccount


User = get_user_model()


@transaction.atomic
def provision_staff_account(*, request, form):
    user = User.objects.create_user(
        username=form.cleaned_data["username"],
        email=form.cleaned_data["email"],
        first_name=form.cleaned_data["first_name"],
        last_name=form.cleaned_data["last_name"],
        password=secrets.token_urlsafe(48),
    )
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=False,
    )
    role = form.cleaned_data["role"]
    group, _ = Group.objects.get_or_create(name=role)
    user.groups.add(group)
    _send_password_setup_email(request, user.email)
    record_security_event(
        "account.staff_created",
        actor=request.user,
        target_type="staff_user",
        target_id=user.pk,
    )
    return user


@transaction.atomic
def provision_patient_account(*, request, form):
    user = User.objects.create_user(
        username=form.cleaned_data["username"],
        email=form.cleaned_data["email"],
        first_name=form.cleaned_data["first_name"],
        last_name=form.cleaned_data["last_name"],
        password=secrets.token_urlsafe(48),
    )
    EmailAddress.objects.create(
        user=user,
        email=user.email,
        primary=True,
        verified=False,
    )
    patient_account = PatientAccount.objects.create(
        user=user,
        identity_checked_by=request.user,
        identity_check_method=form.cleaned_data["identity_check_method"],
    )
    _send_password_setup_email(request, user.email)
    record_security_event(
        "account.patient_created",
        actor=request.user,
        target_type="patient_account",
        target_id=patient_account.public_id,
    )
    return patient_account


def _send_password_setup_email(request, email):
    form = ResetPasswordForm(data={"email": email})
    if not form.is_valid():
        raise ValidationError(form.errors)
    form.save(request)
