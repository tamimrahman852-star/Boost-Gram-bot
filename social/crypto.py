import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from config import ENCRYPTION_KEY

_fernet = Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"social-tokens:" + ENCRYPTION_KEY.encode()).digest()))


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet.decrypt(value.encode()).decode()
    except InvalidToken as e:
        raise ValueError("token cannot be decrypted") from e
