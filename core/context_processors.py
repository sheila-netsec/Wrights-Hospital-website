from django.conf import settings


def site_environment(request):
    return {
        "site_environment_label": settings.SITE_ENVIRONMENT_LABEL,
        "is_patient_portal": request.path.startswith("/patient/"),
    }
