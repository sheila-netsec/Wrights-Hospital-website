from django.urls import include, path
from django.views.generic import TemplateView

from core.care import (
    doctor_workspace,
    finance_workspace,
    lab_workspace,
    pharmacy_workspace,
)
from core.views import (
    admin_workspace,
    admin_audit_log,
    account_email_disabled,
    create_patient_account,
    create_staff_account,
    guarded_mfa_deactivate,
    health,
    patient_account_created,
    patient_appointments,
    patient_home,
    patient_record,
    patient_sign_in,
    patient_sign_out,
    public_signup_disabled,
    reception_appointments,
    reception_workspace,
    staff_home,
    staff_mfa_pending,
    staff_sign_in,
    staff_sign_out,
)


urlpatterns = [
    path("", TemplateView.as_view(template_name="index.html"), name="home"),
    path("health/", health, name="health"),
    path("accounts/signup/", public_signup_disabled, name="account_signup"),
    path("accounts/email/", account_email_disabled, name="account_email"),
    path(
        "accounts/2fa/totp/deactivate/",
        guarded_mfa_deactivate,
        name="mfa_deactivate_totp",
    ),
    path("accounts/", include("allauth.urls")),
    path("patient/sign-in/", patient_sign_in, name="patient_sign_in"),
    path("patient/sign-out/", patient_sign_out, name="patient_sign_out"),
    path("patient/", patient_home, name="patient_home"),
    path("patient/appointments/", patient_appointments, name="patient_appointments"),
    path(
        "staff/reception/appointments/",
        reception_appointments,
        name="reception_appointments",
    ),
    path(
        "patient/records/<uuid:patient_id>/",
        patient_record,
        name="patient_record",
    ),
    path("staff/sign-in/", staff_sign_in, name="staff_sign_in"),
    path("staff/sign-out/", staff_sign_out, name="staff_sign_out"),
    path("staff/mfa-pending/", staff_mfa_pending, name="staff_mfa_pending"),
    path("staff/", staff_home, name="staff_home"),
    path("staff/admin/", admin_workspace, name="admin_workspace"),
    path("staff/admin/audit/", admin_audit_log, name="admin_audit_log"),
    path("staff/admin/accounts/new/", create_staff_account, name="create_staff_account"),
    path(
        "staff/reception/",
        reception_workspace,
        name="reception_workspace",
    ),
    path(
        "staff/reception/accounts/new/",
        create_patient_account,
        name="create_patient_account",
    ),
    path(
        "staff/reception/accounts/<uuid:patient_id>/created/",
        patient_account_created,
        name="patient_account_created",
    ),
    path("staff/doctor/", doctor_workspace, name="doctor_workspace"),
    path("staff/lab/", lab_workspace, name="lab_workspace"),
    path("staff/pharmacy/", pharmacy_workspace, name="pharmacy_workspace"),
    path("staff/finance/", finance_workspace, name="finance_workspace"),
]
