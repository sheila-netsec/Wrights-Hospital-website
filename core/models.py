import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class PatientAccount(models.Model):
    class IdentityCheckMethod(models.TextChoices):
        IN_PERSON = "in_person", "In person"
        APPROVED_REMOTE = "approved_remote", "Approved remote method"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_account",
    )
    identity_checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="identity_checked_patient_accounts",
    )
    identity_check_method = models.CharField(
        max_length=24,
        choices=IdentityCheckMethod.choices,
    )
    identity_checked_at = models.DateTimeField(default=timezone.now, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Patient account {self.public_id}"


class SecurityAuditEvent(models.Model):
    occurred_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="security_audit_events",
    )
    actor_username = models.CharField(max_length=150, blank=True)
    event = models.CharField(max_length=64)
    target_type = models.CharField(max_length=40, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    succeeded = models.BooleanField(default=True)

    class Meta:
        ordering = ("-occurred_at",)

    def __str__(self):
        return f"{self.event} at {self.occurred_at:%Y-%m-%d %H:%M:%S}"


class Appointment(models.Model):
    class Service(models.TextChoices):
        GENERAL = "general", "General consultation"
        MATERNITY = "maternity", "Maternity"
        CHILD = "child", "Child health"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        REQUESTED = "requested", "Waiting for confirmation"
        CONFIRMED = "confirmed", "Confirmed"
        DECLINED = "declined", "Declined"

    patient = models.ForeignKey(
        PatientAccount, on_delete=models.PROTECT, related_name="appointments"
    )
    service = models.CharField(max_length=20, choices=Service.choices)
    time = models.DateTimeField()
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.REQUESTED
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("time",)


class CareItem(models.Model):
    patient = models.ForeignKey(PatientAccount, on_delete=models.PROTECT, verbose_name="Patient")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ("-created_at",)


class VisitNote(CareItem):
    note = models.TextField()
    shared = models.BooleanField("Share with patient", default=False)


class LabTest(CareItem):
    test = models.CharField(max_length=100)
    result = models.TextField(blank=True)
    released = models.BooleanField(default=False)


class Prescription(CareItem):
    details = models.TextField("Medicine and instructions")
    dispensed = models.BooleanField(default=False)


class Invoice(CareItem):
    item = models.CharField(max_length=100)
    amount = models.DecimalField("Amount (KES)", max_digits=10, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])
    paid = models.BooleanField(default=False)
