from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from allauth.mfa.adapter import DefaultMFAAdapter


class EncryptedMFAAdapter(DefaultMFAAdapter):
    def _fernet(self):
        try:
            return Fernet(settings.MFA_ENCRYPTION_KEY.encode("ascii"))
        except (ValueError, TypeError) as error:
            raise ImproperlyConfigured(
                "MFA_ENCRYPTION_KEY must be a valid Fernet key."
            ) from error

    def encrypt(self, text):
        return self._fernet().encrypt(text.encode("utf-8")).decode("ascii")

    def decrypt(self, encrypted_text):
        try:
            return self._fernet().decrypt(encrypted_text.encode("ascii")).decode(
                "utf-8"
            )
        except InvalidToken as error:
            raise ImproperlyConfigured(
                "Unable to decrypt an authenticator secret; check MFA_ENCRYPTION_KEY."
            ) from error
