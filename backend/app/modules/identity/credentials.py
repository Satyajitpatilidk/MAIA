"""Write-only encryption for integration credentials."""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class CredentialVaultError(RuntimeError):
    """Raised when credential encryption is not configured or invalid."""


def encrypt_credential(secret: str) -> str:
    key = get_settings().CREDENTIAL_ENCRYPTION_KEY.strip()
    if not key:
        raise CredentialVaultError("Credential encryption is not configured")
    try:
        return Fernet(key.encode("ascii")).encrypt(secret.encode("utf-8")).decode("ascii")
    except (ValueError, UnicodeEncodeError) as exc:
        raise CredentialVaultError("Credential encryption configuration is invalid") from exc


def decrypt_credential(ciphertext: str) -> str:
    key = get_settings().CREDENTIAL_ENCRYPTION_KEY.strip()
    if not key:
        raise CredentialVaultError("Credential encryption is not configured")
    try:
        return Fernet(key.encode("ascii")).decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeEncodeError) as exc:
        raise CredentialVaultError("Stored credential cannot be decrypted") from exc
