import os
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from datetime import timedelta

from django.utils import timezone
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from allauth.account.models import EmailAddress
from allauth.mfa.models import Authenticator
from allauth.mfa.totp.internal.auth import format_hotp_value, hotp_value
from allauth.mfa.totp.internal.auth import TOTP

from core.models import PatientAccount, SecurityAuditEvent
from core.permissions import STAFF_ROLES


User = get_user_model()
TOTP_SECRET = "JBSWY3DPEHPK3PXP"


class PublicSiteTests(TestCase):
    def test_homepage_links_to_both_portal_sign_ins(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Wrights Hospital")
        self.assertContains(response, "Test system")
        self.assertContains(response, "Patient portal")
        self.assertContains(response, "Staff HIS workspace")
        self.assertContains(response, reverse("patient_sign_in"))
        self.assertContains(response, reverse("staff_sign_in"))
        self.assertNotContains(response, "hms-demo.html")

    def test_health_endpoint_returns_only_service_status(self):
        response = self.client.get(reverse("health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_workspace_prototype_is_not_available_from_application(self):
        response = self.client.get("/hms-demo.html")

        self.assertEqual(response.status_code, 404)

    def test_account_creation_is_not_public(self):
        response = self.client.get("/accounts/signup/")

        self.assertEqual(response.status_code, 404)

    def test_account_email_management_is_not_exposed(self):
        response = self.client.get("/accounts/email/")

        self.assertEqual(response.status_code, 404)



class PortalSecurityTests(TestCase):
    def create_staff(self, role, username=None):
        username = username or f"{role}-user"
        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.test",
            password="Correct-Horse-Battery-42",
        )
        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            primary=True,
            verified=True,
        )
        return user

    def create_patient(self, username, checked_by):
        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.test",
            first_name=username.split("-")[0].title(),
            last_name="Synthetic",
            password="Correct-Horse-Battery-42",
        )
        EmailAddress.objects.create(
            user=user,
            email=user.email,
            primary=True,
            verified=False,
        )
        return PatientAccount.objects.create(
            user=user,
            identity_checked_by=checked_by,
            identity_check_method=PatientAccount.IdentityCheckMethod.IN_PERSON,
        )

    def test_patient_requests_and_reception_confirms_appointment(self):
        receptionist = self.create_staff("reception")
        account = self.create_patient("visit-patient", receptionist)
        other = self.create_patient("other-patient", receptionist)
        when = (timezone.localtime() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")

        self.client.force_login(account.user)
        url = reverse("patient_appointments")
        self.client.post(url, {"service": "general", "time": when})
        appointment = account.appointments.get()
        self.assertEqual(appointment.status, "requested")
        self.client.post(url, {"service": "general", "time": "2000-01-01T09:00"})
        self.assertEqual(account.appointments.count(), 1)
        self.assertEqual(
            self.client.get(reverse("reception_appointments")).status_code, 403
        )

        self.client.force_login(other.user)
        self.assertContains(self.client.get(url), "You have no appointments yet.")

        self.sign_in_staff_session(receptionist)
        self.client.post(
            reverse("reception_appointments"),
            {"appointment": appointment.pk, "decision": "confirm"},
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, "confirmed")

    def test_patient_pages_use_patient_sign_out(self):
        account = self.create_patient("signout-patient", self.create_staff("reception"))
        self.client.force_login(account.user)
        for name in ("patient_home", "patient_appointments"):
            response = self.client.get(reverse(name))
            self.assertContains(response, f'action="{reverse("patient_sign_out")}"')

    def test_care_flow_from_doctor_to_patient(self):
        account = self.create_patient("care-patient", self.create_staff("reception"))
        def act(role, data):
            self.sign_in_staff_session(self.create_staff(role, username=f"care-{role}-{len(data)}{list(data)[-1]}"))
            return self.client.post(reverse(f"{role}_workspace"), data)
        act("doctor", {"create": "LabTest", "labtest-patient": account.pk, "labtest-test": "Malaria test"})
        test = account.labtest_set.get()
        act("lab", {"item": test.pk, "result": "Negative"})
        self.client.force_login(account.user)
        self.assertNotContains(self.client.get(reverse("patient_home")), "Negative")
        act("doctor", {"item": test.pk})
        act("doctor", {"create": "Prescription", "prescription-patient": account.pk, "prescription-details": "Rest"})
        act("pharmacy", {"item": account.prescription_set.get().pk})
        act("finance", {"create": "Invoice", "invoice-patient": account.pk, "invoice-item": "Consultation", "invoice-amount": "500"})
        self.client.force_login(account.user)
        page = self.client.get(reverse("patient_home"))
        for text in ("Negative", "Dispensed", "Consultation"):
            self.assertContains(page, text)
        self.sign_in_staff_session(self.create_staff("finance", username="search-finance"))
        url = reverse("finance_workspace")
        self.assertContains(self.client.get(url), "KES 500")
        self.assertContains(self.client.get(url, {"q": "nobody"}), "No records match that name.")

    def sign_in_staff_session(self, user):
        self.client.force_login(user)
        session = self.client.session
        session["verified_staff_mfa_user_id"] = str(user.pk)
        session.save()

    def test_each_staff_role_is_confined_to_its_own_workspace(self):
        routes = {
            "admin": "admin_workspace",
            "reception": "reception_workspace",
            "doctor": "doctor_workspace",
            "lab": "lab_workspace",
            "pharmacy": "pharmacy_workspace",
            "finance": "finance_workspace",
        }

        for role in STAFF_ROLES:
            with self.subTest(role=role):
                user = self.create_staff(role, username=f"{role}-access-test")
                self.sign_in_staff_session(user)
                self.assertEqual(self.client.get(reverse("staff_home")).status_code, 200)
                for page_role, route_name in routes.items():
                    response = self.client.get(reverse(route_name))
                    self.assertEqual(
                        response.status_code,
                        200 if page_role == role else 403,
                        f"{role} role got unexpected access to {page_role}.",
                    )
                self.client.logout()

    def test_staff_pages_require_a_registered_and_verified_totp_session(self):
        user = self.create_staff("doctor")
        self.client.force_login(user)

        response = self.client.get(reverse("staff_home"))
        self.assertRedirects(
            response,
            reverse("mfa_activate_totp"),
            fetch_redirect_response=False,
        )

        TOTP.activate(user, TOTP_SECRET)
        response = self.client.get(reverse("staff_home"))
        self.assertRedirects(
            response,
            reverse("staff_mfa_pending"),
            fetch_redirect_response=False,
        )

    def test_staff_login_requires_and_verifies_totp_before_workspace(self):
        user = self.create_staff("doctor", username="mfa-doctor")
        TOTP.activate(user, TOTP_SECRET)
        saved_authenticator = Authenticator.objects.get(
            user=user,
            type=Authenticator.Type.TOTP,
        )
        self.assertNotIn(TOTP_SECRET, str(saved_authenticator.data))

        login_response = self.client.post(
            reverse("account_login"),
            {
                "login": user.username,
                "password": "Correct-Horse-Battery-42",
                "next": reverse("staff_home"),
            },
        )
        self.assertEqual(login_response.status_code, 302)
        self.assertIn("2fa/authenticate", login_response["Location"])
        self.assertFalse("_auth_user_id" in self.client.session)

        code = format_hotp_value(hotp_value(TOTP_SECRET, int(time.time()) // 30))
        mfa_response = self.client.post(
            reverse("mfa_authenticate"),
            {"code": code},
        )
        self.assertEqual(mfa_response.status_code, 302)
        self.assertEqual(self.client.get(reverse("staff_home")).status_code, 200)
        self.assertTrue(
            SecurityAuditEvent.objects.filter(
                actor=user,
                event="auth.staff_mfa_succeeded",
                succeeded=True,
            ).exists()
        )

    def test_patient_can_only_open_their_own_account_record(self):
        receptionist = self.create_staff("reception")
        first = self.create_patient("patient-one", receptionist)
        second = self.create_patient("patient-two", receptionist)
        self.client.force_login(first.user)

        self.assertEqual(self.client.get(reverse("patient_home")).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("patient_record", args=[first.public_id])
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(
                reverse("patient_record", args=[second.public_id])
            ).status_code,
            404,
        )
        for route_name in (
            "staff_home",
            "admin_workspace",
            "reception_workspace",
            "doctor_workspace",
            "lab_workspace",
            "pharmacy_workspace",
            "finance_workspace",
        ):
            with self.subTest(route=route_name):
                self.assertEqual(
                    self.client.get(reverse(route_name)).status_code,
                    403,
                )
        self.assertTrue(
            SecurityAuditEvent.objects.filter(
                actor=first.user,
                event="access.patient_record_denied",
                succeeded=False,
            ).exists()
        )

    def test_patient_can_sign_in_without_mfa_and_sign_out(self):
        receptionist = self.create_staff("reception")
        patient_account = self.create_patient("patient-login", receptionist)

        response = self.client.post(
            reverse("account_login"),
            {
                "login": patient_account.user.username,
                "password": "Correct-Horse-Battery-42",
                "next": reverse("patient_home"),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reverse("patient_home")).status_code, 200)
        self.assertTrue(
            SecurityAuditEvent.objects.filter(
                actor=patient_account.user,
                event="auth.login_succeeded",
            ).exists()
        )

        response = self.client.post(reverse("patient_sign_out"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_staff_sign_out_uses_post_and_clears_the_staff_session(self):
        staff_user = self.create_staff("doctor")
        self.sign_in_staff_session(staff_user)

        self.assertEqual(
            self.client.get(reverse("staff_sign_out")).status_code,
            405,
        )
        response = self.client.post(reverse("staff_sign_out"))
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(ACCOUNT_RATE_LIMITS={"reset_password": "1/m/ip"})
    def test_password_reset_sends_link_and_rate_limits_requests(self):
        user = self.create_staff("doctor", username="password-reset-doctor")

        first_response = self.client.post(
            reverse("account_reset_password"),
            {"email": user.email},
        )
        self.assertEqual(first_response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("password/reset/key/", mail.outbox[0].body)

        second_response = self.client.post(
            reverse("account_reset_password"),
            {"email": user.email},
        )
        self.assertEqual(second_response.status_code, 429)

    def test_idle_session_timeout_is_configured(self):
        from django.conf import settings

        self.assertEqual(settings.SESSION_COOKIE_AGE, 1800)
        self.assertTrue(settings.SESSION_SAVE_EVERY_REQUEST)
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)

    def test_reception_can_provision_patient_only_after_identity_confirmation(self):
        receptionist = self.create_staff("reception")
        self.sign_in_staff_session(receptionist)
        url = reverse("create_patient_account")
        data = {
            "username": "synthetic-patient",
            "email": "synthetic-patient@example.test",
            "first_name": "Synthetic",
            "last_name": "Patient",
            "identity_check_method": "in_person",
            "identity_confirmed": "on",
        }

        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        patient_account = PatientAccount.objects.get(
            user__username="synthetic-patient"
        )
        self.assertEqual(patient_account.identity_checked_by, receptionist)
        self.assertEqual(patient_account.identity_check_method, "in_person")
        self.assertTrue(
            SecurityAuditEvent.objects.filter(
                actor=receptionist,
                event="account.patient_created",
                target_id=str(patient_account.public_id),
            ).exists()
        )

    def test_reception_cannot_create_patient_account_without_identity_check(self):
        receptionist = self.create_staff("reception")
        self.sign_in_staff_session(receptionist)

        response = self.client.post(
            reverse("create_patient_account"),
            {
                "username": "unverified-patient",
                "email": "unverified@example.test",
                "first_name": "Test",
                "last_name": "Patient",
                "identity_check_method": "in_person",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="unverified-patient").exists())

    def test_synthetic_mode_rejects_non_synthetic_account_details(self):
        receptionist = self.create_staff("reception")
        self.sign_in_staff_session(receptionist)

        response = self.client.post(
            reverse("create_patient_account"),
            {
                "username": "real-person",
                "email": "person@example.com",
                "first_name": "Person",
                "last_name": "Example",
                "identity_check_method": "in_person",
                "identity_confirmed": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="real-person").exists())

    def test_only_admin_role_can_create_staff_accounts(self):
        doctor = self.create_staff("doctor")
        self.sign_in_staff_session(doctor)
        response = self.client.get(reverse("create_staff_account"))
        self.assertEqual(response.status_code, 403)

        self.client.logout()
        admin = self.create_staff("admin")
        self.sign_in_staff_session(admin)
        response = self.client.post(
            reverse("create_staff_account"),
            {
                "username": "synthetic-lab-staff",
                "email": "synthetic-lab@example.test",
                "first_name": "Synthetic",
                "last_name": "Staff",
                "role": "lab",
            },
        )
        self.assertEqual(response.status_code, 302)
        new_user = User.objects.get(username="synthetic-lab-staff")
        self.assertEqual(list(new_user.groups.values_list("name", flat=True)), ["lab"])
        self.assertFalse(new_user.is_staff)

    def test_only_admin_can_read_the_security_audit_log(self):
        reception = self.create_staff("reception")
        self.sign_in_staff_session(reception)
        self.assertEqual(
            self.client.get(reverse("admin_audit_log")).status_code,
            403,
        )

        self.client.logout()
        admin = self.create_staff("admin")
        self.sign_in_staff_session(admin)
        self.assertEqual(
            self.client.get(reverse("admin_audit_log")).status_code,
            200,
        )

    def test_portal_sign_in_routes_preserve_the_portal_destination(self):
        staff_response = self.client.get(reverse("staff_sign_in"))
        patient_response = self.client.get(reverse("patient_sign_in"))

        self.assertEqual(
            parse_qs(urlparse(staff_response["Location"]).query)["next"],
            [reverse("staff_home")],
        )
        self.assertEqual(
            parse_qs(urlparse(patient_response["Location"]).query)["next"],
            [reverse("patient_home")],
        )


class SyntheticSeedCommandTests(TestCase):
    @override_settings(DEBUG=False, SYNTHETIC_DATA_ONLY=False)
    def test_seed_remains_blocked_when_synthetic_mode_is_disabled(self):
        with patch.dict(
            os.environ,
            {
                "ALLOW_SYNTHETIC_USER_SEEDING": "true",
                "SYNTHETIC_TEST_PASSWORD": "Correct-Horse-Battery-42",
            },
        ):
            with self.assertRaisesRegex(CommandError, "SYNTHETIC_DATA_ONLY=true"):
                call_command("seed_synthetic_users")

    @override_settings(DEBUG=False, SYNTHETIC_DATA_ONLY=True)
    def test_test_deployment_seeding_requires_explicit_one_time_opt_in(self):
        with patch.dict(
            os.environ,
            {
                "ALLOW_SYNTHETIC_USER_SEEDING": "",
                "SYNTHETIC_TEST_PASSWORD": "Correct-Horse-Battery-42",
            },
        ):
            with self.assertRaisesRegex(
                CommandError, "ALLOW_SYNTHETIC_USER_SEEDING=true"
            ):
                call_command("seed_synthetic_users")

    @override_settings(DEBUG=False, SYNTHETIC_DATA_ONLY=True)
    def test_test_deployment_can_seed_when_explicitly_enabled(self):
        with patch.dict(
            os.environ,
            {
                "ALLOW_SYNTHETIC_USER_SEEDING": "true",
                "SYNTHETIC_TEST_PASSWORD": "Correct-Horse-Battery-42",
            },
        ):
            call_command("seed_synthetic_users")

        self.assertTrue(User.objects.filter(username="synthetic-admin").exists())
