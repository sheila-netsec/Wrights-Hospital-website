import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError

from allauth.account.models import EmailAddress

from core.models import PatientAccount


User = get_user_model()
STAFF_USERS = (
    ("synthetic-admin", "admin", "Synthetic", "Admin"),
    ("synthetic-reception", "reception", "Synthetic", "Reception"),
    ("synthetic-doctor", "doctor", "Synthetic", "Doctor"),
    ("synthetic-lab", "lab", "Synthetic", "Lab"),
    ("synthetic-pharmacy", "pharmacy", "Synthetic", "Pharmacy"),
    ("synthetic-finance", "finance", "Synthetic", "Finance"),
)
PATIENT_USERNAME = "synthetic-patient"


class Command(BaseCommand):
    help = "Create synthetic staff and patient portal accounts for testing."

    def handle(self, *args, **options):
        if not settings.SYNTHETIC_DATA_ONLY:
            raise CommandError(
                "Synthetic users can only be seeded when "
                "SYNTHETIC_DATA_ONLY=true."
            )
        if (
            not settings.DEBUG
            and os.environ.get("ALLOW_SYNTHETIC_USER_SEEDING", "").lower()
            != "true"
        ):
            raise CommandError(
                "For a test deployment, explicitly set "
                "ALLOW_SYNTHETIC_USER_SEEDING=true for this command."
            )
        password = os.environ.get("SYNTHETIC_TEST_PASSWORD", "")
        if not password:
            raise CommandError(
                "Set SYNTHETIC_TEST_PASSWORD in the local environment first."
            )

        for username, role, first_name, last_name in STAFF_USERS:
            user = self._get_or_create_user(
                username=username,
                email=f"{username}@example.test",
                first_name=first_name,
                last_name=last_name,
                password=password,
            )
            group, _ = Group.objects.get_or_create(name=role)
            user.groups.add(group)
            self._ensure_email_address(user)
            self.stdout.write(f"Ready: {username} ({role})")

        reception = User.objects.get(username="synthetic-reception")
        patient = self._get_or_create_user(
            username=PATIENT_USERNAME,
            email=f"{PATIENT_USERNAME}@example.test",
            first_name="Synthetic",
            last_name="Patient",
            password=password,
        )
        self._ensure_email_address(patient)
        PatientAccount.objects.get_or_create(
            user=patient,
            defaults={
                "identity_checked_by": reception,
                "identity_check_method": PatientAccount.IdentityCheckMethod.IN_PERSON,
            },
        )
        self.stdout.write(f"Ready: {PATIENT_USERNAME} (patient)")
        self.stdout.write(
            self.style.SUCCESS(
                "Synthetic accounts are ready. Staff must enroll in MFA on first sign-in."
            )
        )

    def _get_or_create_user(self, *, username, email, first_name, last_name, password):
        user = User.objects.filter(username=username).first()
        if user is not None:
            if user.email != email:
                raise CommandError(
                    f"Refusing to modify existing account {username!r}."
                )
            return user

        user = User(
            username=username,
            email=email,
            first_name=first_name,
            last_name=last_name,
            is_active=True,
        )
        validate_password(password, user=user)
        user.set_password(password)
        user.save()
        return user

    def _ensure_email_address(self, user):
        email_address, created = EmailAddress.objects.get_or_create(
            email=user.email,
            defaults={
                "user": user,
                "primary": True,
                "verified": False,
            },
        )
        if email_address.user_id != user.pk:
            raise CommandError(
                f"Email address for {user.username!r} is assigned to another account."
            )
        return created
