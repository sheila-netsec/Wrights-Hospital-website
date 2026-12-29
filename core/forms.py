from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.utils import timezone

from allauth.account.models import EmailAddress

from core.models import Appointment
from core.permissions import STAFF_ROLES


User = get_user_model()


class ProvisionAccountForm(forms.Form):
    username = forms.CharField(max_length=150)
    email = forms.EmailField(max_length=254)
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("That username is already in use.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if (
            User.objects.filter(email__iexact=email).exists()
            or EmailAddress.objects.filter(email__iexact=email).exists()
        ):
            raise ValidationError("That email address is already associated with an account.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        if settings.SYNTHETIC_DATA_ONLY:
            username = cleaned_data.get("username", "")
            email = cleaned_data.get("email", "")
            first_name = cleaned_data.get("first_name", "")
            last_name = cleaned_data.get("last_name", "")
            if not username.lower().startswith("synthetic-"):
                self.add_error("username", "Use a synthetic- username in test mode.")
            if not email.endswith(".test"):
                self.add_error("email", "Use an example.test email address in test mode.")
            if "synthetic" not in f"{first_name} {last_name}".lower():
                self.add_error(
                    "first_name",
                    "Include “Synthetic” in the name in test mode.",
                )
        return cleaned_data


class CreateStaffAccountForm(ProvisionAccountForm):
    role = forms.ChoiceField(
        choices=tuple((role, label) for role, label in STAFF_ROLES.items())
    )


class CreatePatientAccountForm(ProvisionAccountForm):
    identity_check_method = forms.ChoiceField(
        choices=(
            ("in_person", "Checked in person"),
            ("approved_remote", "Checked using an approved remote method"),
        )
    )
    identity_confirmed = forms.BooleanField(
        label="I confirm the patient's identity was checked",
        required=True,
    )


class AppointmentForm(forms.ModelForm):
    time = forms.DateTimeField(
        label="Preferred date and time",
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    class Meta:
        model = Appointment
        fields = ("service", "time")

    def clean_time(self):
        time = self.cleaned_data["time"]
        if time <= timezone.now():
            raise ValidationError("Choose a time in the future.")
        return time
